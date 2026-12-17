"""
Logos de partidos políticos na Prova PDF.

* **Catálogo** (universal): partidos com sigla, nome, siglas alternativas
  (aliases) e várias logos (modelos) — uma delas é a padrão. Tabelas
  ``tabPapelariaPartidos`` e ``tabPapelariaPartidosLogos``; arquivos em
  ``Modelos/papelaria/partidos/<CHAVE>/``.
* **Na prova**: o operador acrescenta pela prévia um campo extra ``partido``
  (no máximo um). O partido vem do campo ``partido`` do solicitante; o
  operador escolhe entre as logos daquele partido e ajusta o tamanho.
* **Carga inicial**: ``assets/papelaria_partidos/NN_SIGLA/*.png`` é importado
  uma única vez (partido excluído não volta; logo enviada não é sobrescrita).
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from typing import Any, Optional

from config_manager import PROJECT_ROOT
from database import db
from services.papelaria_pdf_preto_k import normalizar_preto_k

logger = logging.getLogger(__name__)

PASTA_LOGOS = PROJECT_ROOT / "Modelos" / "papelaria" / "partidos"
ASSETS_LOGOS = Path(__file__).resolve().parents[1] / "assets" / "papelaria_partidos"
MAX_LOGO_BYTES = 5 * 1024 * 1024
CHAVE_RE = re.compile(r"^[A-Z0-9]{1,20}$")
LOGO_ID_RE = re.compile(r"^[a-f0-9]{6,32}$")
ALIASES_MAX = 12
_MARCA_IMPORTADOS = ".assets_importados.json"
_PASTA_ASSET_RE = re.compile(r"^(\d+)_([A-Za-z0-9]+)$")

# Sigla de exibição, nome e siglas alternativas dos partidos da carga inicial.
_PADRAO: dict[str, dict[str, Any]] = {
    "MDB": {"sigla": "MDB", "nome": "Movimento Democrático Brasileiro", "aliases": ["PMDB"]},
    "PDT": {"sigla": "PDT", "nome": "Partido Democrático Trabalhista"},
    "PT": {"sigla": "PT", "nome": "Partido dos Trabalhadores"},
    "PCDOB": {"sigla": "PCdoB", "nome": "Partido Comunista do Brasil"},
    "PSB": {"sigla": "PSB", "nome": "Partido Socialista Brasileiro"},
    "PSDB": {"sigla": "PSDB", "nome": "Partido da Social Democracia Brasileira"},
    "AGIR": {"sigla": "AGIR", "nome": "Agir", "aliases": ["PTC"]},
    "MOBILIZA": {"sigla": "MOBILIZA", "nome": "Mobiliza", "aliases": ["PMN"]},
    "CIDADANIA": {"sigla": "CIDADANIA", "nome": "Cidadania", "aliases": ["PPS"]},
    "PV": {"sigla": "PV", "nome": "Partido Verde"},
    "AVANTE": {"sigla": "AVANTE", "nome": "Avante", "aliases": ["PTdoB"]},
    "PP": {"sigla": "PP", "nome": "Progressistas", "aliases": ["PROGRESSISTAS"]},
    "PSTU": {"sigla": "PSTU", "nome": "Partido Socialista dos Trabalhadores Unificado"},
    "PCB": {"sigla": "PCB", "nome": "Partido Comunista Brasileiro"},
    "PRTB": {"sigla": "PRTB", "nome": "Partido Renovador Trabalhista Brasileiro"},
    "DC": {"sigla": "DC", "nome": "Democracia Cristã"},
    "PCO": {"sigla": "PCO", "nome": "Partido da Causa Operária"},
    "PODE": {"sigla": "PODE", "nome": "Podemos", "aliases": ["PODEMOS", "PTN"]},
    "REPUBLICANOS": {"sigla": "REPUBLICANOS", "nome": "Republicanos", "aliases": ["PRB"]},
    "PSOL": {"sigla": "PSOL", "nome": "Partido Socialismo e Liberdade"},
    "PL": {"sigla": "PL", "nome": "Partido Liberal"},
    "PSD": {"sigla": "PSD", "nome": "Partido Social Democrático"},
    "SOLIDARIEDADE": {"sigla": "SOLIDARIEDADE", "nome": "Solidariedade", "aliases": ["SD"]},
    "NOVO": {"sigla": "NOVO", "nome": "Partido Novo"},
    "REDE": {"sigla": "REDE", "nome": "Rede Sustentabilidade"},
    "DEMOCRATA": {"sigla": "DEMOCRATA", "nome": "Democrata"},
    "UP": {"sigla": "UP", "nome": "Unidade Popular"},
    "UNIAO": {"sigla": "UNIÃO", "nome": "União Brasil", "aliases": ["UNIÃO BRASIL"]},
    "PRD": {"sigla": "PRD", "nome": "Partido Renovação Democrática"},
    "MISSAO": {"sigla": "MISSÃO", "nome": "Partido Missão"},
}

_SQL_PARTIDOS = """
CREATE TABLE IF NOT EXISTS tabPapelariaPartidos (
    Chave VARCHAR(20) NOT NULL PRIMARY KEY,
    Sigla VARCHAR(30) NOT NULL,
    Nome VARCHAR(120) NULL,
    AliasesJson JSON NULL,
    Ativo TINYINT(1) NOT NULL DEFAULT 1,
    Ordem INT NOT NULL DEFAULT 0,
    AtualizadoEm TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_SQL_LOGOS = """
CREATE TABLE IF NOT EXISTS tabPapelariaPartidosLogos (
    Id VARCHAR(32) NOT NULL PRIMARY KEY,
    Chave VARCHAR(20) NOT NULL,
    Arquivo VARCHAR(160) NOT NULL,
    Rotulo VARCHAR(80) NULL,
    Padrao TINYINT(1) NOT NULL DEFAULT 0,
    Ordem INT NOT NULL DEFAULT 0,
    AtualizadoEm TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_partido (Chave)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_lock = threading.Lock()
_cache: dict[str, Any] = {"em": 0.0, "dados": None}
_tabela_ok = False


class PartidosError(ValueError):
    """Cadastro de partido ou logo inválido."""


# ---------------------------------------------------------------------------
# Normalização
# ---------------------------------------------------------------------------


def normalizar_sigla(valor: Any) -> str:
    """``"UNIÃO/DF"`` → ``"UNIAO"``; ``"PCdoB"`` → ``"PCDOB"``."""
    texto = str(valor or "").split("/")[0]
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return re.sub(r"[^A-Z0-9]", "", texto.upper())[:20]


def _rotulo_do_arquivo(nome: str) -> str:
    base = Path(nome).stem
    base = re.sub(r"^\d+[_\-\s]*", "", base)
    base = re.sub(r"[_\-]+", " ", base).strip()
    return (base[:1].upper() + base[1:])[:80] if base else "Logo"


def _aliases(raw: Any) -> list[str]:
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode("utf-8")
    if isinstance(raw, str):
        texto = raw.strip()
        if texto.startswith("["):
            try:
                raw = json.loads(texto)
            except json.JSONDecodeError:
                raw = []
        else:
            raw = [p for p in re.split(r"[,;\n]", texto)]
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for a in raw:
        s = str(a or "").strip()[:40]
        if s and s not in out:
            out.append(s)
    return out[:ALIASES_MAX]


# ---------------------------------------------------------------------------
# Catálogo
# ---------------------------------------------------------------------------


def ensure_tabela() -> None:
    global _tabela_ok
    if _tabela_ok:
        return
    db.execute_query(_SQL_PARTIDOS)
    db.execute_query(_SQL_LOGOS)
    _tabela_ok = True
    try:
        importar_logos_dos_assets()
    except Exception as exc:  # catálogo continua utilizável sem a importação
        logger.warning("Partidos: importação das logos padrão falhou: %s", exc)


def invalidar_cache() -> None:
    with _lock:
        _cache["dados"] = None


def _copia(dados: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(p, aliases=list(p["aliases"]), logos=[dict(l) for l in p["logos"]]) for p in dados]


def listar() -> list[dict[str, Any]]:
    with _lock:
        if _cache["dados"] is not None and time.monotonic() - _cache["em"] < 15.0:
            return _copia(_cache["dados"])
    ensure_tabela()
    rows = db.execute_query(
        "SELECT Chave, Sigla, Nome, AliasesJson, Ativo, Ordem FROM tabPapelariaPartidos ORDER BY Ordem, Chave"
    ) or []
    logos_rows = db.execute_query(
        "SELECT Id, Chave, Arquivo, Rotulo, Padrao, Ordem FROM tabPapelariaPartidosLogos ORDER BY Chave, Ordem, Id"
    ) or []
    logos_por: dict[str, list[dict[str, Any]]] = {}
    for l in logos_rows:
        logos_por.setdefault(str(l["Chave"]), []).append(
            {
                "id": str(l["Id"]),
                "arquivo": str(l["Arquivo"]),
                "rotulo": str(l.get("Rotulo") or _rotulo_do_arquivo(str(l["Arquivo"]))),
                "padrao": bool(l.get("Padrao")),
            }
        )
    dados = []
    for r in rows:
        chave = str(r["Chave"])
        logos = logos_por.get(chave, [])
        # Sempre exatamente uma padrão (a primeira, se nenhuma marcada).
        if logos and not any(l["padrao"] for l in logos):
            logos[0]["padrao"] = True
        elif sum(1 for l in logos if l["padrao"]) > 1:
            primeira = next(l for l in logos if l["padrao"])
            for l in logos:
                l["padrao"] = l is primeira
        dados.append(
            {
                "chave": chave,
                "sigla": str(r.get("Sigla") or chave),
                "nome": str(r.get("Nome") or ""),
                "aliases": _aliases(r.get("AliasesJson")),
                "ativo": bool(r.get("Ativo")),
                "logos": logos,
            }
        )
    with _lock:
        _cache["dados"] = dados
        _cache["em"] = time.monotonic()
    return _copia(dados)


def por_chave() -> dict[str, dict[str, Any]]:
    return {p["chave"]: p for p in listar()}


def resolver(valor: Any) -> Optional[dict[str, Any]]:
    """Partido ativo cuja sigla, alias ou nome corresponde ao valor informado."""
    alvo = normalizar_sigla(valor)
    if not alvo:
        return None
    ativos = [p for p in listar() if p["ativo"]]
    for p in ativos:
        if p["chave"] == alvo or normalizar_sigla(p["sigla"]) == alvo:
            return p
    for p in ativos:
        if any(normalizar_sigla(a) == alvo for a in p["aliases"]):
            return p
    for p in ativos:
        if p["nome"] and normalizar_sigla(p["nome"]) == alvo:
            return p
    return None


def logo_escolhida(partido: dict[str, Any], logo_id: Optional[str]) -> Optional[dict[str, Any]]:
    """A logo pedida (se for desse partido) ou a padrão."""
    logos = partido.get("logos") or []
    if logo_id:
        achada = next((l for l in logos if l["id"] == logo_id), None)
        if achada:
            return achada
    return next((l for l in logos if l["padrao"]), logos[0] if logos else None)


def caminho_arquivo(chave: str, arquivo: Optional[str]) -> Optional[Path]:
    if not arquivo:
        return None
    p = PASTA_LOGOS / chave / str(arquivo)
    return p if p.is_file() else None


def importar_logos_dos_assets() -> dict[str, int]:
    """
    Importa ``assets/papelaria_partidos/NN_SIGLA/*``: cria o partido se faltar e
    acrescenta as logos ainda não importadas. Cada partido é importado uma
    única vez (excluído pelo admin não volta).
    """
    if not ASSETS_LOGOS.is_dir():
        return {"partidos": 0, "logos": 0}
    PASTA_LOGOS.mkdir(parents=True, exist_ok=True)
    marca = PASTA_LOGOS / _MARCA_IMPORTADOS
    try:
        importados = set(json.loads(marca.read_text(encoding="utf-8"))) if marca.is_file() else set()
    except (OSError, json.JSONDecodeError):
        importados = set()
    pendentes: list[tuple[int, str, Path]] = []
    for pasta in sorted(ASSETS_LOGOS.iterdir()):
        m = _PASTA_ASSET_RE.match(pasta.name)
        if not pasta.is_dir() or not m:
            continue
        chave = normalizar_sigla(m.group(2))
        if chave and chave not in importados:
            pendentes.append((int(m.group(1)), chave, pasta))
    if not pendentes:
        return {"partidos": 0, "logos": 0}
    rows = db.execute_query("SELECT Chave, Ordem FROM tabPapelariaPartidos") or []
    existentes = {str(r["Chave"]) for r in rows}
    ordem_max = max([int(r.get("Ordem") or 0) for r in rows] or [0])
    novos = logos_n = 0
    for _num, chave, pasta in sorted(pendentes):
        arquivos = sorted(a for a in pasta.iterdir() if a.is_file() and a.suffix.lower() in (".png", ".pdf"))
        if chave not in existentes:
            info = _PADRAO.get(chave, {})
            ordem_max += 10
            db.execute_query(
                """
                INSERT INTO tabPapelariaPartidos (Chave, Sigla, Nome, AliasesJson, Ativo, Ordem)
                VALUES (%(c)s, %(s)s, %(n)s, %(a)s, 1, %(o)s)
                """,
                {
                    "c": chave,
                    "s": info.get("sigla") or pasta.name.split("_", 1)[1],
                    "n": info.get("nome") or "",
                    "a": json.dumps(info.get("aliases") or [], ensure_ascii=False),
                    "o": ordem_max,
                },
            )
            existentes.add(chave)
            novos += 1
        destino_dir = PASTA_LOGOS / chave
        destino_dir.mkdir(parents=True, exist_ok=True)
        for ordem, arq in enumerate(arquivos):
            nome = arq.name.lower()
            if not (destino_dir / nome).exists():
                shutil.copyfile(arq, destino_dir / nome)
            db.execute_query(
                """
                INSERT INTO tabPapelariaPartidosLogos (Id, Chave, Arquivo, Rotulo, Padrao, Ordem)
                VALUES (%(i)s, %(c)s, %(a)s, %(r)s, %(p)s, %(o)s)
                """,
                {
                    "i": uuid.uuid4().hex[:16],
                    "c": chave,
                    "a": nome,
                    "r": _rotulo_do_arquivo(nome),
                    "p": 1 if ordem == 0 else 0,
                    "o": (ordem + 1) * 10,
                },
            )
            logos_n += 1
        importados.add(chave)
    marca.write_text(json.dumps(sorted(importados)), encoding="utf-8")
    invalidar_cache()
    logger.info("Partidos: %s partido(s) e %s logo(s) importados dos assets.", novos, logos_n)
    return {"partidos": novos, "logos": logos_n}


def salvar_lista(raw: Any) -> list[dict[str, Any]]:
    """Substitui o cadastro (ordem = ordem da lista). Logos de partidos removidos saem junto."""
    if not isinstance(raw, list):
        raise PartidosError("Envie a lista de partidos.")
    vistas: set[str] = set()
    apelidos: dict[str, str] = {}
    itens: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise PartidosError("Partido inválido.")
        sigla = str(item.get("sigla") or "").strip()[:30]
        chave = str(item.get("chave") or "").strip().upper() or normalizar_sigla(sigla)
        if not sigla:
            raise PartidosError("Informe a sigla de todos os partidos.")
        if not CHAVE_RE.match(chave):
            raise PartidosError(f"Sigla inválida: «{sigla}».")
        if chave in vistas:
            raise PartidosError(f"Partido repetido: {sigla}.")
        vistas.add(chave)
        aliases = _aliases(item.get("aliases"))
        for a in [sigla, *aliases]:
            n = normalizar_sigla(a)
            if n and apelidos.get(n, chave) != chave:
                raise PartidosError(f"«{a}» já identifica o partido {apelidos[n]}.")
            if n:
                apelidos[n] = chave
        itens.append(
            {
                "chave": chave,
                "sigla": sigla,
                "nome": str(item.get("nome") or "").strip()[:120],
                "aliases": aliases,
                "ativo": bool(item.get("ativo", True)),
            }
        )
    ensure_tabela()
    ops: list[Any] = [("DELETE FROM tabPapelariaPartidos", None)]
    if itens:
        marcadores = ", ".join(f"%(k{i})s" for i in range(len(itens)))
        ops.append(
            (
                f"DELETE FROM tabPapelariaPartidosLogos WHERE Chave NOT IN ({marcadores})",
                {f"k{i}": p["chave"] for i, p in enumerate(itens)},
            )
        )
    else:
        ops.append(("DELETE FROM tabPapelariaPartidosLogos", None))
    for ordem, p in enumerate(itens):
        ops.append(
            (
                """
                INSERT INTO tabPapelariaPartidos (Chave, Sigla, Nome, AliasesJson, Ativo, Ordem)
                VALUES (%(c)s, %(s)s, %(n)s, %(a)s, %(at)s, %(o)s)
                """,
                {
                    "c": p["chave"],
                    "s": p["sigla"],
                    "n": p["nome"],
                    "a": json.dumps(p["aliases"], ensure_ascii=False),
                    "at": 1 if p["ativo"] else 0,
                    "o": (ordem + 1) * 10,
                },
            )
        )
    db.execute_transaction(ops)
    invalidar_cache()
    return listar()


def _partido_ou_erro(chave: str) -> dict[str, Any]:
    p = por_chave().get(str(chave or "").upper())
    if not p:
        raise LookupError("Partido não encontrado.")
    return p


def salvar_logo(chave: str, filename: str, content: bytes, rotulo: Optional[str] = None) -> dict[str, Any]:
    """Nova logo do partido: SVG e PDF viram PDF vetorial (1ª página); PNG/JPG viram PNG."""
    import fitz

    partido = _partido_ou_erro(chave)
    chave = partido["chave"]
    if not content or len(content) > MAX_LOGO_BYTES:
        raise PartidosError("Envie uma logo de até 5 MB.")
    nome = (filename or "").lower()
    try:
        if nome.endswith(".png"):
            fitz.Pixmap(content)  # valida
            sufixo, dados = ".png", content
        elif nome.endswith((".jpg", ".jpeg")):
            pix = fitz.Pixmap(content)
            sufixo, dados = ".png", pix.tobytes("png")
        elif nome.endswith(".svg") or nome.endswith(".pdf"):
            with fitz.open(stream=content, filetype="svg" if nome.endswith(".svg") else "pdf") as src:
                pdf = fitz.open("pdf", src.convert_to_pdf(0, 0)) if nome.endswith(".svg") else fitz.open("pdf", content)
                with pdf:
                    um = fitz.open()
                    um.insert_pdf(pdf, from_page=0, to_page=0)
                    dados = normalizar_preto_k(um.tobytes(garbage=4, deflate=True))
                    um.close()
            sufixo = ".pdf"
        else:
            raise PartidosError("Formato da logo: SVG, PDF, PNG ou JPG.")
    except PartidosError:
        raise
    except Exception as exc:
        raise PartidosError(f"Não foi possível ler a logo: {exc}") from exc
    logo_id = uuid.uuid4().hex[:16]
    arquivo = f"{logo_id}{sufixo}"
    pasta = PASTA_LOGOS / chave
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / arquivo).write_bytes(dados)
    ordem = (len(partido["logos"]) + 1) * 10
    db.execute_query(
        """
        INSERT INTO tabPapelariaPartidosLogos (Id, Chave, Arquivo, Rotulo, Padrao, Ordem)
        VALUES (%(i)s, %(c)s, %(a)s, %(r)s, %(p)s, %(o)s)
        """,
        {
            "i": logo_id,
            "c": chave,
            "a": arquivo,
            "r": (str(rotulo or "").strip() or _rotulo_do_arquivo(filename or "Logo"))[:80],
            "p": 0 if partido["logos"] else 1,
            "o": ordem,
        },
    )
    invalidar_cache()
    return por_chave()[chave]


def _logo_ou_erro(partido: dict[str, Any], logo_id: str) -> dict[str, Any]:
    logo = next((l for l in partido["logos"] if l["id"] == logo_id), None)
    if not logo:
        raise LookupError("Logo não encontrada.")
    return logo


def atualizar_logo(
    chave: str, logo_id: str, *, rotulo: Optional[str] = None, padrao: Optional[bool] = None
) -> dict[str, Any]:
    partido = _partido_ou_erro(chave)
    _logo_ou_erro(partido, logo_id)
    ops: list[Any] = []
    if rotulo is not None:
        texto = str(rotulo).strip()[:80]
        if not texto:
            raise PartidosError("Informe o nome da logo.")
        ops.append(("UPDATE tabPapelariaPartidosLogos SET Rotulo = %(r)s WHERE Id = %(i)s", {"r": texto, "i": logo_id}))
    if padrao:
        ops.append(("UPDATE tabPapelariaPartidosLogos SET Padrao = 0 WHERE Chave = %(c)s", {"c": partido["chave"]}))
        ops.append(("UPDATE tabPapelariaPartidosLogos SET Padrao = 1 WHERE Id = %(i)s", {"i": logo_id}))
    if ops:
        db.execute_transaction(ops)
        invalidar_cache()
    return por_chave()[partido["chave"]]


def remover_logo(chave: str, logo_id: str) -> dict[str, Any]:
    partido = _partido_ou_erro(chave)
    logo = _logo_ou_erro(partido, logo_id)
    db.execute_query("DELETE FROM tabPapelariaPartidosLogos WHERE Id = %(i)s", {"i": logo_id})
    p = caminho_arquivo(partido["chave"], logo["arquivo"])
    if p is not None:
        try:
            p.unlink()
        except OSError as exc:
            logger.warning("Partidos: não foi possível apagar %s: %s", p, exc)
    invalidar_cache()
    return por_chave()[partido["chave"]]


def logo_png(chave: str, logo_id: str, tamanho_px: int = 240) -> Optional[bytes]:
    """PNG da logo para exibir no admin e na prévia (miniatura)."""
    import fitz

    partido = por_chave().get(str(chave or "").upper())
    logo = next((l for l in (partido or {}).get("logos") or [] if l["id"] == logo_id), None)
    p = caminho_arquivo(partido["chave"], logo["arquivo"]) if partido and logo else None
    if not p:
        return None
    if p.suffix.lower() == ".png":
        return p.read_bytes()
    with fitz.open(str(p)) as d:
        pg = d[0]
        zoom = tamanho_px / max(pg.rect.width, pg.rect.height, 1)
        return pg.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=True).tobytes("png")


def proporcao(caminho: Path) -> float:
    """Largura ÷ altura da logo (1.0 se não der para ler)."""
    import fitz

    try:
        if caminho.suffix.lower() == ".png":
            pix = fitz.Pixmap(str(caminho))
            w, h = pix.width, pix.height
        else:
            with fitz.open(str(caminho)) as d:
                w, h = d[0].rect.width, d[0].rect.height
        return float(w) / float(h) if w > 0 and h > 0 else 1.0
    except Exception:
        return 1.0
