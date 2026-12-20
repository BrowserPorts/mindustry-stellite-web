#!/usr/bin/env python3
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
WASM_MAGIC = b"\x00asm\x01\x00\x00\x00"


def _read_uleb128(data, offset):
    value = 0
    shift = 0
    for i in range(5):
        if offset >= len(data):
            raise ValueError("Truncated ULEB128 in WebAssembly module")
        byte = data[offset]
        offset += 1
        if i == 4 and (byte & 0xF0) != 0:
            raise ValueError("ULEB128 overflow in WebAssembly module")
        value |= (byte & 0x7F) << shift
        if (byte & 0x80) == 0:
            return value, offset
        shift += 7
    raise ValueError("ULEB128 exceeds 5 bytes in WebAssembly module")


def strip_wasm_debug_sections(framework):
    boot = framework / "dotnet.js"
    config = boot.read_text()
    names = set(re.findall(r"dotnet\.native\.[a-z0-9]+\.wasm", config))
    if len(names) != 1:
        raise ValueError("Cannot identify the native WebAssembly module")
    old_name = names.pop()
    wasm_path = framework / old_name
    original = wasm_path.read_bytes()
    if len(original) < 8 or original[:8] != WASM_MAGIC:
        raise ValueError(f"Invalid WebAssembly header in {wasm_path}")

    out = bytearray(original[:8])
    pos = 8
    dropped = []
    while pos < len(original):
        section_start = pos
        section_id = original[pos]
        pos += 1
        section_size, payload_start = _read_uleb128(original, pos)
        section_end = payload_start + section_size
        if section_end > len(original):
            raise ValueError(f"Truncated section {section_id} in {wasm_path}")
        drop = False
        if section_id == 0:
            name_len, name_start = _read_uleb128(original, payload_start)
            name_end = name_start + name_len
            if name_end > section_end:
                raise ValueError(f"Truncated custom section name in {wasm_path}")
            sec_name = original[name_start:name_end].decode("utf-8", errors="replace")
            if sec_name == "name" or sec_name.startswith(".debug_"):
                drop = True
                dropped.append((sec_name, section_end - section_start))
        if not drop:
            out.extend(original[section_start:section_end])
        pos = section_end

    if not dropped:
        return

    stripped = bytes(out)
    old_hash = "sha256-" + b64encode(sha256(original).digest()).decode()
    new_digest = sha256(stripped).digest()
    new_name = "dotnet.native." + new_digest.hex()[:10] + ".wasm"
    new_hash = "sha256-" + b64encode(new_digest).decode()

    if config.count(old_name) != 1:
        raise ValueError(f"Expected {old_name} once in {boot}, found {config.count(old_name)}")
    if config.count(old_hash) != 1:
        raise ValueError(f"Expected {old_hash} once in {boot}, found {config.count(old_hash)}")

    (framework / new_name).write_bytes(stripped)
    # The .NET 10 loader verifies each asset's individual hash as fetch integrity and
    # does not validate the top-level resources.hash (matching patch_asyncify_runtime).
    config = config.replace(old_name, new_name, 1).replace(old_hash, new_hash, 1)
    boot.write_text(config)
    if new_name != old_name:
        wasm_path.unlink()
    saved = len(original) - len(stripped)
    print(f"Stripped {framework.name}/{old_name} -> {new_name} (-{saved:,} B, dropped {[d[0] for d in dropped]})")


def _precompress_one(path, brotli_bin):
    plain_size = path.stat().st_size
    subprocess.run([brotli_bin, "-k", "-f", "-q", "6", "-w", "24", str(path)], check=True)
    br_path = Path(f"{path}.br")
    if not br_path.is_file() or br_path.stat().st_size <= 0:
        raise RuntimeError(f"Empty brotli sidecar generated for {path}")
    if br_path.stat().st_size >= plain_size:
        br_path.unlink()

    gz_path = Path(f"{path}.gz")
    with path.open("rb") as src, gz_path.open("wb") as raw_out:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw_out, compresslevel=9, mtime=0) as gz_out:
            shutil.copyfileobj(src, gz_out, length=1024 * 1024)
    if not gz_path.is_file() or gz_path.stat().st_size <= 0:
        raise RuntimeError(f"Empty gzip sidecar generated for {path}")
    if gz_path.stat().st_size >= plain_size:
        gz_path.unlink()


def precompress_framework(dest):
    brotli_bin = shutil.which("brotli")
    if not brotli_bin:
        raise RuntimeError("Missing required binary: brotli")
    targets = []
    for mode in ("jspi", "asyncify"):
        framework = dest / "_framework" / mode
        for entry in sorted(framework.iterdir()):
            if entry.is_file() and entry.suffix in (".wasm", ".dll"):
                targets.append(entry)
    with ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1, 8)) as pool:
        futures = [pool.submit(_precompress_one, path, brotli_bin) for path in targets]
        for future in futures:
            future.result()
    print(f"Generated .br and .gz sidecars for {len(targets)} framework binaries")


def patch_asyncify_runtime(framework):
    boot = framework / "dotnet.js"
    config = boot.read_text()
    names = set(re.findall(r"dotnet\.native\.[a-z0-9]+\.js", config))
    if len(names) != 1:
        raise ValueError("Cannot identify the Asyncify native module")
    native = framework / names.pop()
    data = native.read_bytes()
    text = data.decode()
    start = text.index("instrumentWasmExports(exports) {")
    stop = text.index("\n },", start)
    wrapper = text[start:stop]
    match = 'if (typeof original == "function") {'
    if wrapper.count(match) != 1:
        raise ValueError("The Asyncify export wrapper changed")

    # Mono installs native exports in its Wasm function table and reads their arity.
    # Only the exports that start a suspendable call need JavaScript wrappers.
    suspendable = json.dumps([
        "wink_main_run_queue",
        "emscripten_check_mailbox",
        "_emscripten_check_mailbox",
        "mono_wasm_invoke_method_bound",
        "mono_wasm_invoke_method",
    ])
    wrapper = wrapper.replace(match, f'if (typeof original == "function" && {suspendable}.includes(x)) {{')
    wrapper = wrapper.replace("\n   } else {", '\n    Object.defineProperty(ret[x], "length", { value: original.length });\n   } else {')
    text = text[:start] + wrapper + text[stop:]

    # SDL and GLFW call the timer from worker threads with native frames on the stack.
    # A blocking worker timer leaves those frames intact while the browser thread runs.
    sleep = "var _emscripten_sleep = ms => Asyncify.handleSleep(wakeUp => safeSetTimeout(wakeUp, ms));"
    if text.count(sleep) != 1:
        raise ValueError("The Asyncify timer changed")
    text = text.replace(sleep, """var workerSleep = null;
var _emscripten_sleep = ms => {
 if (ENVIRONMENT_IS_PTHREAD) {
  workerSleep ??= new Int32Array(new SharedArrayBuffer(4));
  Atomics.wait(workerSleep, 0, 0, Math.max(ms, 0));
  return;
 }
 return Asyncify.handleSleep(wakeUp => safeSetTimeout(wakeUp, ms));
};""")
    patched = text.encode()
    digest = sha256(patched).digest()
    name = "dotnet.native." + digest.hex()[:10] + ".js"
    (framework / name).write_bytes(patched)
    config = config.replace(native.name, name)
    config = config.replace(b64encode(sha256(data).digest()).decode(), b64encode(digest).decode())
    boot.write_text(config)
    native.unlink()


def main():
    with tempfile.TemporaryDirectory(prefix="package-", dir=BUILD) as temporary:
        dest = Path(temporary) / "dist"
        shutil.copytree(ROOT / "web", dest)
        for mode in ("jspi", "asyncify"):
            framework = BUILD / "publish" / mode / "wwwroot/_framework"
            target = dest / "_framework" / mode
            boot = (framework / "dotnet.js").read_text()

            # An incremental publish can leave older fingerprinted runtime files, DLLs, or sidecars.
            def stale_runtime(directory, names):
                if Path(directory) != framework:
                    return []
                return [
                    name for name in names
                    if name.endswith((".br", ".gz"))
                    or (
                        (name.startswith(("dotnet.native.", "dotnet.runtime.")) or name.endswith(".dll"))
                        and name not in boot
                    )
                ]

            shutil.copytree(framework, target, ignore=stale_runtime)
            if mode == "asyncify":
                patch_asyncify_runtime(target)
            strip_wasm_debug_sections(target)
        image = dest / "image"
        shutil.copytree(BUILD / "sdk/ikvm/image", image)
        paths = [entry.relative_to(image).as_posix() + ("/" if entry.is_dir() else "")
                 for entry in sorted(image.rglob("*"))]
        (dest / "image.json").write_text(json.dumps(paths) + "\n")

        game = dest / "game"
        game.mkdir()
        jar = game / "Mindustry.jar"
        shutil.copyfile(BUILD / "Mindustry.jar", jar)
        subprocess.run(["jar", "--update", "--file", jar, "-C", BUILD / "classes", "."], check=True)
        shutil.copyfile(ROOT / "LICENSE", game / "LICENSE")

        # Write precompressed sidecars last inside temporary dist so the atomic rename
        # publishes source binaries and sidecars together.
        precompress_framework(dest)

        out = ROOT / "dist"
        previous = Path(temporary) / "previous"
        if out.exists():
            out.rename(previous)
        try:
            dest.rename(out)
        except OSError:
            if previous.exists():
                previous.rename(out)
            raise
        print(f"Built {out}")


if __name__ == "__main__":
    main()
