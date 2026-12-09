using System.Security.Cryptography;
using System.Text;

namespace SagraLetreiro;

/// <summary>
/// Verificação dos instaladores da atualização automática.
/// O setup só é executado quando <c>&lt;setup&gt;.sig</c> confere com a chave pública abaixo
/// (ver <c>installer\update-signing.ps1</c>). A pasta de distribuição pode aceitar gravação de
/// outros usuários; a assinatura impede que um executável qualquer seja instalado.
/// </summary>
public static class UpdateSignature
{
    /// <summary>BCRYPT_ECCPUBLIC_BLOB (ECDSA P-256) da chave <c>SAGRA-Letreiro-Update-Signing</c>.</summary>
    public const string PublicKeyBlob =
        "RUNTMSAAAADIEznW4xfFedFZjSgfaVQsT70g9GOitj1/176StcJ94IbjIovItUST2/3AEP/xYLSHlWDHLV0xrUf0eovvDWpW";

    public const string SignatureExtension = ".sig";
    public const int MaxSignatureFileBytes = 4096;

    public static string Message(string version, string sha256Hex) =>
        $"SAGRA-Letreiro-Setup|{version}|{sha256Hex.ToLowerInvariant()}";

    public static string Sha256Hex(Stream stream) =>
        Convert.ToHexString(SHA256.HashData(stream)).ToLowerInvariant();

    public static ECDsa ImportPublicBlob(string base64)
    {
        var blob = Convert.FromBase64String(base64);
        // BCRYPT_ECCKEY_BLOB: magic "ECS1" (P-256 pública), cbKey = 32, seguido de X e Y.
        if (blob.Length != 8 + 64 || blob[0] != (byte)'E' || blob[1] != (byte)'C' || blob[2] != (byte)'S'
            || blob[3] != (byte)'1' || BitConverter.ToInt32(blob, 4) != 32)
            throw new CryptographicException("Chave pública de atualização inválida.");
        return ECDsa.Create(new ECParameters
        {
            Curve = ECCurve.NamedCurves.nistP256,
            Q = new ECPoint { X = blob[8..40], Y = blob[40..72] },
        });
    }

    public static bool Verify(string version, string sha256Hex, string signatureBase64, string publicKeyBlob = PublicKeyBlob)
    {
        if (string.IsNullOrWhiteSpace(version) || string.IsNullOrWhiteSpace(sha256Hex)
            || string.IsNullOrWhiteSpace(signatureBase64))
            return false;
        byte[] signature;
        try
        {
            signature = Convert.FromBase64String(signatureBase64.Trim());
        }
        catch (FormatException)
        {
            return false;
        }
        if (signature.Length != 64) return false;
        try
        {
            using var key = ImportPublicBlob(publicKeyBlob);
            var data = Encoding.UTF8.GetBytes(Message(version, sha256Hex));
            return key.VerifyData(data, signature, HashAlgorithmName.SHA256, DSASignatureFormat.IeeeP1363FixedFieldConcatenation);
        }
        catch (CryptographicException)
        {
            return false;
        }
    }

    /// <summary>
    /// Copia o setup e a assinatura para <paramref name="stagingDirectory"/> e confere a cópia local.
    /// Devolve o caminho da cópia verificada (é essa que deve ser executada) ou null.
    /// </summary>
    public static string? StageVerified(string setupPath, string version, string stagingDirectory,
        string publicKeyBlob = PublicKeyBlob, Action<string>? log = null)
    {
        try
        {
            var sigPath = setupPath + SignatureExtension;
            if (!File.Exists(sigPath))
            {
                log?.Invoke($"Atualização ignorada (sem assinatura): {Path.GetFileName(setupPath)}");
                return null;
            }
            var sigInfo = new FileInfo(sigPath);
            if (sigInfo.Length > MaxSignatureFileBytes)
            {
                log?.Invoke($"Atualização ignorada (assinatura inválida): {Path.GetFileName(setupPath)}");
                return null;
            }
            var signature = File.ReadAllText(sigPath, Encoding.UTF8);

            Directory.CreateDirectory(stagingDirectory);
            foreach (var old in Directory.EnumerateFiles(stagingDirectory, "SAGRA-Letreiro-Setup-*.exe"))
            {
                try { File.Delete(old); } catch { /* em uso: fica para a próxima */ }
            }
            var local = Path.Combine(stagingDirectory, Path.GetFileName(setupPath));
            File.Copy(setupPath, local, overwrite: true);

            string hex;
            using (var stream = File.OpenRead(local))
                hex = Sha256Hex(stream);
            if (Verify(version, hex, signature, publicKeyBlob))
                return local;

            log?.Invoke($"Atualização recusada (assinatura não confere): {Path.GetFileName(setupPath)}");
            try { File.Delete(local); } catch { /* ignore */ }
            return null;
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            log?.Invoke($"Atualização indisponível: {ex.Message}");
            return null;
        }
    }
}
