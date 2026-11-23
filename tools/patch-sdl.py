#!/usr/bin/env python3
from pathlib import Path
import re
import shutil
import subprocess

build = Path(__file__).resolve().parents[1] / ".build"
sdk = build / "sdk/emsdk"
root = build / "emscripten-ports/sdl2/SDL-release-2.28.4"


def compile_patch(source, text):
    patched = build / source.name
    patched.write_text(text)
    output = build / f"{source.name}.o"
    subprocess.run([
        sdk / "emscripten/emcc", "-O2", "-pthread",
        "-I", source.parent, "-I", root / "include", "-c", patched, "-o", output,
    ], check=True)
    return output


audio = root / "src/audio/emscripten/SDL_emscriptenaudio.c"
text = audio.read_text()
before = "this->spec.freq = EM_ASM_INT({"
if text.count(before) != 1:
    raise ValueError("The SDL audio backend changed")
# Web Audio's sample rate is stored on the browser thread.
audio_object = compile_patch(audio, text.replace(before, "this->spec.freq = MAIN_THREAD_EM_ASM_INT({"))

events = root / "src/video/emscripten/SDL_emscriptenevents.c"
text = events.read_text()
start = text.index("void Emscripten_RegisterEventHandlers")
end = text.index("void Emscripten_UnregisterEventHandlers", start)
# The game's worker stays in the native SDL loop. Process DOM events on the browser
# thread so SDL can write them to its shared event queue while the game runs.
handlers, count = re.subn(
    r"(emscripten_set_(?:mouse\w+|wheel|touch\w+|key\w+|focus|blur)_callback)\(([^;]+)\);",
    r"\1_on_thread(\2, EM_CALLBACK_THREAD_CONTEXT_MAIN_BROWSER_THREAD);",
    text[start:end],
)
if count != 15:
    raise ValueError("The SDL input backend changed")
events_object = compile_patch(events, text[:start] + handlers + text[end:])

base = build / "emscripten-cache/sysroot/lib/wasm32-emscripten/libSDL2-mt.a"
library = build / "libSDL2-mindustry.a"
temporary = library.with_suffix(".tmp")
shutil.copyfile(base, temporary)
subprocess.run([sdk / "bin/llvm-ar", "r", temporary, audio_object, events_object], check=True)
temporary.replace(library)
