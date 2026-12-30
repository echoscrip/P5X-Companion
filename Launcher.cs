// One-file Windows launcher. Run as the player, never as administrator.
// The four embedded files are the same plain source/data as the Live ZIP.
// No installer, self-replacement, drivers, startup items or network client.
// The app window checks GitHub for a newer release; the player downloads it in their browser.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("P5X Companion")]
[assembly: AssemblyDescription("Local inventory JSON exporter")]
[assembly: AssemblyVersion("0.7.0.0")]

internal static class Companion {
    static readonly string[] Files = {"companion.py", "reader.py", "catalog.json", "Browse.html"};
    static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);

    // Do not resolve an interpreter in Downloads, the current directory or on PATH.
    static string Interpreter() {
        const string key = @"\Software\Python\PythonCore\3.14\InstallPath";
        foreach (string hive in new[] {"HKEY_CURRENT_USER", "HKEY_LOCAL_MACHINE"}) {
            var path = Registry.GetValue(hive + key, "WindowedExecutablePath", null) as string;
            if (path != null && Path.IsPathRooted(path) && Path.GetFileName(path).Equals(
                    "pythonw.exe", StringComparison.OrdinalIgnoreCase) && File.Exists(path))
                return path;
        }
        foreach (string folder in new[] {
            Path.Combine(Local, "Python", "pythoncore-3.14-64"),
            Path.Combine(Local, "Programs", "Python", "Python314"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Python314")
        }) {
            string path = Path.Combine(folder, "pythonw.exe");
            if (File.Exists(path)) return path;
        }
        throw new FileNotFoundException("Install 64-bit Python 3.14 with Tk from python.org. " +
            "If you use a custom installation, run the Live ZIP with your interpreter instead.");
    }

    [STAThread]
    static int Main(string[] args) {
        bool check = args.Length == 1 && args[0] == "--preflight";
        if (!check && args.Length != 0) {
            MessageBox.Show("Open the launcher without arguments. For CLI options, use the Live ZIP.", "Companion");
            return 2;
        }
        string root = Path.Combine(Local, "P5X Companion");
        string work = Path.Combine(root, "session-" + Guid.NewGuid().ToString("N"));
        try {
            string python = Interpreter();
            Directory.CreateDirectory(work);
            foreach (string name in Files) {
                using (var input = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
                using (var output = new FileStream(Path.Combine(work, name), FileMode.CreateNew, FileAccess.Write))
                    input.CopyTo(output);
            }
            var start = new ProcessStartInfo {
                FileName = python,
                WorkingDirectory = work,
                UseShellExecute = false,
                Arguments = "-I -S -B companion.py " + (check ? "--preflight" :
                    "--out \"" + Path.Combine(root, "Exports") + "\"")
            };
            using (var child = Process.Start(start)) {
                child.WaitForExit();
                if (child.ExitCode != 0)
                    throw new ApplicationException("Companion could not start. Check Python 3.14 with Tk, " +
                        "or use the Live ZIP to see the full error.");
            }
            return 0;
        } catch (Exception error) {
            if (!check) MessageBox.Show(error.Message, "Companion", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return 1;
        } finally {
            // Never enumerate or remove the player's Exports folder.
            if (Directory.Exists(work)) {
                try {
                    foreach (string name in Files) File.Delete(Path.Combine(work, name));
                    Directory.Delete(work, false);
                } catch (IOException) {} catch (UnauthorizedAccessException) {}
            }
        }
    }
}
