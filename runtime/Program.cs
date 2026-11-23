using System;
using System.IO;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.JavaScript;
using System.Threading.Tasks;

partial class Program
{
    private const string GameJar = "/game/Mindustry.jar";
    private const string SaveDirectory = "/saves/mindustry";

    public static void Main() { }

    [DllImport("host")] private static extern int mount_saves();
    [DllImport("host")] private static extern int mount_image(string url);
    [DllImport("host")] private static extern int mount_game(string url);
    [DllImport("host")] private static extern int image_directory(string path);
    [DllImport("host")] private static extern int image_file(string path);

    [JSExport]
    internal static Task Start(string root, string[] imagePaths, bool mobile, int width, int height)
    {
        Check(mount_image(root + "image"), "Java runtime image");
        Check(mount_game(root + "game"), "Mindustry game files");
        foreach (var path in imagePaths)
        {
            var target = "/ikvm/" + path.TrimEnd('/');
            var result = path.EndsWith('/') ? image_directory(target) : image_file(target);
            Check(result, target);
        }

        Check(mount_saves(), "browser storage");
        Directory.CreateDirectory(SaveDirectory);
        Directory.SetCurrentDirectory(SaveDirectory);
        File.WriteAllText("/ikvm.properties", "ikvm.home=/ikvm");
        Directory.CreateDirectory("/native");
        foreach (var name in new[] { "arc", "arc-freetype", "sdl-arc" })
            File.WriteAllText($"/native/lib{name}.so", "");

        var properties = new (string Name, string Value)[] {
            ("user.dir", SaveDirectory),
            ("sun.nio.fs.chdirAllowed", "true"),
            ("java.awt.headless", "true"),
            ("os.name", "Linux"),
            ("os.arch", "wasm32"),
            ("nodiscord", "true"),
            ("SDL2_STATIC", "true"),
            ("mindustry.data.dir", SaveDirectory),
            ("mindustry.web.native", "true"),
        };
        AppContext.SetData("IKVM.Properties", string.Join(';', Array.ConvertAll(properties, property => property.Name)));
        foreach (var property in properties)
            AppContext.SetData(property.Name, property.Value);

        try
        {
            RunGame(mobile, width, height);
            return Task.CompletedTask;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error);
            throw;
        }
    }

    private static void Check(int result, string path)
    {
        if (result < 0) throw new IOException($"Cannot mount {path} ({result})");
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void RunGame(bool mobile, int width, int height)
    {
        var loader = new java.net.URLClassLoader([java.net.URI.create("file:" + GameJar).toURL()]);
        java.lang.Thread.currentThread().setContextClassLoader(loader);
        var main = java.lang.Class.forName("mindustry.desktop.DesktopLauncher", true, loader);
        string[] args = ["-gl", "3.3", "-maximized", "false", "-width", width.ToString(), "-height", height.ToString()];
        if (mobile) args = [..args, "-testMobile"];
        var mainMethod = main.getMethod("main", [java.lang.Class.forName("[Ljava.lang.String;")]);
        try
        {
            mainMethod.invoke(null, [args]);
        }
        catch (java.lang.reflect.InvocationTargetException error)
        {
            var cause = error.getCause();
            throw cause;
        }
    }
}
