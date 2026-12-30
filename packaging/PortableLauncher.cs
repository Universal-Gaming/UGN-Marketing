// UGN Studios: single-file Windows launcher for the embedded, verified portable application.
// Compiled x64 against the Windows .NET Framework. No installer or administrator access.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;

[assembly: AssemblyTitle("UGN Marketing")]
[assembly: AssemblyDescription("UGN Studios - Preview 24 portable local marketing workstation")]
[assembly: AssemblyCompany("UGN Studios")]
[assembly: AssemblyProduct("UGN Marketing")]
[assembly: AssemblyVersion("23.0.0.0")]
[assembly: AssemblyFileVersion("23.0.0.0")]
namespace UGN.Marketing {
    static class Launcher {
        const string Prefix = "UGN-Marketing-Preview-24/";
        const string Marker = ".ugn-payload.sha256";
        const long MaxUnpacked = 256L * 1024 * 1024;
        static readonly Assembly Assembly = typeof(Launcher).Assembly;
        static int Main(string[] args) {
            bool noBrowser = Array.IndexOf(args, "--no-browser") >= 0;
            try {
                foreach (string a in args)
                    if (a != "--no-browser" && a != "--extract-only" && a != "--video")
                        throw new ArgumentException("Supported options: --no-browser, --extract-only, --video.");
                string exe = Assembly.Location;
                string home = Path.GetDirectoryName(exe);
                // Each named executable in its own folder is independent. Never silently overwrite earlier data.
                string root = Path.Combine(home, Path.GetFileNameWithoutExtension(exe) + "-files");
                string hash;
                using (var stream = Assembly.GetManifestResourceStream("UGN.Hash"))
                using (var reader = new StreamReader(stream, Encoding.ASCII)) hash = reader.ReadToEnd().Trim().ToLowerInvariant();
                if (hash.Length != 64) throw new InvalidDataException("Embedded package checksum is missing.");
                try { Console.Title = "UGN Marketing - Preview 24"; } catch (IOException) { }
                Console.WriteLine("UGN STUDIOS | UGN Marketing Preview 24");
                Console.WriteLine("Application files and local data: " + root);
                // Exclusive first-run lock. An existing lock file is harmless; open handles determine ownership.
                using (FileStream guard = new FileStream(root + ".extract.lock", FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None)) {
                    if (Directory.Exists(root)) CheckExisting(root, hash);
                    else Extract(root, hash);
                }
                if (Array.IndexOf(args, "--extract-only") >= 0) {
                    Console.WriteLine("Portable files verified and ready.");
                    return 0;
                }
                bool video = Array.IndexOf(args, "--video") >= 0;
                string interpreter = Path.Combine(root, video ? @"engine\venv\Scripts\python.exe" : @"runtime\python.exe");
                if (!File.Exists(interpreter))
                    throw new FileNotFoundException(video ? "Video engine is not installed. Open the extracted folder and run Install Video Engine.cmd." : "Bundled Python is missing. Use a fresh copy of the executable.");
                var start = new ProcessStartInfo(interpreter, "launch.py" + (video ? "" : " --ui-only") + (noBrowser ? " --no-browser" : ""));
                start.WorkingDirectory = root;
                start.UseShellExecute = false;
                start.RedirectStandardOutput = true;
                start.RedirectStandardError = true;
                Console.WriteLine("Starting the local workstation. Keep this window open; Ctrl+C closes it.");
                using (var child = new Process()) {
                    child.StartInfo = start;
                    child.OutputDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) { Console.WriteLine(e.Data); Console.Out.Flush(); } };
                    child.ErrorDataReceived += delegate(object sender, DataReceivedEventArgs e) { if (e.Data != null) { Console.Error.WriteLine(e.Data); Console.Error.Flush(); } };
                    ConsoleCancelEventHandler handler = delegate(object sender, ConsoleCancelEventArgs e) { e.Cancel = true; };
                    Console.CancelKeyPress += handler;
                    try {
                        if (!child.Start()) throw new InvalidOperationException("Unable to start bundled Python.");
                        child.BeginOutputReadLine(); child.BeginErrorReadLine();
                        child.WaitForExit(); // Flush asynchronous output handlers.
                        if (child.ExitCode != 0) throw new InvalidOperationException("The local workstation exited with code " + child.ExitCode + ".");
                        return 0;
                    } finally { Console.CancelKeyPress -= handler; }
                }
            } catch (Exception e) {
                Console.Error.WriteLine("UGN Marketing could not start: " + e.Message);
                Console.Error.WriteLine("Keep this executable in a short writable folder, such as C:\\UGN or Documents. Existing application data will not be overwritten.");
                if (args.Length == 0 && !Console.IsInputRedirected) {
                    Console.WriteLine("Press Enter to close.");
                    Console.ReadLine();
                }
                return 1;
            }
        }
        static void CheckExisting(string root, string hash) {
            if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0)
                throw new IOException("Refusing to use a redirected application folder.");
            string marker = Path.Combine(root, Marker);
            if (!File.Exists(marker) || File.ReadAllText(marker).Trim() != hash)
                throw new IOException("An existing folder does not match this executable. Move the new EXE into a separate folder; do not delete existing data.");
            foreach (string file in new [] { @"runtime\python.exe", "launch.py", @"web\index.html", "studio.py" }) {
                if (!File.Exists(Path.Combine(root, file)))
                    throw new FileNotFoundException("Extracted application file missing: " + file + ". Copy this EXE to a fresh folder.");
            }
        }
        static void Extract(string root, string expected) {
            Console.WriteLine("First run: verifying and extracting the embedded portable package...");
            // Use a short sibling rather than appending a GUID to the long executable name.
            string stage = Path.Combine(Path.GetDirectoryName(root), ".ugn-stage-" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(stage);
            try {
                using (Stream stream = Assembly.GetManifestResourceStream("UGN.Payload")) {
                    if (stream == null || !stream.CanSeek) throw new InvalidDataException("Embedded application package is missing.");
                    string actual;
                    using (SHA256 sha = SHA256.Create()) actual = BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
                    if (!String.Equals(expected, actual, StringComparison.Ordinal)) throw new InvalidDataException("Embedded application package checksum mismatch.");
                    stream.Position = 0;
                    using (var zip = new ZipArchive(stream, ZipArchiveMode.Read, true)) {
                        if (zip.Entries.Count > 15000) throw new InvalidDataException("Too many package files.");
                        long total = 0;
                        foreach (ZipArchiveEntry entry in zip.Entries) {
                            string name = entry.FullName.Replace('\\', '/');
                            if (!name.StartsWith(Prefix, StringComparison.Ordinal)) throw new InvalidDataException("Unexpected package path.");
                            string rel = name.Substring(Prefix.Length);
                            if (rel.Length == 0) continue;
                            bool directory = rel.EndsWith("/", StringComparison.Ordinal);
                            rel = rel.TrimEnd('/');
                            string[] parts = rel.Split('/');
                            foreach (string part in parts) {
                                if (part.Length == 0 || part == "." || part == ".." || part.EndsWith(".") || part.EndsWith(" ") || part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
                                    throw new InvalidDataException("Invalid package member.");
                            }
                            string dest = Path.GetFullPath(Path.Combine(stage, rel.Replace('/', Path.DirectorySeparatorChar)));
                            if (!dest.StartsWith(Path.GetFullPath(stage) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("Package path escaped the application folder.");
                            total = checked(total + entry.Length);
                            if (total > MaxUnpacked) throw new InvalidDataException("Embedded package exceeds extraction size limit.");
                            if (directory) Directory.CreateDirectory(dest);
                            else {
                                Directory.CreateDirectory(Path.GetDirectoryName(dest));
                                using (Stream src = entry.Open())
                                using (FileStream output = new FileStream(dest, FileMode.CreateNew, FileAccess.Write, FileShare.None)) src.CopyTo(output);
                                if (new FileInfo(dest).Length != entry.Length) throw new InvalidDataException("Incomplete package extraction.");
                            }
                        }
                    }
                }
                File.WriteAllText(Path.Combine(stage, Marker), expected, Encoding.ASCII);
                CheckExisting(stage, expected);
                Directory.Move(stage, root);
                Console.WriteLine("Portable application extracted successfully.");
            } finally {
                if (Directory.Exists(stage)) Directory.Delete(stage, true);
            }
        }
    }
}
