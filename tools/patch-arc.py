#!/usr/bin/env python3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARC = ROOT / ".build/arc"
OUTPUT = ROOT / ".build/java"


def patch_file(source, name, replacements):
    text = source.read_text()
    for old, new in replacements:
        if text.count(old) != 1:
            raise ValueError(f"Upstream source changed in {name}: {old}")
        text = text.replace(old, new)
    output = OUTPUT / name
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text)


def patch(component, name, replacements):
    patch_file(ARC / component / "src" / name, name, replacements)


def main():
    patch_file(ROOT / ".build/DesktopLauncher.java", "mindustry/desktop/DesktopLauncher.java", [
        ("        return steam ? SVars.net : new ArcNetProvider();",
         "        return new BrowserNetProvider();"),
        ("            Version.init();\n",
         "            Version.init();\n            mindustry.web.StelliteWatermark.install();\n"),
    ])
    patch("arc-core", "arc/util/SharedLibraryLoader.java", [
        ("if(isAndroid)\n", 'if(OS.hasProp("mindustry.web.native"))\n'
         '                    System.load("/native/lib" + libraryName + ".so");\n'
         '                else if(isAndroid)\n'),
    ])
    backend = "backends/backend-sdl"
    patch(backend, "arc/backend/sdl/jni/SDL.java", [
        ("SDL_EVENT_TEXT_EDIT = 8,", "SDL_EVENT_TEXT_EDIT = 8,\n    SDL_EVENT_FINGER = 9,"),
        # Links go to the page, which asks the Stellite player to open them (native/wink-sdl.c)
        ("    public static native boolean SDL_SetHint(String name, String value); /*",
         "    public static native void openURL(String url); /*\n"
         "        mindustry_open_url(url);\n"
         "    */\n\n"
         "    public static native boolean SDL_SetHint(String name, String value); /*"),
        ("                case SDL_MOUSEMOTION:", """                case SDL_FINGERDOWN:
                case SDL_FINGERMOTION:
                case SDL_FINGERUP:
                    data[0] = 9;
                    data[1] = e.type == SDL_FINGERDOWN ? 0 : e.type == SDL_FINGERMOTION ? 1 : 2;
                    data[2] = (jint)(Uint64)e.tfinger.fingerId;
                    data[3] = (jint)((Uint64)e.tfinger.fingerId >> 32);
                    data[4] = (jint)(e.tfinger.x * 1000000);
                    data[5] = (jint)(e.tfinger.y * 1000000);
                    break;
                case SDL_MOUSEMOTION:"""),
    ])
    patch(backend, "arc/backend/sdl/SdlApplication.java", [
        ("inputs[0] == SDL_EVENT_TEXT_EDIT)", "inputs[0] == SDL_EVENT_TEXT_EDIT || inputs[0] == SDL_EVENT_FINGER)"),
        ("check(SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS));",
         'SDL_SetHint("SDL_EMSCRIPTEN_ASYNCIFY", "0");\n'
         '        SDL_SetHint("SDL_TOUCH_MOUSE_EVENTS", "0");\n'
         '        SDL_SetHint("SDL_MOUSE_TOUCH_EVENTS", "0");\n'
         '        check(SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS));'),
        # A page has no desktop to hand a link to: the watermark and the game's own link buttons open theirs
        # through the page
        ("        Threads.daemon(() -> {\n            if(OS.isMac){\n                OS.execSafe(\"open\", url);",
         "        if(OS.hasProp(\"mindustry.web.native\")){\n"
         "            SDL.openURL(url);\n"
         "            return true;\n"
         "        }\n\n"
         "        Threads.daemon(() -> {\n            if(OS.isMac){\n                OS.execSafe(\"open\", url);"),
    ])
    patch(backend, "arc/backend/sdl/SdlInput.java", [
        ("    //handle encoded input data", """    private final TouchPointers touch = new TouchPointers();
    private boolean touchedThisFrame;

    private void handleFinger(int[] input){
        long finger = (long)input[3] << 32 | (input[2] & 0xffffffffL);
        int action = input[1];
        int x = Math.round(input[4] * (Core.graphics.getWidth() / 1000000f));
        int y = Core.graphics.getHeight() - Math.round(input[5] * (Core.graphics.getHeight() / 1000000f));
        int slot = touch.update(finger, action, x, y);
        if(slot < 0) return;

        if(action == 0){
            touchedThisFrame = true;
            queue.touchDown(x, y, slot, KeyCode.mouseLeft);
        }else if(action == 1){
            queue.touchDragged(x, y, slot);
        }else{
            queue.touchUp(x, y, slot, KeyCode.mouseLeft);
        }
    }

    //handle encoded input data"""),
        ("if(type == SDL_EVENT_KEYBOARD){", "if(type == SDL_EVENT_FINGER){\n            handleFinger(input);\n        }else if(type == SDL_EVENT_KEYBOARD){"),
        ("deltaX = deltaY = 0;", "deltaX = deltaY = 0;\n        touch.endFrame();\n        touchedThisFrame = false;"),
        ("return mouseX;", "return touch.owns(0) ? touch.x[0] : mouseX;"),
        ("return mouseY;", "return touch.owns(0) ? touch.y[0] : mouseY;"),
        ("return pointer == 0 ? mouseX : 0;", "return touch.owns(pointer) ? touch.x[pointer] : pointer == 0 ? mouseX : 0;"),
        ("return pointer == 0 ? mouseY : 0;", "return touch.owns(pointer) ? touch.y[pointer] : pointer == 0 ? mouseY : 0;"),
        ("return pointer == 0 ? deltaX : 0;", "return touch.owns(pointer) ? touch.dx[pointer] : pointer == 0 ? deltaX : 0;"),
        ("return pointer == 0 ? deltaY : 0;", "return touch.owns(pointer) ? touch.dy[pointer] : pointer == 0 ? deltaY : 0;"),
        ("return keyDown(KeyCode.mouseLeft)", "return touch.count != 0 || keyDown(KeyCode.mouseLeft)"),
        ("return keyTap(KeyCode.mouseLeft)", "return touchedThisFrame || keyTap(KeyCode.mouseLeft)"),
        ("public boolean isTouched(int pointer){\n        return false;",
         "public boolean isTouched(int pointer){\n        return touch.owns(pointer) && touch.active[pointer];"),
    ])


if __name__ == "__main__":
    main()
