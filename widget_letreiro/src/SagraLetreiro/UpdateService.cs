using System.IO;
using System.Diagnostics;
using System.Reflection;
using System.Windows.Threading;

namespace SagraLetreiro;

/// <summary>
/// Atualização automática pela pasta de distribuição. Cada setup encontrado é copiado para
/// <c>%LOCALAPPDATA%\SagraLetreiro\updates</c>, conferido contra a assinatura
/// (<see cref="UpdateSignature"/>) e só então executado a partir da cópia local.
/// Setups sem assinatura válida são ignorados.
/// </summary>
internal sealed class UpdateService : IDisposable
{
    static readonly TimeSpan PollInterval = TimeSpan.FromMinutes(5);

    readonly DispatcherTimer _timer;
    readonly HashSet<string> _rejected = new(StringComparer.OrdinalIgnoreCase);
    bool _busy;
    bool _updating;

    public bool IsUpdating => _updating;

    public string SourceDirectory { get; set; } = ConfigStore.DefaultUpdateSourceDirectory;
    public string FallbackSourceDirectory { get; set; } = ConfigStore.FallbackUpdateSourceDirectory;

    IEnumerable<string> SourceDirectories => [SourceDirectory, FallbackSourceDirectory];

    static string StagingDirectory => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "SagraLetreiro", "updates");

    public static string CurrentVersion =>
        UpdateFinder.Normalize(Assembly.GetExecutingAssembly().GetName().Version ?? new Version(0, 0, 0, 0))
            .ToString(3);

    public UpdateService()
    {
        _timer = new DispatcherTimer { Interval = PollInterval };
        _timer.Tick += async (_, _) => await CheckAsync(silent: true);
    }

    public Task StartAsync()
    {
        _timer.Start();
        return CheckAsync(silent: true);
    }

    public Task CheckAsync(bool silent = true) => CheckCoreAsync(silent);

    async Task CheckCoreAsync(bool silent)
    {
        if (_busy || _updating) return;
        _busy = true;
        try
        {
            var verified = await Task.Run(FindVerifiedSetup).ConfigureAwait(true);
            if (verified is null)
            {
                if (!silent)
                    AppLog.Info("Nenhuma atualização assinada na pasta compartilhada.");
                return;
            }

            AppLog.Info($"Atualização assinada encontrada: {verified}");
            ConfigStore.Save(App.CurrentConfig);
            if (!Launch(verified))
            {
                if (!silent)
                    AppLog.Warn("Não foi possível iniciar o instalador.");
                return;
            }

            _updating = true;
            System.Windows.Application.Current.Shutdown();
        }
        catch (Exception ex)
        {
            AppLog.Error("Falha ao verificar atualização", ex);
        }
        finally
        {
            _busy = false;
        }
    }

    string? FindVerifiedSetup()
    {
        foreach (var candidate in UpdateFinder.FindNewerSetups(SourceDirectories, CurrentAssemblyVersion()))
        {
            var key = $"{candidate.Path}|{SafeStamp(candidate.Path)}|{SafeStamp(candidate.Path + ".sig")}";
            if (_rejected.Contains(key)) continue;
            var local = UpdateSignature.StageVerified(
                candidate.Path, candidate.VersionText, StagingDirectory, log: AppLog.Warn);
            if (local is not null) return local;
            _rejected.Add(key);
        }
        return null;
    }

    static string SafeStamp(string path)
    {
        try
        {
            var info = new FileInfo(path);
            return $"{info.Length}:{info.LastWriteTimeUtc.Ticks}";
        }
        catch
        {
            return "";
        }
    }

    public string? PeekNewerSetup()
    {
        try
        {
            var first = UpdateFinder.FindNewerSetups(SourceDirectories, CurrentAssemblyVersion(), max: 1);
            return first.Count > 0 ? first[0].Path : null;
        }
        catch (Exception ex)
        {
            AppLog.Error("Falha ao listar instaladores", ex);
            return null;
        }
    }

    static Version CurrentAssemblyVersion() =>
        UpdateFinder.Normalize(Assembly.GetExecutingAssembly().GetName().Version ?? new Version(0, 0, 0, 0));

    static bool Launch(string path)
    {
        try
        {
            var psi = new ProcessStartInfo
            {
                FileName = path,
                UseShellExecute = false,
            };
            psi.ArgumentList.Add("/VERYSILENT");
            psi.ArgumentList.Add("/NORESTART");
            psi.ArgumentList.Add("/SUPPRESSMSGBOXES");
            using var process = Process.Start(psi);
            return process is not null;
        }
        catch (Exception ex)
        {
            AppLog.Error("Falha ao iniciar o instalador", ex);
            return false;
        }
    }

    public void Dispose() => _timer.Stop();
}
