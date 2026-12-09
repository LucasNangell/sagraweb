using System.Net;
using System.Security.Cryptography;
using System.Text;

namespace SagraLetreiro.Tests;

public class SecurityTests
{
    static (ECDsa Key, string Blob) NewKey()
    {
        var key = ECDsa.Create(ECCurve.NamedCurves.nistP256);
        var p = key.ExportParameters(false);
        var blob = new byte[72];
        Encoding.ASCII.GetBytes("ECS1").CopyTo(blob, 0);
        BitConverter.GetBytes(32).CopyTo(blob, 4);
        p.Q.X!.CopyTo(blob, 8);
        p.Q.Y!.CopyTo(blob, 40);
        return (key, Convert.ToBase64String(blob));
    }

    static string Sign(ECDsa key, string version, byte[] content)
    {
        var hex = Convert.ToHexString(SHA256.HashData(content)).ToLowerInvariant();
        var sig = key.SignData(Encoding.UTF8.GetBytes(UpdateSignature.Message(version, hex)), HashAlgorithmName.SHA256,
            DSASignatureFormat.IeeeP1363FixedFieldConcatenation);
        return Convert.ToBase64String(sig);
    }

    static string TempDir()
    {
        var dir = Path.Combine(Path.GetTempPath(), "letreiro-sec-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        return dir;
    }

    [Fact]
    public void EmbeddedUpdateKeyIsValidP256()
    {
        using var key = UpdateSignature.ImportPublicBlob(UpdateSignature.PublicKeyBlob);
        Assert.Equal(256, key.KeySize);
    }

    [Fact]
    public void SignatureBindsVersionAndContent()
    {
        var (key, blob) = NewKey();
        using (key)
        {
            var content = Encoding.UTF8.GetBytes("setup-bytes");
            var hex = Convert.ToHexString(SHA256.HashData(content)).ToLowerInvariant();
            var sig = Sign(key, "3.0.0", content);
            Assert.True(UpdateSignature.Verify("3.0.0", hex, sig, blob));
            Assert.False(UpdateSignature.Verify("9.9.9", hex, sig, blob));
            var other = Convert.ToHexString(SHA256.HashData("outro"u8.ToArray())).ToLowerInvariant();
            Assert.False(UpdateSignature.Verify("3.0.0", other, sig, blob));
            Assert.False(UpdateSignature.Verify("3.0.0", hex, "lixo", blob));
            Assert.False(UpdateSignature.Verify("3.0.0", hex, sig));
        }
    }

    [Fact]
    public void StageVerifiedRejectsUnsignedOrTamperedSetup()
    {
        var (key, blob) = NewKey();
        using (key)
        {
            var share = TempDir();
            var staging = TempDir();
            var setup = Path.Combine(share, "SAGRA-Letreiro-Setup-3.0.0.exe");
            var content = Encoding.UTF8.GetBytes("instalador legítimo");
            File.WriteAllBytes(setup, content);

            Assert.Null(UpdateSignature.StageVerified(setup, "3.0.0", staging, blob));

            File.WriteAllText(setup + ".sig", Sign(key, "3.0.0", content));
            var local = UpdateSignature.StageVerified(setup, "3.0.0", staging, blob);
            Assert.NotNull(local);
            Assert.StartsWith(staging, local);
            Assert.Equal(content, File.ReadAllBytes(local!));

            File.WriteAllBytes(setup, Encoding.UTF8.GetBytes("instalador trocado"));
            Assert.Null(UpdateSignature.StageVerified(setup, "3.0.0", staging, blob));
            Assert.False(File.Exists(Path.Combine(staging, "SAGRA-Letreiro-Setup-3.0.0.exe")));
        }
    }

    [Fact]
    public void FindNewerSetupsOrdersNewestFirst()
    {
        var share = TempDir();
        foreach (var v in new[] { "2.41.1", "3.0.0", "3.1.0", "10.0.0" })
            File.WriteAllText(Path.Combine(share, $"SAGRA-Letreiro-Setup-{v}.exe"), v);
        File.WriteAllText(Path.Combine(share, "SAGRA-Letreiro-Setup-x.exe"), "x");
        var found = UpdateFinder.FindNewerSetups([null, share], new Version(2, 41, 1));
        Assert.Equal(["10.0.0", "3.1.0", "3.0.0"], found.Select(c => c.VersionText).ToArray());
    }

    [Fact]
    public void DeviceTokenIsProtectedWithDpapi()
    {
        var path = Path.Combine(TempDir(), "device.token");
        var store = new DeviceCredentialStore(path);
        Assert.Null(store.Load());
        store.Save("token-secreto-do-dispositivo-0123456789abcdef");
        Assert.DoesNotContain("token-secreto", Encoding.UTF8.GetString(File.ReadAllBytes(path)));
        Assert.Equal("token-secreto-do-dispositivo-0123456789abcdef", store.Load());
        store.Clear();
        Assert.Null(store.Load());
    }

    [Fact]
    public void DeviceTokenOnlyForServiceAccount()
    {
        Assert.True(DeviceAuthenticator.AppliesTo(new AppConfig()));
        Assert.False(DeviceAuthenticator.AppliesTo(new AppConfig { Ponto = "918713" }));
        Assert.False(DeviceAuthenticator.AppliesTo(new AppConfig { Password = "x" }));
    }

    [Fact]
    public void OsFolderMustBeExistingAbsoluteFolder()
    {
        Assert.True(OsFolderPath.IsSafeFolder(@"\\servidor\os\2026\123", _ => true));
        Assert.False(OsFolderPath.IsSafeFolder(@"\\servidor\os\2026\123", _ => false));
        Assert.False(OsFolderPath.IsSafeFolder(@"pasta\relativa", _ => true));
        Assert.False(OsFolderPath.IsSafeFolder("C:\\x\" /select,C:\\evil.exe", _ => true));
        Assert.False(OsFolderPath.IsSafeFolder("Erro: pasta não encontrada", _ => true));
    }

    sealed class FakeApi : IDisposable
    {
        readonly HttpListener _listener = new();
        readonly CancellationTokenSource _cts = new();
        public string Status { get; set; } = "pendente";
        public bool HasDeviceRoutes { get; set; } = true;
        public int? ForcedCode { get; set; }
        public int Registrations { get; private set; }
        public string? LastToken { get; private set; }
        public string BaseUrl { get; }

        public FakeApi()
        {
            var port = 18000 + Random.Shared.Next(2000);
            BaseUrl = $"http://127.0.0.1:{port}/api";
            _listener.Prefixes.Add($"http://127.0.0.1:{port}/");
            _listener.Start();
            _ = Task.Run(LoopAsync);
        }

        async Task LoopAsync()
        {
            while (!_cts.IsCancellationRequested)
            {
                HttpListenerContext ctx;
                try { ctx = await _listener.GetContextAsync(); }
                catch { return; }
                var path = ctx.Request.Url!.AbsolutePath;
                LastToken = ctx.Request.Headers[LetreiroApiClient.DeviceTokenHeader];
                string body;
                var code = 200;
                if (path.EndsWith("/dispositivos/registro")) Registrations++;
                if (ForcedCode is int forced)
                {
                    code = forced;
                    body = "{}";
                }
                else if (!HasDeviceRoutes)
                {
                    code = 404;
                    body = """{"detail":"Not Found"}""";
                }
                else if (path.EndsWith("/dispositivos/registro"))
                {
                    body = $$"""{"id":1,"token":"{{new string('t', 64)}}","status":"pendente"}""";
                }
                else if (path.EndsWith("/dispositivos/status"))
                {
                    body = $$"""{"status":"{{Status}}"}""";
                }
                else
                {
                    code = 404;
                    body = "{}";
                }
                var bytes = Encoding.UTF8.GetBytes(body);
                ctx.Response.StatusCode = code;
                ctx.Response.ContentType = "application/json";
                await ctx.Response.OutputStream.WriteAsync(bytes);
                ctx.Response.Close();
            }
        }

        public void Dispose()
        {
            _cts.Cancel();
            _listener.Close();
        }
    }

    [Fact]
    public async Task DeviceAuthenticatorRegistersWaitsApprovalAndRecovers()
    {
        using var api = new FakeApi();
        using var client = new LetreiroApiClient(api.BaseUrl);
        var now = new DateTime(2026, 12, 9, 12, 0, 0, DateTimeKind.Utc);
        var store = new DeviceCredentialStore(Path.Combine(TempDir(), "device.token"));
        var auth = new DeviceAuthenticator(store, () => now);

        var (state, token) = await auth.EnsureAsync(client, "PC1", @"DOM\ana", "3.0.0");
        Assert.Equal(DeviceAuthState.Pending, state);
        Assert.Null(token);
        Assert.Equal(1, api.Registrations);
        Assert.NotNull(store.Load());

        api.Status = "aprovado";
        (state, _) = await auth.EnsureAsync(client, "PC1", @"DOM\ana", "3.0.0");
        Assert.Equal(DeviceAuthState.Pending, state); // ainda dentro do intervalo de consulta

        now = now.AddMinutes(2);
        (state, token) = await auth.EnsureAsync(client, "PC1", @"DOM\ana", "3.0.0");
        Assert.Equal(DeviceAuthState.Approved, state);
        Assert.Equal(new string('t', 64), token);
        Assert.Equal(token, api.LastToken);

        api.Status = "revogado";
        auth.Invalidate();
        (state, token) = await auth.EnsureAsync(client, "PC1", @"DOM\ana", "3.0.0");
        Assert.Equal(DeviceAuthState.Pending, state);
        Assert.Null(token);
        Assert.Null(store.Load());
    }

    [Fact]
    public async Task DeviceAuthenticatorFallsBackOnOldApi()
    {
        using var api = new FakeApi { HasDeviceRoutes = false };
        using var client = new LetreiroApiClient(api.BaseUrl);
        var store = new DeviceCredentialStore(Path.Combine(TempDir(), "device.token"));
        var auth = new DeviceAuthenticator(store);
        var (state, token) = await auth.EnsureAsync(client, "PC1", "ana", "3.0.0");
        Assert.Equal(DeviceAuthState.Unsupported, state);
        Assert.Null(token);
        Assert.Null(store.Load());
    }

    [Fact]
    public async Task CurrentProductionApiForbiddenMeansUnsupportedWithBackoff()
    {
        using var api = new FakeApi { ForcedCode = 403 };
        using var client = new LetreiroApiClient(api.BaseUrl);
        var now = new DateTime(2026, 12, 9, 12, 0, 0, DateTimeKind.Utc);
        var auth = new DeviceAuthenticator(new DeviceCredentialStore(Path.Combine(TempDir(), "device.token")), () => now);

        Assert.Equal(DeviceAuthState.Unsupported, (await auth.EnsureAsync(client, "PC1", "ana", "3.0.0")).State);
        for (var i = 0; i < 20; i++)
        {
            now = now.AddMinutes(1);
            await auth.EnsureAsync(client, "PC1", "ana", "3.0.0");
        }
        Assert.Equal(1, api.Registrations);
        now = now.AddMinutes(15);
        await auth.EnsureAsync(client, "PC1", "ana", "3.0.0");
        Assert.Equal(2, api.Registrations);
    }

    [Fact]
    public async Task ServerErrorsBackOffAndKeepApprovedToken()
    {
        using var api = new FakeApi { Status = "aprovado" };
        using var client = new LetreiroApiClient(api.BaseUrl);
        var now = new DateTime(2026, 12, 9, 12, 0, 0, DateTimeKind.Utc);
        var store = new DeviceCredentialStore(Path.Combine(TempDir(), "device.token"));
        store.Save(new string('t', 64));
        var auth = new DeviceAuthenticator(store, () => now);
        Assert.Equal(DeviceAuthState.Approved, (await auth.EnsureAsync(client, "PC1", "ana", "3.0.0")).State);

        api.ForcedCode = 500;
        now = now.AddMinutes(2);
        var (state, token) = await auth.EnsureAsync(client, "PC1", "ana", "3.0.0");
        Assert.Equal(DeviceAuthState.Approved, state);
        Assert.NotNull(token);
        Assert.NotNull(store.Load());

        store.Clear();
        auth.Invalidate();
        var registrations = api.Registrations;
        (state, _) = await auth.EnsureAsync(client, "PC1", "ana", "3.0.0");
        Assert.Equal(DeviceAuthState.Failed, state);
        now = now.AddMinutes(1);
        await auth.EnsureAsync(client, "PC1", "ana", "3.0.0");
        Assert.Equal(registrations + 1, api.Registrations);
    }
}
