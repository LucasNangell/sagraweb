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
            using (File.Open(Path.Combine(Home,"launcher.lock"),FileMode.OpenOrCreate,FileAccess.ReadWrite,FileShare.None)) {
                if (!install) MonitorAgent();
                else if (!Install()) return 0;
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

    static bool Install() {
        string source = AppDomain.CurrentDomain.BaseDirectory;
        string config = Path.Combine(source,"config.json");
        if (!File.Exists(config)) {
            using (var picker = new OpenFileDialog { Title="Escolha a configuração individual do worker", Filter="Configuração JSON|*.json" }) {
                if (picker.ShowDialog() != DialogResult.OK) return false;
                config = picker.FileName;
            }
        }
        string content = File.ReadAllText(config);
        var s = Json.Deserialize<Settings>(content);
        Uri api;
        if (!Uri.TryCreate(s.api, UriKind.Absolute, out api) || api.Scheme != "https" ||
            !Regex.IsMatch(s.name ?? "", @"^[A-Za-z0-9][A-Za-z0-9_-]{0,62}$") ||
            !Regex.IsMatch(s.key ?? "", @"^[A-Za-z0-9_-]{43}$") ||
            !Path.IsPathRooted(s.incoming ?? "") || !Path.IsPathRooted(s.source ?? "") ||
            !Path.IsPathRooted(s.updateFolder ?? ""))
            throw new InvalidDataException("Confira nome, chave, URL HTTPS e caminhos de rede na configuração.");
        if (MessageBox.Show("Instalar para " + Environment.UserName + " e iniciar ao entrar no Windows?\n\nMáquina: " +
            s.name + "\nAPI: " + s.api + "\nAtualizações: " + s.updateFolder, Product,
            MessageBoxButtons.YesNo,MessageBoxIcon.Question) != DialogResult.Yes) return false;
        var temp = Path.Combine(Home,"install.exe");
        File.Copy(Path.Combine(source,Agent),temp,true);
        var version = Verify(temp,Path.Combine(source,"release.json"));
        if (File.Exists(Exe) && version < new Version(FileVersionInfo.GetVersionInfo(Exe).FileVersion))
            throw new InvalidDataException("Já existe uma versão mais recente neste perfil.");
        File.Copy(Application.ExecutablePath,Supervisor,true);
        File.Copy(temp,Exe,true);
        File.Delete(temp);
        File.WriteAllText(Path.Combine(Home,"config.json"),content);
        File.Delete(Old);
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
