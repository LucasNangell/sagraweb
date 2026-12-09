using System.Net;
using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

namespace SagraLetreiro;

public sealed class LetreiroApiException : Exception
{
    public int? StatusCode { get; }
    public LetreiroApiException(string message, int? statusCode = null) : base(message) => StatusCode = statusCode;
}

public sealed class LetreiroApiClient : IDisposable
{
    public const string DeviceTokenHeader = "X-Letreiro-Device-Token";
    public const string DeviceInvalidCode = "letreiro_dispositivo_invalido";
    public const string DevicePendingCode = "letreiro_dispositivo_pendente";

    readonly HttpClient _http;
    readonly CookieContainer _cookies = new();
    string _baseUrl;
    string? _deviceToken;

    public bool LoggedIn { get; private set; }

    /// <summary>Usando o token aprovado do dispositivo (sem sessão por cookie).</summary>
    public bool UsingDeviceToken => _deviceToken is not null;

    public bool Authenticated => LoggedIn || UsingDeviceToken;

    /// <summary>Disparado quando a API recusa o token do dispositivo (pendente/revogado).</summary>
    public event Action? DeviceTokenRejected;

    // O certificado do servidor é sempre validado pela cadeia do Windows (AC da Câmara).
    // Não existe opção para ignorar erros de TLS.
    public LetreiroApiClient(string baseUrl, TimeSpan? timeout = null)
    {
        _baseUrl = ConfigStore.NormalizeApiBaseUrl(baseUrl);
        var handler = new HttpClientHandler
        {
            CookieContainer = _cookies,
            UseCookies = true,
        };
        _http = new HttpClient(handler) { Timeout = timeout ?? TimeSpan.FromSeconds(20) };
        _http.DefaultRequestHeaders.TryAddWithoutValidation("Accept", "application/json");
        _http.DefaultRequestHeaders.TryAddWithoutValidation("User-Agent", "SAGRA-Letreiro/3.0");
    }

    public string BaseUrl => _baseUrl;

    public void Configure(string baseUrl)
    {
        var next = ConfigStore.NormalizeApiBaseUrl(baseUrl);
        if (next != _baseUrl)
        {
            LoggedIn = false;
            _deviceToken = null;
        }
        _baseUrl = next;
    }

    public void UseDeviceToken(string? token)
    {
        _deviceToken = string.IsNullOrWhiteSpace(token) ? null : token.Trim();
    }

    string Url(string path) => _baseUrl + (path.StartsWith('/') ? path : "/" + path);

    void AddAuth(HttpRequestMessage req)
    {
        if (_deviceToken is not null)
            req.Headers.TryAddWithoutValidation(DeviceTokenHeader, _deviceToken);
    }

    void OnUnauthorized(int code, string? text)
    {
        LoggedIn = false;
        if (_deviceToken is null || code != 401) return;
        var apiCode = ExtractCode(text);
        if (apiCode is DeviceInvalidCode or DevicePendingCode)
        {
            _deviceToken = null;
            DeviceTokenRejected?.Invoke();
        }
    }

    async Task<JsonElement> RequestAsync(HttpMethod method, string path, object? body = null, CancellationToken ct = default)
    {
        using var req = new HttpRequestMessage(method, Url(path));
        AddAuth(req);
        if (body is not null) req.Content = JsonContent.Create(body);
        HttpResponseMessage response;
        try
        {
            response = await _http.SendAsync(req, ct).ConfigureAwait(false);
        }
        catch (Exception ex)
        {
            throw new LetreiroApiException($"Falha de rede: {ex.Message}");
        }

        var code = (int)response.StatusCode;
        var text = await response.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
        if (code is 401 or 403)
        {
            OnUnauthorized(code, text);
            throw new LetreiroApiException(ExtractDetail(text) ?? "Sessão ausente ou inválida.", code);
        }
        if (code >= 400)
            throw new LetreiroApiException($"HTTP {code}: {ExtractDetail(text)}", code);
        if (string.IsNullOrWhiteSpace(text)) return default;
        try
        {
            using var doc = JsonDocument.Parse(text);
            return doc.RootElement.Clone();
        }
        catch (JsonException)
        {
            throw new LetreiroApiException("Resposta inválida da API.");
        }
    }

    public readonly record struct ForwardedResponse(int StatusCode, string ContentType, byte[] Body);

    const string LegacyAdminUserHeader = "X-Letreiro-Windows-User";

    /// <summary>Comandos remotos, capturas de tela e ajustes de execução foram removidos do produto.</summary>
    public static bool IsRemovedAdminRoute(string path)
    {
        var p = (path ?? "").Split('?')[0].TrimEnd('/').ToLowerInvariant();
        if (p.StartsWith("/api/", StringComparison.Ordinal)) p = p[4..];
        return p.StartsWith("/letreiro/jobs", StringComparison.Ordinal)
            || p.StartsWith("/letreiro/commands", StringComparison.Ordinal)
            || p.StartsWith("/letreiro/screenshot", StringComparison.Ordinal)
            || p.StartsWith("/letreiro/settings", StringComparison.Ordinal);
    }

    public async Task<ForwardedResponse> ForwardAsync(
        HttpMethod method,
        string pathAndQuery,
        byte[]? body = null,
        string? contentType = null,
        CancellationToken ct = default)
    {
        var path = pathAndQuery ?? "";
        if (path.StartsWith("/api/", StringComparison.OrdinalIgnoreCase))
            path = path[4..];
        if (!path.StartsWith("/letreiro", StringComparison.OrdinalIgnoreCase) || IsRemovedAdminRoute(path))
        {
            return new ForwardedResponse(
                404,
                "application/json; charset=utf-8",
                """{"detail":"not found"}"""u8.ToArray());
        }

        using var req = new HttpRequestMessage(method, Url(path));
        AddAuth(req);
        // Compatibilidade com servidores até 1.166, que também conferiam este cabeçalho nas rotas
        // de administração. O servidor atual ignora o cabeçalho e decide pela sessão do SAGRA.
        if (!UsingDeviceToken)
            req.Headers.TryAddWithoutValidation(LegacyAdminUserHeader, Environment.UserDomainName + "\\" + Environment.UserName);
        if (body is { Length: > 0 })
        {
            req.Content = new ByteArrayContent(body);
            req.Content.Headers.TryAddWithoutValidation(
                "Content-Type",
                string.IsNullOrWhiteSpace(contentType) ? "application/json" : contentType);
        }

        HttpResponseMessage response;
        try
        {
            response = await _http.SendAsync(req, ct).ConfigureAwait(false);
        }
        catch (Exception ex)
        {
            var detail = JsonSerializer.Serialize(new { detail = $"Falha de rede: {ex.Message}" });
            return new ForwardedResponse(502, "application/json; charset=utf-8", Encoding.UTF8.GetBytes(detail));
        }

        using (response)
        {
            var bytes = await response.Content.ReadAsByteArrayAsync(ct).ConfigureAwait(false);
            var type = response.Content.Headers.ContentType?.ToString() ?? "application/json; charset=utf-8";
            var code = (int)response.StatusCode;
            if (code is 401 or 403) OnUnauthorized(code, Encoding.UTF8.GetString(bytes));
            return new ForwardedResponse(code, type, bytes);
        }
    }

    public async Task LoginAsync(string ponto, string nome = "", string password = "", CancellationToken ct = default)
    {
        if (string.IsNullOrWhiteSpace(ponto)) return;
        var body = new Dictionary<string, string?>
        {
            ["ponto"] = ponto,
            ["nome"] = string.IsNullOrWhiteSpace(nome) ? null : nome,
        };
        if (!string.IsNullOrEmpty(password)) body["password"] = password;
        await RequestAsync(HttpMethod.Post, "/auth/session", body, ct).ConfigureAwait(false);
        LoggedIn = true;
    }

    public readonly record struct DeviceRegistration(int Id, string Token, string Status);

    /// <summary>Pede um token para esta instalação. Null quando a API ainda não tem a rota.</summary>
    public async Task<DeviceRegistration?> RegisterDeviceAsync(
        string host, string windowsUser, string version, CancellationToken ct = default)
    {
        using var req = new HttpRequestMessage(HttpMethod.Post, Url("/letreiro/dispositivos/registro"))
        {
            Content = JsonContent.Create(new { hostName = host, windowsUser, version }),
        };
        var (code, text) = await SendRawAsync(req, ct).ConfigureAwait(false);
        // 404/405: API sem a rota. 401/403: API anterior (rota fora da lista pública) ou fora da rede interna.
        if (code is 401 or 403 or 404 or 405) return null;
        if (code >= 400) throw new LetreiroApiException($"Registro do dispositivo: HTTP {code}: {ExtractDetail(text)}", code);
        using var doc = JsonDocument.Parse(string.IsNullOrWhiteSpace(text) ? "{}" : text);
        var token = GetString(doc.RootElement, "token") ?? "";
        if (token.Length < 32) throw new LetreiroApiException("Registro do dispositivo: resposta sem token.");
        return new DeviceRegistration(GetInt(doc.RootElement, "id"), token, GetString(doc.RootElement, "status") ?? "");
    }

    /// <summary>Situação do token (aprovado/pendente/revogado/desconhecido). Null quando a API não tem a rota.</summary>
    public async Task<string?> FetchDeviceStatusAsync(string token, CancellationToken ct = default)
    {
        using var req = new HttpRequestMessage(HttpMethod.Get, Url("/letreiro/dispositivos/status"));
        req.Headers.TryAddWithoutValidation(DeviceTokenHeader, token);
        var (code, text) = await SendRawAsync(req, ct).ConfigureAwait(false);
        if (code is 404 or 405) return null;
        if (code >= 400) throw new LetreiroApiException($"Situação do dispositivo: HTTP {code}: {ExtractDetail(text)}", code);
        using var doc = JsonDocument.Parse(string.IsNullOrWhiteSpace(text) ? "{}" : text);
        return GetString(doc.RootElement, "status") ?? "desconhecido";
    }

    async Task<(int Code, string Text)> SendRawAsync(HttpRequestMessage req, CancellationToken ct)
    {
        HttpResponseMessage response;
        try
        {
            response = await _http.SendAsync(req, ct).ConfigureAwait(false);
        }
        catch (Exception ex)
        {
            throw new LetreiroApiException($"Falha de rede: {ex.Message}");
        }
        using (response)
        {
            var text = await response.Content.ReadAsStringAsync(ct).ConfigureAwait(false);
            // HTML (proxy/SPA) no lugar da API antiga também conta como rota inexistente.
            if (text.TrimStart().StartsWith('<')) return (404, "");
            return ((int)response.StatusCode, text);
        }
    }

    public async Task<List<string>> FetchSetoresAsync(CancellationToken ct = default)
    {
        var rows = await RequestAsync(HttpMethod.Get, "/aux/setores", ct: ct).ConfigureAwait(false);
        var values = new List<string>();
        if (rows.ValueKind == JsonValueKind.Array)
        {
            foreach (var row in rows.EnumerateArray())
            {
                if (row.ValueKind == JsonValueKind.Object &&
                    row.TryGetProperty("Setor", out var setor))
                {
                    var value = setor.GetString()?.Trim();
                    if (!string.IsNullOrEmpty(value)) values.Add(value);
                }
            }
        }
        if (!values.Contains("Gravação")) values.Add("Gravação");
        return values.Distinct(StringComparer.OrdinalIgnoreCase).OrderBy(s => s, StringComparer.CurrentCultureIgnoreCase).ToList();
    }

    public async Task<List<string>> FetchAndamentosAsync(CancellationToken ct = default)
    {
        JsonElement rows;
        try
        {
            rows = await RequestAsync(HttpMethod.Get, "/aux/andamentos", ct: ct).ConfigureAwait(false);
        }
        catch (LetreiroApiException)
        {
            rows = await RequestAsync(HttpMethod.Get, "/aux/situacoes", ct: ct).ConfigureAwait(false);
        }
        var values = new List<string>();
        if (rows.ValueKind != JsonValueKind.Array) return values;
        foreach (var row in rows.EnumerateArray())
        {
            if (row.ValueKind == JsonValueKind.Object && row.TryGetProperty("Situacao", out var sit))
            {
                var value = sit.GetString()?.Trim();
                if (!string.IsNullOrEmpty(value)) values.Add(value);
            }
        }
        return values;
    }

    public async Task<List<InboxRef>> FetchInboxOsAsync(CancellationToken ct = default)
    {
        var rows = await RequestAsync(HttpMethod.Get, "/email/inbox-os", ct: ct).ConfigureAwait(false);
        var list = new List<InboxRef>();
        if (rows.ValueKind != JsonValueKind.Array) return list;
        foreach (var row in rows.EnumerateArray())
        {
            if (row.ValueKind != JsonValueKind.Object) continue;
            list.Add(new InboxRef
            {
                Os = GetInt(row, "os"),
                Ano = GetInt(row, "ano"),
                Date = GetString(row, "date"),
            });
        }
        return list;
    }

    public async Task<List<OsItem>> FetchDashboardAsync(BoardConfig board, CancellationToken ct = default)
    {
        var sectors = Board.CollectDashboardSectors(board);
        if (sectors.Count == 0) return new();
        var lists = new List<List<OsItem>>();
        foreach (var sector in sectors)
        {
            var search = await FetchSearchAsync(sector, ct).ConfigureAwait(false);
            try
            {
                var pcp = await FetchPcpAsync(sector, ct).ConfigureAwait(false);
                lists.Add(Board.MergeDashboardQueueSources(search, pcp));
            }
            catch (LetreiroApiException)
            {
                lists.Add(search);
            }
        }
        return Board.MergeDashboardSectorItemLists(lists);
    }

    public async Task<OsDetails> FetchOsDetailsAsync(int ano, int id, CancellationToken ct = default)
    {
        var row = await RequestAsync(HttpMethod.Get, $"/os/{ano}/{id}/details", ct: ct).ConfigureAwait(false);
        if (row.ValueKind != JsonValueKind.Object)
            throw new LetreiroApiException("Resposta inválida da API.");
        return MapDetails(row);
    }

    public async Task<string> FetchOsPathAsync(int ano, int id, CancellationToken ct = default)
    {
        var row = await RequestAsync(HttpMethod.Get, $"/os/{ano}/{id}/path", ct: ct).ConfigureAwait(false);
        if (row.ValueKind == JsonValueKind.Object)
            return GetString(row, "path") ?? "";
        return row.ValueKind == JsonValueKind.String ? row.GetString() ?? "" : "";
    }

    async Task<List<OsItem>> FetchSearchAsync(string sector, CancellationToken ct)
    {
        var isGravacao = sector == "Gravação";
        var qs = Query(
            ("setor", isGravacao ? "SEFOC" : sector),
            ("include_finished", "false"),
            ("limit", "200"),
            ("painel", "1"));
        var result = await RequestAsync(HttpMethod.Get, "/os/search?" + qs, ct: ct).ConfigureAwait(false);
        var data = result.ValueKind == JsonValueKind.Object && result.TryGetProperty("data", out var d)
            ? d
            : default;
        var list = new List<OsItem>();
        if (data.ValueKind != JsonValueKind.Array) return list;
        foreach (var row in data.EnumerateArray())
        {
            if (row.ValueKind != JsonValueKind.Object) continue;
            var item = MapSearchRow(row);
            if (isGravacao && !BoardConstants.GravacaoSituacoes.Contains(item.Situacao ?? ""))
                continue;
            list.Add(item);
        }
        return list;
    }

    async Task<List<OsItem>> FetchPcpAsync(string sector, CancellationToken ct)
    {
        var qs = Query(("setor", sector), ("painel", "1"));
        var result = await RequestAsync(HttpMethod.Get, "/pcp/queue?" + qs, ct: ct).ConfigureAwait(false);
        var items = result.ValueKind == JsonValueKind.Object && result.TryGetProperty("items", out var i)
            ? i
            : default;
        var list = new List<OsItem>();
        if (items.ValueKind != JsonValueKind.Array) return list;
        foreach (var row in items.EnumerateArray())
        {
            if (row.ValueKind != JsonValueKind.Object) continue;
            list.Add(MapSearchRow(row));
        }
        return list;
    }

    static OsItem MapSearchRow(JsonElement row) => new()
    {
        NrOs = GetObject(row, "nr_os"),
        Ano = GetObject(row, "ano"),
        Titulo = GetString(row, "titulo"),
        Produto = GetString(row, "produto"),
        Solicitante = GetString(row, "solicitante"),
        Situacao = GetString(row, "situacao"),
        Setor = GetString(row, "setor"),
        DataEntrega = GetString(row, "data_entrega"),
        EntregPeriodo = GetString(row, "entreg_periodo"),
        Prioridade = GetString(row, "prioridade"),
        LastUpdate = GetString(row, "last_update"),
        AndamentoUsuario = GetString(row, "andamento_usuario"),
        AndamentoPonto = GetString(row, "andamento_ponto"),
        Observacao = GetString(row, "observacao"),
        PcpOrdem = GetObject(row, "pcp_ordem"),
        PcpUltimaAtualizacao = GetString(row, "pcp_ultima_atualizacao"),
        FornecedorPonto = GetString(row, "fornecedor_ponto"),
        FornecedorNome = GetString(row, "fornecedor_nome"),
        RowKind = GetString(row, "row_kind"),
        SubOsId = GetObject(row, "sub_os_id"),
        ComponenteNome = GetString(row, "componente_nome"),
        ParentNrOs = GetObject(row, "parent_nr_os"),
        ParentAno = GetObject(row, "parent_ano"),
    };

    static OsDetails MapDetails(JsonElement row) => new()
    {
        MaquinaLink = GetString(row, "MaquinaLink") ?? GetString(row, "maquinaLink"),
        Tiragem = GetObject(row, "Tiragem") ?? GetObject(row, "tiragem"),
        Pags = GetObject(row, "Pags") ?? GetObject(row, "pags"),
        ModelosArq = GetObject(row, "ModelosArq") ?? GetObject(row, "modelosArq"),
        FrenteVerso = GetObject(row, "FrenteVerso") ?? GetObject(row, "frenteVerso"),
        FormatoLink = GetString(row, "FormatoLink") ?? GetString(row, "formatoLink"),
        EntregPrazoLink = GetString(row, "EntregPrazoLink") ?? GetString(row, "entregPrazoLink"),
        EntregData = GetString(row, "EntregData") ?? GetString(row, "entregData"),
        EntregPeriodo = GetString(row, "EntregPeriodo") ?? GetString(row, "entregPeriodo"),
        ContatoTrab = GetString(row, "ContatoTrab") ?? GetString(row, "contatoTrab"),
        PapelLink = GetString(row, "PapelLink") ?? GetString(row, "papelLink"),
        PapelDescricao = GetString(row, "PapelDescricao") ?? GetString(row, "papelDescricao"),
        Cores = GetString(row, "Cores") ?? GetString(row, "cores"),
        CoresDescricao = GetString(row, "CoresDescricao") ?? GetString(row, "coresDescricao"),
        DescAcabamento = GetString(row, "DescAcabamento") ?? GetString(row, "descAcabamento"),
        Observ = GetString(row, "Observ") ?? GetString(row, "observ"),
    };

    static string Query(params (string, string)[] pairs) =>
        string.Join("&", pairs.Select(p => $"{Uri.EscapeDataString(p.Item1)}={Uri.EscapeDataString(p.Item2)}"));

    static string? ExtractDetail(string text)
    {
        try
        {
            using var doc = JsonDocument.Parse(text);
            if (doc.RootElement.TryGetProperty("detail", out var detail))
                return detail.ValueKind == JsonValueKind.String ? detail.GetString() : detail.ToString();
        }
        catch (JsonException)
        {
        }
        return text.Length > 300 ? text[..300] : text;
    }

    static string? ExtractCode(string? text)
    {
        if (string.IsNullOrWhiteSpace(text)) return null;
        try
        {
            using var doc = JsonDocument.Parse(text);
            return doc.RootElement.ValueKind == JsonValueKind.Object
                && doc.RootElement.TryGetProperty("code", out var code) && code.ValueKind == JsonValueKind.String
                ? code.GetString()
                : null;
        }
        catch (JsonException)
        {
            return null;
        }
    }

    static string? GetString(JsonElement row, string name) =>
        row.TryGetProperty(name, out var el) && el.ValueKind != JsonValueKind.Null ? el.ToString() : null;

    static int GetInt(JsonElement row, string name) =>
        row.TryGetProperty(name, out var el) && el.TryGetInt32(out var n) ? n : 0;

    static object? GetObject(JsonElement row, string name)
    {
        if (!row.TryGetProperty(name, out var el) || el.ValueKind == JsonValueKind.Null) return null;
        return el.ValueKind switch
        {
            JsonValueKind.Number when el.TryGetInt32(out var n) => n,
            JsonValueKind.Number when el.TryGetInt64(out var l) => l,
            JsonValueKind.String => el.GetString(),
            _ => el.ToString(),
        };
    }

    public async Task HeartbeatAsync(string host, string windowsUser, string version, string ponto, CancellationToken ct = default)
    {
        await RequestAsync(HttpMethod.Post, "/letreiro/heartbeat", new
        {
            hostName = host,
            windowsUser,
            version,
            ponto,
        }, ct).ConfigureAwait(false);
    }

    public async Task<AppConfig?> FetchLetreiroConfigAsync(string host, string windowsUser, CancellationToken ct = default)
    {
        var qs = Query(("host", host), ("user", windowsUser));
        var row = await RequestAsync(HttpMethod.Get, "/letreiro/config?" + qs, ct: ct).ConfigureAwait(false);
        if (row.ValueKind != JsonValueKind.Object) return null;
        if (!row.TryGetProperty("payload", out var payload) || payload.ValueKind is JsonValueKind.Null or JsonValueKind.Undefined)
            return null;
        return ConfigStore.TryParseElement(payload);
    }

    public async Task<NotificationVisual?> FetchPainelPresetVisualAsync(int presetId, CancellationToken ct = default)
    {
        if (presetId <= 0) return null;
        var row = await RequestAsync(HttpMethod.Get, "/letreiro/painel-presets", ct: ct).ConfigureAwait(false);
        if (row.ValueKind != JsonValueKind.Object || !row.TryGetProperty("presets", out var items)
            || items.ValueKind != JsonValueKind.Array)
            return null;
        foreach (var item in items.EnumerateArray())
        {
            if (item.ValueKind != JsonValueKind.Object) continue;
            var id = 0;
            if (item.TryGetProperty("id", out var idEl) && idEl.TryGetInt32(out var parsed))
                id = parsed;
            if (id != presetId) continue;
            var nome = GetString(item, "nome") ?? "";
            if (!item.TryGetProperty("payload", out var payload)) return null;
            return ArrivalNotify.VisualFromPreset(payload, id, nome);
        }
        return null;
    }

    public readonly record struct SoundCatalogItem(string Id, string Name, string OriginalName, long Size);

    public async Task<List<SoundCatalogItem>> ListSoundsAsync(CancellationToken ct = default)
    {
        var row = await RequestAsync(HttpMethod.Get, "/letreiro/sounds", ct: ct).ConfigureAwait(false);
        var list = new List<SoundCatalogItem>();
        if (row.ValueKind != JsonValueKind.Object || !row.TryGetProperty("sounds", out var items)
            || items.ValueKind != JsonValueKind.Array)
            return list;
        foreach (var item in items.EnumerateArray())
        {
            var id = GetString(item, "id") ?? "";
            if (!ArrivalSound.IsPlayableId(id)) continue;
            list.Add(new SoundCatalogItem(
                id,
                GetString(item, "name") ?? id,
                GetString(item, "originalName") ?? "",
                GetLong(item, "size")));
        }
        return list;
    }

    public async Task<byte[]?> DownloadSoundAsync(string soundId, CancellationToken ct = default)
    {
        var id = ArrivalSound.Clamp(soundId);
        if (!ArrivalSound.IsPlayableId(id)) return null;
        using var req = new HttpRequestMessage(HttpMethod.Get, Url($"/letreiro/sounds/{id}"));
        AddAuth(req);
        HttpResponseMessage response;
        try
        {
            response = await _http.SendAsync(req, ct).ConfigureAwait(false);
        }
        catch (Exception ex)
        {
            throw new LetreiroApiException($"Falha de rede ao baixar som: {ex.Message}");
        }
        var code = (int)response.StatusCode;
        if (code >= 400)
            throw new LetreiroApiException($"HTTP {code}: som '{id}' indisponível.", code);
        return await response.Content.ReadAsByteArrayAsync(ct).ConfigureAwait(false);
    }

    static long GetLong(JsonElement row, string name)
    {
        if (!row.TryGetProperty(name, out var el) || el.ValueKind is JsonValueKind.Null or JsonValueKind.Undefined)
            return 0;
        if (el.TryGetInt64(out var n)) return n;
        return long.TryParse(el.ToString(), out var parsed) ? parsed : 0;
    }

    public void Dispose() => _http.Dispose();
}
