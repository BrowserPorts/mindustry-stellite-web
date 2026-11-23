#!/usr/bin/env python3
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"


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

            # An incremental publish can leave older fingerprinted runtime files.
            def stale_runtime(directory, names):
                if Path(directory) != framework:
                    return []
                return [name for name in names if name.startswith(("dotnet.native.", "dotnet.runtime."))
                        and name not in boot]

            shutil.copytree(framework, target, ignore=stale_runtime)
            if mode == "asyncify":
                patch_asyncify_runtime(target)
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
