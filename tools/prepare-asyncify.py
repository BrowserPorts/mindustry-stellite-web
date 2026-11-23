#!/usr/bin/env python3
import re
from pathlib import Path

BUILD = Path(__file__).resolve().parents[1] / ".build"
SDK = BUILD / "sdk"
OUT = BUILD / "asyncify"
OUT.mkdir(exist_ok=True)
WINK_IMPORTS = (
    "gex_wgpu_jspi_wait", "wvk_js_wait", "wink_js_yield_frame",
)
GLFW_IMPORTS = tuple("emscripten_glfw3_context_jspi_" + name for name in (
    "settimeout", "posttask", "sleep", "raf",
))


def replace_once(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f"Wink runtime changed at {before}")
    return text.replace(before, after)


def asyncify_imports(text, functions):
    for name in functions:
        symbol = "_" + name
        patch = (
            f"var original_{name} = {symbol}; "
            f"{symbol} = function () {{ var args = arguments; "
            f"return Asyncify.handleSleep(function (resume) {{ "
            f"var result = original_{name}.apply(null, args); "
            f"if (result && result.then) result.then(resume); else resume(result); }}); }};"
        )
        pattern = rf"({name}__postset:\s*)([\"'])[^\r\n]+?\2,"
        text, count = re.subn(pattern, lambda match: match[1] + '"' + patch + '",', text)
        if count != 1:
            raise ValueError(f"Wink runtime changed at {name}")
    return text


def main():
    wink = (SDK / "wink-js/04-library_wink.js").read_text()
    acquire = wink.index("  wink_js_acquire_device: function () {")
    acquire_end = wink.index("  // wgpuInstanceCreateSurface", acquire)
    wink = wink[:acquire] + """  wink_js_acquire_device: function () {
    var device = Module['winkDevice'] || Module['preinitializedWebGPUDevice'];
    return device ? WINK.adopt(device) : 0;
  },

""" + wink[acquire_end:]
    start = wink.index("    runQueue: async function (queue) {")
    end = wink.index("    wakeAll: function () {", start)
    wink = wink[:start] + """    runQueue: async function (queue) {
      if (!WINK.prepared) {
        WINK.prepared = true;
        if (!Module['winkDevice'] && !Module['preinitializedWebGPUDevice']) {
          var adapter = await navigator['gpu']['requestAdapter'](
              Module['winkAdapterOptions'] || {'powerPreference': 'high-performance'});
          if (!adapter) throw new Error('No WebGPU adapter available');
          var desc = WINK.descriptor(adapter);
          if (Module['winkDeviceDescriptor']) desc = Module['winkDeviceDescriptor'](adapter, desc) || desc;
          Module['winkDevice'] = await adapter['requestDevice'](desc);
        }
      }
      wasmExports['wink_main_run_queue'](queue);
      if (Asyncify.currData) return Asyncify.whenDone();
    },

    suspend: function (promise) {
      return promise;
    },

""" + wink[end:]
    wink = replace_once(wink, """    return (typeof WebAssembly.Suspending == 'function' &&
            typeof WebAssembly.promising == 'function') ? 1 : 0;""", "    return 1;")
    (OUT / "wink.js").write_text(asyncify_imports(wink, WINK_IMPORTS))

    glfw = (SDK / "lib_emscripten_glfw3.js").read_text()
    (OUT / "glfw.js").write_text(asyncify_imports(glfw, GLFW_IMPORTS))


if __name__ == "__main__":
    main()
