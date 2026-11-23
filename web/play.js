const canvas = document.querySelector("#canvas");
const launch = document.querySelector("#launch");
const modes = document.querySelector("#modes");
const status = document.querySelector("#status");
const root = new URL(".", location.href);

async function start(mobile) {
  modes.hidden = true;
  status.textContent = "Loading Mindustry";

  try {
    if (!crossOriginIsolated || !navigator.gpu) {
      throw new Error("Mindustry requires a cross-origin isolated browser with WebGPU");
    }
    const supportsJSPI = typeof WebAssembly.Suspending === "function" &&
      typeof WebAssembly.promising === "function";
    const mode = supportsJSPI ? "jspi" : "asyncify";

    window.WINK_GL_MAIN = true;
    Atomics.waitAsync = undefined;

    const { dotnet } = await import(`./_framework/${mode}/dotnet.js`);
    const deviceScale = () => Math.min(2, devicePixelRatio);
    const dimensions = () => [Math.round(canvas.clientWidth * deviceScale()), Math.round(canvas.clientHeight * deviceScale())];
    const [width, height] = dimensions();
    canvas.width = width;
    canvas.height = height;
    const runtime = await dotnet
      .withConfig({ pthreadPoolInitialSize: 8 })
      .withEnvironmentVariable("WINK_GL_MAIN", "1")
      .withEnvironmentVariable("MINDUSTRY_FORCE_WAYLAND", "1")
      .withEnvironmentVariable("DOTNET_PROCESSOR_COUNT", "4")
      .withModuleConfig({
        canvas,
        onMindustryFrame() {
          launch.hidden = true;
          canvas.focus();
        },
      })
      .create();
    const resize = new ResizeObserver(() => runtime.Module._mindustry_resize?.apply(null, dimensions()));
    resize.observe(canvas);
    try {
      const imagePaths = await fetch(new URL("image.json", root)).then(response => {
        if (!response.ok) throw new Error("Could not load the Java runtime manifest");
        return response.json();
      });
      const exports = await runtime.getAssemblyExports("MindustryWeb");
      await runtime.runMain();
      await exports.Program.Start(root.href, imagePaths, mobile, width, height);
      status.textContent = "Mindustry closed";
    } finally {
      resize.disconnect();
    }
  } catch (error) {
    console.error(error);
    status.textContent = error instanceof Error ? error.message : String(error);
  }
  launch.hidden = false;
  modes.hidden = false;
}

document.querySelector("#desktop").addEventListener("click", () => start(false));
document.querySelector("#touch").addEventListener("click", () => start(true));
