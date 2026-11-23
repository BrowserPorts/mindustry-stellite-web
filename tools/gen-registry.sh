#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/../.build"
export PATH="$PWD/tools:$PWD/sdk/emsdk/bin:$PATH"
args=()
for lib in iava zip nio net prefs management management_ext javajpeg mlib_image lcms awt awt_headless fontmanager; do
    args+=("/ikvm/bin/lib$lib.so:sdk/ikvm/lib$lib.a")
done
python3 gen-static-libs.py --nm sdk/emsdk/bin/llvm-nm --wasm-objdump tools/wasm-objdump -o jdk-statics.c "${args[@]}" \
    "/native/libarc.so:libmindustry-arc.a" \
    "/native/libarc-freetype.so:libmindustry-freetype.a" \
    "/native/libsdl-arc.so:libmindustry-sdl.a"
