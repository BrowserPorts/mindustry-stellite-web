#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

mkdir -p .build/{downloads,jnigen,include/GL,tools,ikvm/src/libjvm}

download() {
    local url=$1 target=$2
    if [ ! -s "$target" ]; then
        curl -fLsS --retry 2 "$url" -o "$target.part"
        mv "$target.part" "$target"
    fi
}

unpack_tar() {
    local url=$1 name=$2
    if [ ! -d ".build/$name" ]; then
        download "$url" ".build/downloads/$name.tar.gz"
        mkdir -p ".build/$name.unpack"
        tar -xzf ".build/downloads/$name.tar.gz" --strip-components=1 -C ".build/$name.unpack"
        mv ".build/$name.unpack" ".build/$name"
    fi
}

runtime=https://github.com/r58Playz/FNA-WASM-Build/releases/download/a4cf568d-5754-41c0-8385-3a37fe70e664
ikvm=https://github.com/r58Playz/IKVM-WASM-Build/releases/download/e1058610-d34d-472c-9155-7413b710e239
case "$(uname -sm)" in
    "Linux x86_64") suffix="" ;;
    "Darwin arm64") suffix="-osx-arm64" ;;
    *) echo "A Linux x64 or macOS arm64 build host is required" >&2; exit 1 ;;
esac

if [ ! -d .build/sdk ]; then
    if [ -n "${MINDUSTRY_IKVM_SDK:-}" ]; then
        ln -s "$(cd "$MINDUSTRY_IKVM_SDK" && pwd)" .build/sdk
    else
        mkdir -p .build/sdk.unpack
        download "$runtime/dotnet-jspi-jit$suffix.zip" .build/downloads/dotnet.zip
        download "$runtime/emsdk$suffix.zip" .build/downloads/emsdk.zip
        download "$ikvm/ikvm-wasm-bundle.zip" .build/downloads/ikvm.zip
        download "$ikvm/wink-js-mt.zip" .build/downloads/wink-js.zip
        unzip -qo .build/downloads/dotnet.zip -d .build/sdk.unpack/dotnet
        unzip -qo .build/downloads/emsdk.zip -d .build/sdk.unpack
        unzip -qo .build/downloads/ikvm.zip -d .build/sdk.unpack/ikvm
        unzip -qo .build/downloads/wink-js.zip -d .build/sdk.unpack/wink-js
        for lib in glfw3 wink wink_webgpu wink_tint; do
            download "$ikvm/lib$lib-mt.a" ".build/sdk.unpack/lib$lib.a"
        done
        download "$ikvm/lib_emscripten_glfw3-mt.js" .build/sdk.unpack/lib_emscripten_glfw3.js
        mv .build/sdk.unpack .build/sdk
    fi
fi

# The runtime release above pins Emscripten 3.1.56. A shared SDK (MINDUSTRY_IKVM_SDK) that another project has
# moved to a newer Emscripten or IKVM builds a .NET worker this port's runtime cannot load
emscripten=$(cat .build/sdk/emsdk/emscripten/emscripten-version.txt)
if [ "$emscripten" != '"3.1.56"' ]; then
    echo ".build/sdk has Emscripten $emscripten, and this port needs the pinned 3.1.56 release" >&2
    exit 1
fi

if [ ! -d .build/dotnet-asyncify ]; then
    download "$runtime/dotnet-jit$suffix.zip" .build/downloads/dotnet-asyncify.zip
    unzip -qo .build/downloads/dotnet-asyncify.zip -d .build/dotnet-asyncify.unpack
    mv .build/dotnet-asyncify.unpack .build/dotnet-asyncify
fi

download https://github.com/Anuken/Mindustry/releases/download/v160.8/Mindustry.jar .build/Mindustry.jar
digest=$(shasum -a 256 .build/Mindustry.jar | cut -d ' ' -f 1)
if [ "$digest" != "6dd6da921d5021a84823456e05b477ee8de8511990d40de850b37dd0905152f2" ]; then
    echo "Mindustry.jar differs from the v160.8 release used by this port" >&2
    exit 1
fi

download https://raw.githubusercontent.com/Anuken/Mindustry/v160.8/desktop/src/mindustry/desktop/DesktopLauncher.java .build/DesktopLauncher.java

unpack_tar https://codeload.github.com/Anuken/Arc/tar.gz/7445105cd2 arc
unpack_tar https://codeload.github.com/Anuken/soloud/tar.gz/eb83070e62e9edd3acc46cebbe345803c842620b soloud
unpack_tar https://codeload.github.com/freetype/freetype/tar.gz/refs/tags/VER-2-14-3 freetype

maven=https://repo.maven.apache.org/maven2
for artifact in \
    com/badlogicgames/jnigen/jnigen-core/3.1.2/jnigen-core-3.1.2 \
    com/badlogicgames/jnigen/jnigen-commons/3.1.2/jnigen-commons-3.1.2 \
    com/github/javaparser/javaparser-core/3.14.14/javaparser-core-3.14.14 \
    org/slf4j/slf4j-api/2.0.16/slf4j-api-2.0.16; do
    download "$maven/$artifact.jar" ".build/jnigen/${artifact##*/}.jar"
done

download https://raw.githubusercontent.com/KhronosGroup/OpenGL-Registry/6af574a14089ccfee87efe230ebcdd8742859813/api/GL/glcorearb.h .build/include/GL/glcorearb.h
download https://raw.githubusercontent.com/nothings/stb/013ac3beddff3dbffafd5177e7972067cd2b5083/stb_image.h .build/include/stb_image.h
download https://raw.githubusercontent.com/r58Playz/IKVM-WASM-Build/28c12d731ea44b265a511e6be02dcae9c2687f15/tools/ikvm/gen-static-libs.py .build/gen-static-libs.py
download https://raw.githubusercontent.com/r58Playz/ikvm/1bb8e863b5447f1b01cbbb14b780b3f036174c3a/src/libjvm/jvm_emscripten_dynlib.h .build/ikvm/src/libjvm/jvm_emscripten_dynlib.h
unzip -joq .build/jnigen/jnigen-core-3.1.2.jar '*/headers/jni.h' '*/headers/linux/jni_md.h' -d .build/include

if [ ! -x .build/tools/wasm-objdump ]; then
    download https://registry.npmjs.org/wabt/-/wabt-1.0.39.tgz .build/downloads/wabt.tgz
    tar -xzf .build/downloads/wabt.tgz -C .build/tools --strip-components=2 package/bin/wasm-objdump
fi

if [ ! -f .build/emscripten-cache/sysroot/lib/wasm32-emscripten/libSDL2-mt.a ]; then
    EM_CACHE="$PWD/.build/emscripten-cache" EM_FROZEN_CACHE="" EM_PORTS="$PWD/.build/emscripten-ports" \
        .build/sdk/emsdk/emscripten/embuilder build sdl2-mt
fi

download https://raw.githubusercontent.com/r58Playz/ikvmcraft/6d1a3ed47744ddef0bad02015c2dc42d77c21ce6/loader/IkvmPInvoke.cs .build/IkvmPInvoke.cs
