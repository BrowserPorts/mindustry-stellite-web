#!/usr/bin/env python3
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / ".build"
SDK = BUILD / "sdk/emsdk"
OBJECTS = BUILD / "objects"
INCLUDES = [
    BUILD / "include",
    ROOT / "native",
    BUILD / "emscripten-cache/sysroot/include/SDL2",
    BUILD / "soloud/include",
    BUILD / "soloud/src/audiosource/wav",
    BUILD / "freetype/include",
]


def compile_one(source):
    target = OBJECTS / f"{source.stem}.o"
    compiler = SDK / ("emscripten/emcc" if source.suffix == ".c" else "emscripten/em++")
    args = [compiler, "-O2", "-pthread", "-fwasm-exceptions"]
    for include in [source.parent, *INCLUDES]:
        args.extend(["-I", include])
    if source.name == "arc_backend_sdl_jni_SDL.cpp":
        args.extend(["-DMINDUSTRY_REPLACE_SDL_GL", "-include", ROOT / "native/wink-sdl.h"])
    args.extend(["-DWITH_SDL2_STATIC", "-DSOLOUD_MAX_VOICE_COUNT=100", "-c", source, "-o", target])
    subprocess.run(args, check=True)
    return target


def main():
    OBJECTS.mkdir(exist_ok=True)
    audio = []
    for name in ("core", "audiosource/wav", "filter", "backend/sdl2_static"):
        audio.extend(source for source in (BUILD / "soloud/src" / name).iterdir() if source.suffix in (".c", ".cpp"))
    groups = {
        "arc": sorted((BUILD / "jni/arc-core").glob("*.cpp")) + sorted(audio),
        "freetype": sorted((BUILD / "jni/freetype").glob("*.cpp")),
        "sdl": [
            BUILD / "jni/browser-sdl/arc_backend_sdl_jni_SDL.cpp",
            BUILD / "jni/backend-sdl/arc_backend_sdl_jni_SDLGL.cpp",
            ROOT / "native/wink-sdl.c",
        ],
    }

    with ThreadPoolExecutor(max_workers=min(os.cpu_count() or 1, 8)) as pool:
        for name, sources in groups.items():
            if not sources:
                raise ValueError(f"Missing native sources for {name}")
            library = BUILD / f"libmindustry-{name}.a"
            temporary = library.with_suffix(".tmp")
            temporary.unlink(missing_ok=True)
            objects = list(pool.map(compile_one, sources))
            subprocess.run([SDK / "bin/llvm-ar", "rcs", temporary, *objects], check=True)
            temporary.replace(library)


if __name__ == "__main__":
    main()
