using System;
using System.IO;
using System.Diagnostics;
using System.ServiceProcess;
using System.Threading;

class LabService : ServiceBase {
    readonly string root = AppDomain.CurrentDomain.BaseDirectory;
    readonly string data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "SagraAnaliseWorker");
    readonly ManualResetEvent stop = new ManualResetEvent(false);
    Thread thread;
    Process agent;

    public LabService() { ServiceName = "SagraAnaliseWorker"; }
    static void Main() { Run(new LabService()); }
    protected override void OnStart(string[] args) {
        thread = new Thread(MonitorAgent);
        thread.Start();
    }
    protected override void OnStop() {
        stop.Set();
        thread.Join(15000);
        StopAgent();
    }
    void StopAgent() {
        if (agent == null || agent.HasExited) return;
        using (var kill = Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory,"taskkill.exe"),
            "/T /F /PID " + agent.Id) { UseShellExecute=false, CreateNoWindow=true })) kill.WaitForExit(8000);
        agent.WaitForExit(2000);
    }
    void MonitorAgent() {
        var exe = Path.Combine(data,"AnaliseAgent.exe");
        var old = exe + ".old";
        var healthy = Path.Combine(data,"healthy");
        var check = Path.Combine(data,"check-update");
        var candidate = exe + ".new.exe";
        var trial = DateTime.UtcNow;
        while (!stop.WaitOne(1000)) {
            try {
                if (File.Exists(old)) {
                    if (File.Exists(healthy)) File.Delete(old);
                    else if (DateTime.UtcNow.Subtract(trial).TotalSeconds > 100) {
                        StopAgent();
                        File.Replace(old,exe,exe+".failed");
                    }
                }
                if (agent == null || agent.HasExited) {
                    agent = Process.Start(new ProcessStartInfo(exe) {
                        UseShellExecute=false, CreateNoWindow=true, WorkingDirectory=data });
                    if (stop.WaitOne(4000)) break;
                }
                if (!File.Exists(check) || File.Exists(old)) continue;
                using (var updating = File.Create(check+".busy")) {
                File.Delete(check);
                string shell = Path.Combine(Environment.SystemDirectory,@"WindowsPowerShell\v1.0\powershell.exe");
                using (var updater = Process.Start(new ProcessStartInfo(shell,
                    "-NoProfile -NonInteractive -File \""+Path.Combine(root,"update.ps1")+"\"") {
                    UseShellExecute=false, CreateNoWindow=true, WorkingDirectory=data })) {
                    if (!updater.WaitForExit(120000)) { updater.Kill(); continue; }
                    if (updater.ExitCode != 0 || !File.Exists(candidate)) continue;
                }
                StopAgent();
                File.Delete(healthy);
                File.Replace(candidate,exe,old);
                trial = DateTime.UtcNow;
                }
            } catch (Exception e) {
                EventLog.WriteEntry("SagraAnaliseWorker",e.GetType().Name,EventLogEntryType.Warning);
                stop.WaitOne(5000);
            } finally {
                if (File.Exists(check+".busy")) File.Delete(check+".busy");
            }
        }
    }
}
