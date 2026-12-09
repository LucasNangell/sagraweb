using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;

namespace SagraLetreiro;

/// <summary>
/// Token por instalação do Letreiro, guardado com DPAPI do usuário do Windows em
/// <c>%APPDATA%\SagraLetreiro\device.token</c>. Outro usuário ou outro computador não
/// consegue usar o arquivo copiado.
/// </summary>
public sealed class DeviceCredentialStore
{
    static readonly byte[] Entropy = Encoding.UTF8.GetBytes("SAGRA-Letreiro-Device-Token/v1");

    public string Path { get; }

    public DeviceCredentialStore(string? path = null)
    {
        Path = path ?? System.IO.Path.Combine(ConfigStore.ConfigDirectory, "device.token");
    }

    public string? Load()
    {
        try
        {
            if (!File.Exists(Path)) return null;
            var plain = Dpapi.Unprotect(File.ReadAllBytes(Path), Entropy);
            var token = Encoding.UTF8.GetString(plain).Trim();
            return token.Length == 0 ? null : token;
        }
        catch
        {
            return null;
        }
    }

    public void Save(string token)
    {
        Directory.CreateDirectory(System.IO.Path.GetDirectoryName(Path)!);
        var tmp = Path + ".tmp";
        File.WriteAllBytes(tmp, Dpapi.Protect(Encoding.UTF8.GetBytes(token), Entropy));
        File.Move(tmp, Path, overwrite: true);
    }

    public void Clear()
    {
        try { if (File.Exists(Path)) File.Delete(Path); }
        catch { /* ignore */ }
    }
}

static class Dpapi
{
    const int CryptProtectUiForbidden = 0x1;

    [StructLayout(LayoutKind.Sequential)]
    struct DataBlob
    {
        public int Size;
        public IntPtr Data;
    }

    [DllImport("crypt32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool CryptProtectData(ref DataBlob dataIn, string? description, ref DataBlob entropy,
        IntPtr reserved, IntPtr prompt, int flags, ref DataBlob dataOut);

    [DllImport("crypt32.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool CryptUnprotectData(ref DataBlob dataIn, IntPtr description, ref DataBlob entropy,
        IntPtr reserved, IntPtr prompt, int flags, ref DataBlob dataOut);

    [DllImport("kernel32.dll")]
    static extern IntPtr LocalFree(IntPtr mem);

    public static byte[] Protect(byte[] data, byte[] entropy) => Run(data, entropy, protect: true);

    public static byte[] Unprotect(byte[] data, byte[] entropy) => Run(data, entropy, protect: false);

    static byte[] Run(byte[] data, byte[] entropy, bool protect)
    {
        if (!OperatingSystem.IsWindows())
            throw new PlatformNotSupportedException("DPAPI exige Windows.");
        var input = Pin(data, out var inHandle);
        var extra = Pin(entropy, out var entropyHandle);
        var output = new DataBlob();
        try
        {
            var ok = protect
                ? CryptProtectData(ref input, "SAGRA Letreiro", ref extra, IntPtr.Zero, IntPtr.Zero, CryptProtectUiForbidden, ref output)
                : CryptUnprotectData(ref input, IntPtr.Zero, ref extra, IntPtr.Zero, IntPtr.Zero, CryptProtectUiForbidden, ref output);
            if (!ok) throw new Win32Exception(Marshal.GetLastWin32Error());
            var result = new byte[output.Size];
            Marshal.Copy(output.Data, result, 0, output.Size);
            return result;
        }
        finally
        {
            inHandle.Free();
            entropyHandle.Free();
            if (output.Data != IntPtr.Zero) LocalFree(output.Data);
        }
    }

    static DataBlob Pin(byte[] bytes, out GCHandle handle)
    {
        handle = GCHandle.Alloc(bytes, GCHandleType.Pinned);
        return new DataBlob { Size = bytes.Length, Data = handle.AddrOfPinnedObject() };
    }
}

public enum DeviceAuthState
{
    /// <summary>Servidor sem suporte a token (API antiga): usar o login legado.</summary>
    Unsupported,
    Pending,
    Approved,
    Failed,
}

/// <summary>
/// Decide como o widget se autentica: token aprovado do dispositivo ou login legado.
/// </summary>
public sealed class DeviceAuthenticator
{
    static readonly TimeSpan StatusInterval = TimeSpan.FromSeconds(60);
    static readonly TimeSpan UnsupportedRetry = TimeSpan.FromMinutes(30);
    static readonly TimeSpan ReRegisterInterval = TimeSpan.FromMinutes(30);
    static readonly TimeSpan FailureRetry = TimeSpan.FromMinutes(5);

    readonly DeviceCredentialStore _store;
    readonly Func<DateTime> _now;
    DateTime _nextCheck = DateTime.MinValue;
    DateTime _nextRegister = DateTime.MinValue;
    DeviceAuthState _last = DeviceAuthState.Unsupported;

    public DeviceAuthenticator(DeviceCredentialStore store, Func<DateTime>? now = null)
    {
        _store = store;
        _now = now ?? (() => DateTime.UtcNow);
    }

    public DeviceAuthState LastState => _last;

    /// <summary>Somente a conta de serviço padrão (sem senha) usa o token do dispositivo.</summary>
    public static bool AppliesTo(AppConfig cfg) =>
        string.Equals((cfg.Ponto ?? "").Trim(), ConfigStore.DefaultPonto, StringComparison.Ordinal)
        && string.IsNullOrEmpty(cfg.Password);

    /// <summary>Força nova consulta na próxima chamada (ex.: token recusado pela API).</summary>
    public void Invalidate() => _nextCheck = DateTime.MinValue;

    public async Task<(DeviceAuthState State, string? Token)> EnsureAsync(
        LetreiroApiClient client, string host, string windowsUser, string version, CancellationToken ct = default)
    {
        var now = _now();
        if (now < _nextCheck)
            return (_last, _last == DeviceAuthState.Approved ? _store.Load() : null);

        var token = _store.Load();
        try
        {
            if (token is null)
            {
                if (now < _nextRegister) return Remember(_last == DeviceAuthState.Approved ? DeviceAuthState.Pending : _last, null, now);
                _nextRegister = now + ReRegisterInterval;
                var registered = await client.RegisterDeviceAsync(host, windowsUser, version, ct).ConfigureAwait(false);
                if (registered is null) return Remember(DeviceAuthState.Unsupported, null, now, UnsupportedRetry);
                token = registered.Value.Token;
                _store.Save(token);
                if (registered.Value.Status == "aprovado") return Remember(DeviceAuthState.Approved, token, now);
                return Remember(DeviceAuthState.Pending, null, now);
            }

            var status = await client.FetchDeviceStatusAsync(token, ct).ConfigureAwait(false);
            switch (status)
            {
                case null:
                    return Remember(DeviceAuthState.Unsupported, null, now, UnsupportedRetry);
                case "aprovado":
                    return Remember(DeviceAuthState.Approved, token, now);
                case "pendente":
                    return Remember(DeviceAuthState.Pending, null, now);
                default:
                    // Revogado ou desconhecido: descarta o token e pede outro (no máximo a cada 30 min).
                    _store.Clear();
                    _nextCheck = DateTime.MinValue;
                    return Remember(DeviceAuthState.Pending, null, now);
            }
        }
        catch (LetreiroApiException)
        {
            // Falha passageira com token já aprovado: continua usando o token (a API recusa se ele não valer).
            if (token is not null && _last == DeviceAuthState.Approved)
                return Remember(DeviceAuthState.Approved, token, now);
            return Remember(DeviceAuthState.Failed, null, now, FailureRetry);
        }
    }

    (DeviceAuthState, string?) Remember(DeviceAuthState state, string? token, DateTime now, TimeSpan? wait = null)
    {
        _last = state;
        _nextCheck = now + (wait ?? StatusInterval);
        return (state, token);
    }
}
