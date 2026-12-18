#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [ -n "${JAVA_HOME:-}" ]; then export PATH="$JAVA_HOME/bin:$PATH"; fi
if [ -n "${DOTNET_ROOT:-}" ]; then export PATH="$DOTNET_ROOT:$PATH"; fi

tools/prepare.sh
python3 tools/patch-sdl.py
python3 tools/patch-arc.py

mkdir -p .build/classes
for component in arc-core extensions/freetype backends/backend-sdl; do
    java -cp '.build/jnigen/*' tools/GenerateJni.java ".build/arc/$component/src" .build/Mindustry.jar ".build/jni/${component##*/}"
done
java -cp '.build/jnigen/*' tools/GenerateJni.java .build/java .build/Mindustry.jar .build/jni/browser-sdl
find .build/java java -name '*.java' > .build/browser-sources
javac --release 17 -cp .build/Mindustry.jar -d .build/classes @.build/browser-sources
cp -R resources/. .build/classes/

python3 tools/gen-gl.py
python3 tools/build-native.py
tools/gen-registry.sh
python3 tools/gen-trampolines.py

sdk="$PWD/.build/sdk/emsdk"
export PATH="$sdk/emscripten:$sdk/bin:$PATH"
export EM_CONFIG="$sdk/emscripten/.emscripten"
export DOTNET_CLI_TELEMETRY_OPTOUT=1
python3 tools/prepare-asyncify.py
for mode in jspi asyncify; do
    dotnet publish runtime/MindustryWeb.csproj -c Release --nodereuse:false \
        -p:SuspensionMode="$mode" -p:IntermediateOutputPath="obj/$mode/" \
        -p:OutputPath="bin/$mode/" -p:PublishDir="$PWD/.build/publish/$mode/"
done
python3 tools/package.py
