using System;
using System.Diagnostics;
using System.IO;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

class Launcher {
    const string Product = "SagraAnaliseWorker";
    const string Agent = "AnaliseAgent.exe";
    static readonly string Home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Product);
    static readonly string Exe = Path.Combine(Home, Agent);
    static readonly string Supervisor = Path.Combine(Home, "SagraAnalise.exe");
    static readonly string Old = Exe + ".old";
    static readonly string Healthy = Path.Combine(Home, "healthy");
    static readonly string Failed = Path.Combine(Home, "failed.sha256");
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();

    public class Release {
        public string version { get; set; }
        public string sha256 { get; set; }
    }
    public class Settings {
        public string name { get; set; }
        public string api { get; set; }
        public string key { get; set; }
        public string incoming { get; set; }
        public string source { get; set; }
        public string updateFolder { get; set; }
        public bool autoEnroll { get; set; }
        public int mbps { get; set; }
    }

    static void Log(string message) {
        try { File.AppendAllText(Path.Combine(Home,"launcher.log"), DateTime.Now + " " + message + Environment.NewLine); }
        catch (IOException) { }
    }
    static string Hash(string file) {
        using (var input = File.OpenRead(file))
        using (var sha = SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(input)).Replace("-", "").ToLowerInvariant();
    }
    internal static Version Verify(string file, string manifest) {
        var release = Json.Deserialize<Release>(File.ReadAllText(manifest));
        var info = FileVersionInfo.GetVersionInfo(file);
        if (info.ProductName != Product || release.version != info.FileVersion ||
            !String.Equals(Hash(file), release.sha256, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("O pacote não corresponde ao manifesto de atualização.");
        return new Version(release.version);
    }

    [STAThread]
    static int Main() {
        bool install = !String.Equals(Application.ExecutablePath, Supervisor, StringComparison.OrdinalIgnoreCase);
        try {
            Directory.CreateDirectory(Home);
            bool created;
            string account = System.Security.Principal.WindowsIdentity.GetCurrent().User.Value;
            using (var mutex = new Mutex(true, @"Local\SagraAnaliseWorker-" + account, out created)) {
                if (!created) {
                    if (install) MessageBox.Show("O worker já está em execução para este usuário.", Product);
                    return 0;
                }
                try {
                    if (!install) MonitorAgent();
                    else if (!Install()) return 0;
                } finally {
                    mutex.ReleaseMutex();
                }
            }
            if (install) {
                Process.Start(Supervisor);
                MessageBox.Show("Instalação concluída para este usuário. Confira a conexão no painel de análise.",Product);
            }
            return 0;
        } catch (Exception e) {
            if (install) MessageBox.Show(e.Message,Product,MessageBoxButtons.OK,MessageBoxIcon.Error);
            else Log(e.Message);
            return 1;
        }
    }

    static void Extract(string name, string target) {
        using (var input = typeof(Launcher).Assembly.GetManifestResourceStream(name)) {
            if (input == null) throw new InvalidDataException("Recurso ausente: " + name);
            using (var output = new FileStream(target,FileMode.Create,FileAccess.Write,FileShare.None))
                input.CopyTo(output);
        }
    }

    internal static Settings Defaults(string machine) {
        byte[] random = new byte[32];
        using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(random);
        string name = Regex.Replace(machine.ToUpperInvariant(), "[^A-Z0-9_-]", "-");
        if (!Regex.IsMatch(name, "^[A-Z0-9]")) name = "PC-" + name;
        return new Settings {
            name = name,
            key = Convert.ToBase64String(random).TrimEnd('=').Replace('+','-').Replace('/','_'),
            api = "https://cgrafsysvm.redecamara.camara.gov.br/sagra/api",
            source = @"\\redecamara\DfsData\CGraf\Sefoc\Deputados",
            incoming = @"\\cgrafsysvm\s\Archive\AnaliseLab\incoming",
            updateFolder = @"\\cgrafsysvm\s\Archive\AnaliseLab\incoming\_atualizacoes",
            autoEnroll = true, mbps = 20
        };
    }

    internal static void Unpack(string home, string machine) {
        string config = Path.Combine(home,"config.json");
        string current = Path.Combine(home,Agent);
        string temp = Path.Combine(home,"install.exe");
        string manifest = Path.Combine(home,"release.json");
        Extract(Agent,temp);
        Extract("release.json",manifest);
        var version = Verify(temp,manifest);
        if (File.Exists(current) && version < new Version(FileVersionInfo.GetVersionInfo(current).FileVersion))
            throw new InvalidDataException("Já existe uma versão mais recente neste perfil.");
        Extract("SagraAnalise.exe",Path.Combine(home,"SagraAnalise.exe"));
        if (!File.Exists(config)) {
            string content = Json.Serialize(Defaults(machine));
            File.WriteAllText(config+".tmp",content);
            File.Move(config+".tmp",config);
        }
        if (File.Exists(current)) File.Replace(temp,current,null);
        else File.Move(temp,current);
        File.Delete(current+".old");
    }

    static bool Install() {
        if (MessageBox.Show("Instalar o worker de análise para " + Environment.UserName +
            " e iniciar ao entrar no Windows?", Product, MessageBoxButtons.YesNo,
            MessageBoxIcon.Question) != DialogResult.Yes) return false;
        Unpack(Home,Environment.MachineName);
        using (var run = Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run"))
            run.SetValue(Product, "\"" + Supervisor + "\"");
        return true;
    }

    internal static void Apply(string home) {
        string current = Path.Combine(home,Agent);
        string candidate = Path.Combine(home,"candidate.exe");
        var version = Verify(candidate,Path.Combine(home,"candidate.json"));
        if (version <= new Version(FileVersionInfo.GetVersionInfo(current).FileVersion))
            throw new InvalidDataException("A versão deve aumentar.");
        File.Delete(Path.Combine(home,"healthy"));
        File.Replace(candidate,current,current+".old");
    }

    internal static void Restore(string home) {
        string current = Path.Combine(home,Agent);
        File.WriteAllText(Path.Combine(home,"failed.sha256"),Hash(current));
        File.Replace(current+".old",current,null);
    }

    static void MonitorAgent() {
        DateTime trial = DateTime.UtcNow;
        while (true) {
            try {
                if (File.Exists(Old) && DateTime.UtcNow.Subtract(trial).TotalSeconds >= 100) {
                    Restore(Home);
                    Log("Versão anterior restaurada.");
                }
                using (var agent = Process.Start(new ProcessStartInfo(Exe) {
                    UseShellExecute=false, CreateNoWindow=true, WorkingDirectory=Home })) {
                    while (!agent.WaitForExit(1000)) {
                        if (!File.Exists(Old)) continue;
                        if (File.Exists(Healthy)) {
                            File.Delete(Old);
                            File.Delete(Failed);
                            Log("Atualização confirmada.");
                        } else if (DateTime.UtcNow.Subtract(trial).TotalSeconds >= 100) {
                            using (var kill = Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"taskkill.exe"),
                                "/T /F /PID " + agent.Id) { UseShellExecute=false, CreateNoWindow=true }))
                                kill.WaitForExit(10000);
                        }
                    }
                    if (agent.ExitCode == 42 && !File.Exists(Old)) {
                        try { Apply(Home); }
                        catch (InvalidDataException) {
                            File.WriteAllText(Failed, Hash(Path.Combine(Home, "candidate.exe")));
                            throw;
                        }
                        trial = DateTime.UtcNow;
                        Log("Atualização em teste.");
                    } else Thread.Sleep(5000);
                }
            } catch (Exception error) {
                Log(error.Message);
                Thread.Sleep(10000);
            }
        }
    }
}
