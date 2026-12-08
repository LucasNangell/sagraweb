"""Vínculo entre a prova aprovada no portal e a entrada da imposição."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator

from config_manager import PROJECT_ROOT
from database import db

logger = logging.getLogger(__name__)
_SCHEMA = 1
_SHA256 = re.compile(r"[0-9a-f]{64}")
_MAX_PDF_BYTES = 64 * 1024 * 1024
_MAX_PAGES = 64
_MAX_OBJECTS = 50_000
_SELECT_REVISION = """
    SELECT ID, Versao, Aprovado, IntegridadePapelaria
    FROM tabProofTokens
    WHERE AnoProtocolo = %s AND NroProtocolo = %s
    ORDER BY ID DESC LIMIT 1
"""
_SELECT_ENROLLED = """
    SELECT ID FROM tabProofTokens WHERE AnoProtocolo = %s AND NroProtocolo = %s
      AND IntegridadePapelaria IS NOT NULL LIMIT 1
"""


class IntegrityError(ValueError):
    """A arte não pôde ser vinculada à aprovação vigente."""


def enabled() -> bool:
    return bool(os.getenv("SAGRA_PAPELARIA_PROOF_KEYS") or os.getenv("SAGRA_PAPELARIA_PROOF_ENFORCE"))


def _scopes() -> set[str]:
    return set(os.getenv("SAGRA_PAPELARIA_PROOF_ENFORCE", "").replace(" ", "").split(",")) - {""}


def _enforce(kind: str, pipeline: str) -> bool:
    scopes = _scopes()
    if kind in ("a4", "produto"):
        return f"{kind}:{pipeline}" in scopes
    return any(scope.endswith(f":{pipeline}") for scope in scopes)


def enforcing_pipeline(pipeline: str) -> bool:
    return _enforce("", pipeline)


def is_papelaria(ano: int, nro: int) -> bool:
    if nro >= 5000:
        return True
    from services.papelaria_models_service import is_papelaria_os_by_product

    return is_papelaria_os_by_product(ano, nro)


def lock_order(cursor: Any, ano: int, nro: int) -> None:
    cursor.execute(
        "SELECT NroProtocolo FROM tabProtocolos WHERE AnoProtocolo = %s AND NroProtocolo = %s FOR UPDATE",
        (ano, nro),
    )
    if not cursor.fetchone():
        raise IntegrityError("OS indisponível para conferir a aprovação.")


def manifest(raw: Any) -> dict[str, Any]:
    if isinstance(raw, (str, bytes)):
        raw = json.loads(raw)
    if not isinstance(raw, dict):
        raise IntegrityError("Registro de integridade inválido.")
    return dict(raw)


def issue_token(ano: int, nro: int, version: str, filename: str, token: str, ponto: str | None) -> str:
    try:
        captured = capture(ano, nro, filename)
    except Exception as exc:
        if _scopes():
            raise IntegrityError("Não foi possível fixar o arquivo da prova para aprovação.") from exc
        logger.warning("Prova %s/%s sem captura de integridade (%s).", ano, nro, type(exc).__name__)
        captured = {"schema": _SCHEMA, "erro_captura": True}

    def transaction(cursor: Any) -> str:
        lock_order(cursor, ano, nro)
        cursor.execute(
            """
            SELECT ID, Token, Versao, ArquivoProva, IntegridadePapelaria
            FROM tabProofTokens
            WHERE NroProtocolo = %s AND AnoProtocolo = %s AND Aprovado IS NULL
              AND (DataExpiracao IS NULL OR DataExpiracao > NOW())
            ORDER BY ID DESC LIMIT 1 FOR UPDATE
            """,
            (nro, ano),
        )
        row = cursor.fetchone()
        if (
            row and row["Versao"] == version and row["ArquivoProva"] == filename
            and row["IntegridadePapelaria"] is not None
            and manifest(row["IntegridadePapelaria"]) == captured
        ):
            cursor.execute(
                "UPDATE tabProofTokens SET PontoEnvio = %s, DataEnvio = NOW() WHERE ID = %s",
                (ponto, row["ID"]),
            )
            return str(row["Token"])
        cursor.execute(
            """
            UPDATE tabProofTokens SET DataExpiracao = NOW()
            WHERE NroProtocolo = %s AND AnoProtocolo = %s AND Aprovado IS NULL
              AND (DataExpiracao IS NULL OR DataExpiracao > NOW())
            """,
            (nro, ano),
        )
        cursor.execute(
            """
            INSERT INTO tabProofTokens
                (NroProtocolo, AnoProtocolo, Versao, ArquivoProva, Token, PontoEnvio, DataEnvio, IntegridadePapelaria)
            VALUES (%s, %s, %s, %s, %s, %s, NOW(), %s)
            """,
            (nro, ano, version, filename, token, ponto, _json(captured).decode("ascii")),
        )
        return token

    return db.execute_transaction([transaction])[0]


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode("ascii")


def _key(key_id: str) -> bytes:
    try:
        keys = json.loads(os.getenv("SAGRA_PAPELARIA_PROOF_KEYS", "{}"))
        key = bytes.fromhex(keys[key_id])
        if len(key) >= 32:
            return key
    except (KeyError, TypeError, ValueError):
        pass
    raise IntegrityError("Chave do selo da prova indisponível.")


def _sign(payload: dict[str, Any]) -> str:
    return hmac.new(_key(payload["chave"]), _json(payload), hashlib.sha256).hexdigest()


def _archive_root() -> Path:
    return Path(PROJECT_ROOT) / "storage" / "papelaria_provas_aprovadas"


def _archive_path(ano: int, nro: int, digest: str) -> Path:
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise IntegrityError("Hash da prova inválido.")
    return _archive_root() / str(int(ano)) / str(int(nro)) / f"{digest}.pdf"


def is_archive_path(path: str, ano: int, nro: int) -> bool:
    candidate = Path(path)
    if candidate.suffix != ".pdf" or not _SHA256.fullmatch(candidate.stem):
        return False
    return candidate.resolve().parent == (_archive_root() / str(ano) / str(nro)).resolve()


def _copy_and_hash(source: str | Path, output: Any = None) -> str:
    digest = hashlib.sha256()
    size = 0
    with open(source, "rb") as pdf:
        for chunk in iter(lambda: pdf.read(1024 * 1024), b""):
            size += len(chunk)
            if size > _MAX_PDF_BYTES:
                raise IntegrityError("PDF acima do limite da conferência de integridade.")
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
    if not size:
        raise IntegrityError("PDF vazio na conferência de integridade.")
    return digest.hexdigest()


def capture(ano: int, nro: int, filename: str) -> dict[str, Any]:
    from services.proof_files_service import resolve_proof_pdf_path

    source = resolve_proof_pdf_path(ano, nro, filename)
    directory = _archive_root() / str(ano) / str(nro)
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        pending = Path(tmp) / "prova.pdf"
        with pending.open("wb") as output:
            digest = _copy_and_hash(source, output)
        target = _archive_path(ano, nro, digest)
        if not target.exists():
            os.replace(pending, target)
        elif _copy_and_hash(target) != digest:
            raise IntegrityError("Cópia arquivada da prova divergente.")
    return {"schema": _SCHEMA, "sha256": digest}


def archived_proof(row: dict[str, Any], ano: int, nro: int) -> str | None:
    raw = row.get("IntegridadePapelaria")
    if raw is None:
        return None
    item = manifest(raw)
    if item.get("erro_captura") and not item.get("sha256"):
        return None
    path = _archive_path(ano, nro, item.get("sha256"))
    if _copy_and_hash(path) != item["sha256"]:
        raise IntegrityError("Cópia arquivada da prova divergente.")
    return str(path)


def _page_hashes(path: str | Path, *, allow_blank_after: int | None = None) -> list[str]:
    """Compara estruturas de impressão; preserva objetos, cores e ordem das faces."""
    import pikepdf

    if os.path.getsize(path) > _MAX_PDF_BYTES:
        raise IntegrityError("PDF acima do limite da conferência de integridade.")
    with pikepdf.Pdf.open(path, attempt_recovery=False, inherit_page_attributes=True) as pdf:
        if not 0 < len(pdf.pages) <= _MAX_PAGES or any(
            key in pdf.Root for key in ("/OCProperties", "/AcroForm", "/AA", "/OpenAction")
        ):
            raise IntegrityError("Estrutura do PDF fora da cobertura da conferência.")
        memo: dict[tuple[int, int], str] = {}
        active: set[tuple[int, int]] = set()

        def fingerprint(obj: Any, depth: int = 0) -> str:
            if depth > 100 or len(memo) + len(active) >= _MAX_OBJECTS:
                raise IntegrityError("PDF complexo demais para a conferência.")
            indirect = isinstance(obj, pikepdf.Object) and obj.is_indirect
            if indirect:
                key = obj.objgen
                if key in memo:
                    return memo[key]
                if key in active:
                    raise IntegrityError("Referência circular na arte do PDF.")
                active.add(key)

            if isinstance(obj, pikepdf.Stream):
                value = ["stream", hashlib.sha256(obj.read_raw_bytes()).hexdigest(), [
                    (name, fingerprint(obj[name], depth + 1))
                    for name in sorted(obj.keys()) if name != "/Length"
                ]]
            elif isinstance(obj, (pikepdf.Dictionary, dict)):
                value = ["dictionary", [
                    (name, fingerprint(obj[name], depth + 1)) for name in sorted(obj.keys())
                ]]
            elif isinstance(obj, pikepdf.Array):
                value = ["array", [fingerprint(item, depth + 1) for item in obj]]
            elif isinstance(obj, pikepdf.Object):
                value = ["object", obj.unparse(resolved=True).hex()]
            else:
                value = [type(obj).__name__, str(obj)]
            result = hashlib.sha256(_json(value)).hexdigest()
            if indirect:
                active.remove(key)
                memo[key] = result
            return result

        intents = fingerprint(pdf.Root.get("/OutputIntents"))
        result = []
        for index, page in enumerate(pdf.pages):
            if "/Annots" in page.obj or "/AA" in page.obj:
                raise IntegrityError("Página com anotações ou ações fora da cobertura.")
            contents = page.obj.get("/Contents")
            streams = list(contents) if isinstance(contents, pikepdf.Array) else [contents]
            if allow_blank_after is not None and index >= allow_blank_after and all(
                stream is None or (isinstance(stream, pikepdf.Stream) and not stream.read_raw_bytes())
                for stream in streams
            ):
                continue
            result.append(fingerprint({
                **{k: page.obj[k] for k in page.obj.keys() if k != "/Parent"},
                "/OutputIntents": intents,
            }))
        return result


def _reference(ano: int, nro: int, archive: str) -> tuple[str, dict[str, Any]]:
    import fitz
    import pikepdf

    from services import papelaria_imposicao_arte_pdf as preimpresso
    from services import papelaria_models_service as models
    from services import papelaria_relevo_pdf_service as relevo
    from services import papelaria_repeticao_service as repeticao
    from services.proof_papelaria_service import _os_produto_e_cores

    # Examina a prova original antes que um derivado possa descartar recursos.
    proof_pages = _page_hashes(archive)
    dimensions, faces, _ = repeticao.formato_do_produto(ano, nro)
    with fitz.open(archive) as proof:
        same_size = all(
            abs(page.rect.width / repeticao.MM - dimensions[0]) <= repeticao.TOLERANCIA_MM
            and abs(page.rect.height / repeticao.MM - dimensions[1]) <= repeticao.TOLERANCIA_MM
            for page in proof
        )
        carimbo = any(repeticao.areas_do_carimbo(page)[0] for page in proof)
    kind = "produto" if same_size and not carimbo else "a4"
    with tempfile.TemporaryDirectory(prefix=".referencia-", dir=Path(archive).parent) as tmp:
        base = Path(tmp) / "arte.pdf"
        if kind == "a4":
            with pikepdf.Pdf.open(archive) as pdf:
                if "/OutputIntents" in pdf.Root:
                    raise IntegrityError("A extração do A4 pode alterar a intenção de saída.")
            content, _ = repeticao.montar_base(Path(archive).read_bytes(), dimensions, faces)
            base.write_bytes(content)
        else:
            shutil.copyfile(archive, base)
        _, cores = _os_produto_e_cores(ano, nro)
        uses_relevo = models.is_relevo_seco_cores(cores)
        direct = relevo.arte_sem_guias(str(base)) if uses_relevo else base
        direct_pages = proof_pages if kind == "produto" and Path(direct) == base else _page_hashes(direct)
        reference = {"direta": direct_pages, "relevo": uses_relevo}
        # O pré-impresso tira o brasão e usa a primeira face, como o motor atual.
        # Uma prova de múltiplas faces fica fora do bloqueio desse fluxo.
        if len(reference["direta"]) == 1:
            pre = Path(tmp) / "pre.pdf"
            try:
                preimpresso.gerar_pre_impresso_de_pdf(str(base), str(pre))
                reference["pre_impresso"] = _page_hashes(pre)
            except (ValueError, OSError, pikepdf.PdfError) as exc:
                logger.info("Prova %s/%s sem referência pré-impressa (%s).", ano, nro, type(exc).__name__)
        return kind, reference


def approve(row: dict[str, Any], ano: int, nro: int) -> dict[str, Any]:
    payload = manifest(row["IntegridadePapelaria"])
    archive = archived_proof(row, ano, nro)
    if not archive:
        return payload
    try:
        payload["formato"], payload["arte"] = _reference(ano, nro, archive)
    except Exception as exc:
        logger.warning("Prova %s/%s sem referência imprimível (%s).", ano, nro, type(exc).__name__)
    payload.update({
        "ano": ano,
        "os": nro,
        "prova_id": int(row["ID"]),
        "versao": str(row.get("Versao") or "1"),
        "aprovado_em": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
        "chave": os.getenv("SAGRA_PAPELARIA_PROOF_ACTIVE_KEY", "v1"),
    })
    try:
        payload["selo"] = _sign(payload)
    except IntegrityError:
        logger.warning("Prova %s/%s sem selo: chave indisponível.", ano, nro)
    return payload


def update_response(
    cursor: Any, *, ano: int, nro: int, proof_id: int, token: str, aprovado: bool,
    observacao: str | None, nome: str, alteracoes: str | None, job_id: int | None,
    integrity: dict[str, Any],
) -> None:
    lock_order(cursor, ano, nro)
    cursor.execute(_SELECT_REVISION + " FOR UPDATE", (ano, nro))
    latest = cursor.fetchone()
    if not latest or latest["ID"] != proof_id:
        raise IntegrityError("Esta revisão da prova foi substituída.")
    cursor.execute(
        """
        UPDATE tabProofTokens SET Aprovado = %s, Observacao = %s, DataResposta = NOW(),
            ClienteNome = %s, DataExpiracao = NOW(), AlteracoesJson = %s, JobIdPapelaria = %s,
            IntegridadePapelaria = %s
        WHERE ID = %s AND Token = %s AND Aprovado IS NULL
          AND (DataExpiracao IS NULL OR DataExpiracao > NOW())
        """,
        (int(aprovado), observacao, nome, alteracoes, job_id,
         _json(integrity).decode("ascii"), proof_id, token),
    )
    if cursor.rowcount != 1:
        raise IntegrityError("Esta prova já foi respondida ou o link expirou.")


def _verified_payload(row: dict[str, Any], ano: int, nro: int) -> dict[str, Any]:
    if row.get("Aprovado") != 1:
        raise IntegrityError("aguardando aprovação válida no portal")
    payload = manifest(row.get("IntegridadePapelaria"))
    seal = payload.pop("selo", None)
    if (
        not isinstance(seal, str)
        or payload.get("schema") != _SCHEMA
        or (payload.get("ano"), payload.get("os"), payload.get("prova_id"), payload.get("versao"))
        != (ano, nro, int(row["ID"]), str(row.get("Versao") or "1"))
        or not hmac.compare_digest(seal, _sign(payload))
    ):
        raise IntegrityError("selo da aprovação inválido ou ausente")
    return payload


def _check(ano: int, nro: int, pipeline: str, verify: Callable[[dict[str, Any]], None]) -> int | None:
    label = f"OS {nro:05d}/{ano}"
    try:
        rows = db.execute_query(_SELECT_REVISION, (ano, nro))
        enrolled = rows and rows[0].get("IntegridadePapelaria") is None and db.execute_query(
            _SELECT_ENROLLED, (ano, nro),
        )
    except Exception as exc:
        if _enforce("", pipeline):
            raise IntegrityError(f"{label}: aprovação indisponível para conferência.") from exc
        logger.warning("%s: conferência da aprovação indisponível (%s).", label, type(exc).__name__)
        return None
    if not rows or (rows[0].get("IntegridadePapelaria") is None and not enrolled):
        # Fila anterior à implantação e OSs fora do portal.
        logger.info("%s: imposição anterior ao selo ou fora do portal (%s).", label, pipeline)
        return None
    row = rows[0]
    kind = ""
    try:
        payload = _verified_payload(row, ano, nro)
        kind = payload.get("formato", "")
        reference = payload.get("arte") or {}
        if not reference.get(pipeline):
            raise IntegrityError("prova sem referência imprimível para este fluxo")
        verify(reference)
    except (IntegrityError, OSError, ValueError) as exc:
        detail = str(exc) if isinstance(exc, IntegrityError) else "PDF indisponível para conferência"
        if _enforce(kind, pipeline):
            raise IntegrityError(f"{label}: {detail}.") from exc
        logger.warning("%s: a conferência bloquearia a imposição (%s): %s.", label, pipeline, detail)
        return None
    except Exception as exc:
        if _enforce(kind, pipeline):
            raise IntegrityError(f"{label}: arte fora da cobertura da conferência.") from exc
        logger.warning("%s: conferência inconclusiva (%s): %s.", label, pipeline, type(exc).__name__)
        return None
    logger.info("%s: arte compatível com a prova aprovada (%s, prova %s).", label, pipeline, row["ID"])
    return int(row["ID"]) if _enforce(kind, pipeline) else None


def _compare(expected: list[str], actual: list[str]) -> None:
    for i, (left, right) in enumerate(zip(expected, actual), 1):
        if left != right:
            raise IntegrityError(f"a face {i} diverge da prova aprovada")
    if len(expected) != len(actual):
        raise IntegrityError("a quantidade de faces difere da prova aprovada")


def check_direct(ano: int, nro: int, path: str, *, relevo: bool) -> list[tuple[int, int, int]]:
    if not enabled():
        return []

    def verify(reference: dict[str, Any]) -> None:
        if reference["relevo"] != relevo:
            raise IntegrityError("a condição de relevo difere da prova aprovada")
        expected = reference["direta"]
        _compare(expected, _page_hashes(path, allow_blank_after=len(expected)))

    revision = _check(ano, nro, "direta", verify)
    return [(ano, nro, revision)] if revision is not None else []


def check_gang(dados: dict[str, Any], path: str) -> list[tuple[int, int, int]]:
    if not enabled():
        return []
    from services.papelaria_imposicao_arte_pdf import _arte_por_slot

    checks = []
    hashes: list[str] | None = None
    try:
        slots = _arte_por_slot(dados)
    except (KeyError, TypeError, ValueError):
        if _enforce("", "pre_impresso"):
            raise IntegrityError("Mapa da juntada indisponível para conferir a prova.") from None
        logger.warning("Conferência da prova indisponível: mapa da juntada inválido.")
        return []
    for item in dados.get("juntada_lote", []):
        ano, nro = int(item["ano"]), int(item["nro"])

        def verify(reference: dict[str, Any]) -> None:
            nonlocal hashes
            if hashes is None:
                hashes = _page_hashes(path)
            if len(slots) != len(hashes):
                raise IntegrityError("o PDF combinado tem páginas fora do mapa da juntada")
            indices = [i for i, slot in enumerate(slots) if slot == item["pre_pdf_path"]]
            if not indices:
                raise IntegrityError("OS sem slot no PDF combinado")
            for i in indices:
                if hashes[i] != reference["pre_impresso"][0]:
                    raise IntegrityError(f"a arte do slot {i + 1} diverge da prova aprovada")

        revision = _check(ano, nro, "pre_impresso", verify)
        if revision is not None:
            checks.append((ano, nro, revision))
    if checks and len(checks) != len(dados["juntada_lote"]):
        raise IntegrityError("O lote protegido exige aprovação conferida para todas as OSs.")
    return checks


def snapshot(source: str, directory: str) -> tuple[str, str]:
    path = os.path.join(directory, os.path.basename(source))
    with open(path, "xb") as output:
        digest = _copy_and_hash(source, output)
    return path, digest


@contextmanager
def checked_input(
    source: str, pipeline: str, verify: Callable[[str], list[tuple[int, int, int]]]
) -> Iterator[tuple[str, list[tuple[int, int, int]], str | None]]:
    expected_checks = verify(source)
    if not expected_checks:
        yield source, [], None
        return
    root = _archive_root()
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".arte-", dir=root) as directory:
        try:
            path, digest = snapshot(source, directory)
        except OSError as exc:
            raise IntegrityError("A arte de produção está indisponível para conferência.") from exc
        checks = verify(path)
        if checks != expected_checks:
            raise IntegrityError("A revisão mudou durante a conferência da arte.")
        yield path, checks, digest


def apogee_input(source: str, digest: str | None) -> str:
    """Materializa a entrada sob um nome que o Apogee possa ler após a publicação."""
    root = os.getenv("SAGRA_PAPELARIA_PROOF_APOGEE_DIR")
    if not root or not os.path.isdir(root):
        raise IntegrityError("Pasta protegida de entrada do Apogee indisponível.")
    try:
        if digest is None:
            digest = _copy_and_hash(source)
        directory = tempfile.mkdtemp(prefix="job-", dir=root)
        path, copied_digest = snapshot(source, directory)
    except OSError as exc:
        raise IntegrityError("Não foi possível copiar a arte conferida para o Apogee.") from exc
    if copied_digest != digest:
        raise IntegrityError("A arte de entrada mudou após a conferência.")
    return path


def publish(
    checks: list[tuple[int, int, int]], action: Callable[[], Any], *,
    pipeline: str = "", orders: tuple[tuple[int, int], ...] = (),
) -> Any:
    targets = [(ano, nro, proof_id) for ano, nro, proof_id in checks]
    if not targets and enforcing_pipeline(pipeline):
        targets = [(ano, nro, None) for ano, nro in orders]
    if not targets:
        return action()

    def transaction(cursor: Any) -> Any:
        for ano, nro, proof_id in sorted(targets):
            lock_order(cursor, ano, nro)
            cursor.execute(_SELECT_REVISION + " FOR UPDATE", (ano, nro))
            row = cursor.fetchone()
            if proof_id is not None:
                if row and row["ID"] == proof_id and row["Aprovado"] == 1:
                    _verified_payload(row, ano, nro)
                    continue
            elif not row:
                continue
            elif row.get("IntegridadePapelaria") is None:
                cursor.execute(_SELECT_ENROLLED + " FOR UPDATE", (ano, nro))
                if not cursor.fetchone():
                    continue
            else:
                try:
                    current = _verified_payload(row, ano, nro)
                    if not _enforce(current.get("formato", ""), pipeline):
                        continue
                except IntegrityError:
                    pass
            raise IntegrityError(f"OS {nro:05d}/{ano}: a revisão mudou durante a imposição.")
        return action()

    return db.execute_transaction([transaction])[0]
