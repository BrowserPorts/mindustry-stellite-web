const canvas = document.querySelector("#canvas");
const launch = document.querySelector("#launch");
const status = document.querySelector("#status");
const root = new URL(".", location.href);

// Mindustry's touch interface where the device is touch first, by the rule Stellite uses to show its
// own mobile controls (src/client/layout.ts in the Stellite app): the main pointer is coarse, or the
// device cannot hover
const touchFirst = () => matchMedia("(pointer: coarse)").matches || matchMedia("(hover: none)").matches;

function detectMemoryTier() {
  try {
    const param = new URLSearchParams(location.search).get("st_mem");
    if (param === "critical" || param === "constrained" || param === "standard") return param;
  } catch {}
  const dm = navigator.deviceMemory;
  const cros = /\bCrOS\b/i.test(navigator.userAgent || "");
  if (typeof dm === "number" && dm <= 2) return "critical";
  if ((typeof dm === "number" && dm <= 4) || cros) return "constrained";
  return "standard";
}

async function start(mobile) {
  status.textContent = "Loading Mindustry";
  const memTier = detectMemoryTier();
  const lowMem = memTier !== "standard";
  let capturedDevice = null;
  let activeRuntime = null;
  let activeResize = null;
  let tornDown = false;

  if (typeof GPUAdapter !== "undefined" && GPUAdapter.prototype && typeof GPUAdapter.prototype.requestDevice === "function") {
    const origRequestDevice = GPUAdapter.prototype.requestDevice;
    GPUAdapter.prototype.requestDevice = function (...args) {
      return origRequestDevice.apply(this, args).then(device => {
        capturedDevice = device;
        return device;
      });
    };
  }

  const teardown = () => {
    if (tornDown) return;
    tornDown = true;
    try { activeResize?.disconnect(); } catch {}
    activeResize = null;
    try { canvas.getContext("webgpu")?.unconfigure?.(); } catch {}
    try { capturedDevice?.destroy?.(); } catch {}
    capturedDevice = null;
    try { activeRuntime?.Module?.PThread?.terminateAllThreads?.(); } catch {}
    try { canvas.width = 0; canvas.height = 0; } catch {}
    activeRuntime = null;
  };
  window.addEventListener("pagehide", teardown, { once: true });
  window.addEventListener("beforeunload", teardown, { once: true });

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
    const deviceScale = () => (lowMem ? 1 : Math.min(1.5, devicePixelRatio));
    const dimensions = () => [Math.round(canvas.clientWidth * deviceScale()), Math.round(canvas.clientHeight * deviceScale())];
    const [width, height] = dimensions();
    canvas.width = width;
    canvas.height = height;
    const poolSize = lowMem ? 4 : 6;
    const cpuCount = lowMem ? "2" : "4";
    const gcParams = memTier === "critical"
      ? "nursery-size=16m,soft-heap-limit=512m"
      : memTier === "constrained"
        ? "nursery-size=32m,soft-heap-limit=768m"
        : null;
    let builder = dotnet
      .withConfig({ pthreadPoolInitialSize: poolSize })
      .withEnvironmentVariable("WINK_GL_MAIN", "1")
      .withEnvironmentVariable("MINDUSTRY_FORCE_WAYLAND", "1")
      .withEnvironmentVariable("DOTNET_PROCESSOR_COUNT", cpuCount);
    if (gcParams) {
      builder = builder.withEnvironmentVariable("MONO_GC_PARAMS", gcParams);
    }
    const runtime = await builder
      .withModuleConfig({
        canvas,
        mindustryFetchBudgetBytes: lowMem ? 16 * 1024 * 1024 : 24 * 1024 * 1024,
        onMindustryFrame() {
          launch.hidden = true;
          canvas.focus();
        },
      })
      .create();
    activeRuntime = runtime;
    const resize = new ResizeObserver(() => runtime.Module._mindustry_resize?.apply(null, dimensions()));
    activeResize = resize;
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
}

start(touchFirst());
