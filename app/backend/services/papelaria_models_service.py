"""
Modelos Corel de papelaria: leitura da planilha, importação MySQL, matching OS e prefill.
Sem automação COM — geração real fica no worker Windows (fase posterior).
"""
from __future__ import annotations

import json
import logging
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Optional

from config_manager import PROJECT_ROOT
from database import db

logger = logging.getLogger(__name__)

# --- Caminhos (servidor não expõe UNC ao frontend) ---
SPREADSHEET_PATH = PROJECT_ROOT / "Modelos" / "papelaria" / "papelaria_variacoes_unicas.xlsx"
ABA_PLANILHA = "Variacoes"
COREL_MODELS_DFS_DIR = (
    r"\\redecamara\DfsData\CGraf\Sefoc\Laboratorio\Modelos\Modelos Corel\Papelaria\CSP\WEB"
)
COREL_MODELS_DEV_DIR = PROJECT_ROOT / "Modelos" / "papelaria" / "cdr"

ORDEM_VARIAVEIS = [
    "nome_deputado",
    "genero",
    "partido",
    "uf",
    "anexo",
    "gabinete",
    "email",
    "nome_assessor",
    "contato_assessor",
    "funcao_assessor",
]

ROTULOS_VARIAVEIS: dict[str, str] = {
    "nome_deputado": "Nome do deputado/deputada",
    "genero": "Gênero/Cargo",
    "partido": "Partido",
    "uf": "UF",
    "anexo": "Anexo",
    "gabinete": "Gabinete",
    "email": "E-mail",
    "nome_assessor": "Nome do assessor/assessora",
    "contato_assessor": "Contato do assessor/assessora",
    "funcao_assessor": "Função do assessor/assessora",
}

# Templates canônicos por nome de objeto Corel (planilha / modelos legados).
# Aplicados somente quando o texto inspecionado NÃO contém `{variavel}`.
_COREL_ENDERECO_PT = (
    "Câmara dos Deputados\nAnexo {anexo}, Gabinete {gabinete}\nCEP 70160-900 - Brasília/DF"
)
_COREL_ENDERECO_EN = (
    "Chamber of Deputies\nAnnex {anexo}, Office {gabinete}\nZip Code 70160-900 - Brasília/DF"
)
_COREL_CONTATO_PT = "Fones: (61) 3215-5{gabinete}\n3215-3{gabinete}\n{email}"
_COREL_CONTATO_EN = "Phones: (61) 3215-5{gabinete}\n3215-3{gabinete}\n{email}"
_COREL_RODAPE_PT = (
    "Câmara dos Deputados | Anexo {anexo} - Gabinete {gabinete} | "
    "CEP 70160-900 - Brasília/DF\nTels (61) 3215-5{gabinete}/3{gabinete} | {email}"
)
_COREL_CABECALHO = "Gabinete {artigo} {genero_curto}\n{nome_deputado}\n- {partido}/{uf}"
_CABECALHO_LEGADO = "Gabinete do Deputado"
_CABECALHO_DERIVADO = "Gabinete {artigo} {genero_curto}"
VARIAVEIS_DERIVADAS = frozenset({"artigo", "genero_curto"})

COREL_CAMPO_TEMPLATES_CANONICOS: dict[str, str] = {
    "nomedep": "{nome_deputado}",
    "genero": "{genero}",
    "partidodep": "{partido}/{uf}",
    "nomeassessor": "{nome_assessor}",
    "contatoassessor": "{contato_assessor}",
    "funcao": "{funcao_assessor}",
    "cabecalho": _COREL_CABECALHO,
    "rodape": _COREL_RODAPE_PT,
    "endereco": _COREL_ENDERECO_PT,
    "contato": _COREL_CONTATO_PT,
}

_table_ready = False


# ---------------------------------------------------------------------------
# Utilitários (reaproveitados de Modelos/papelaria/papelaria.py)
# ---------------------------------------------------------------------------


def _prova_pdf_modelos(modelos: list[dict[str, Any]]) -> list[int]:
    """Modo Prova PDF: IDs dos modelos com PDF configurado (gerados no servidor)."""
    from services.papelaria_prova_modo import MODO_PROVA_PDF, get_modo

    if get_modo() != MODO_PROVA_PDF:
        return []
    from services.papelaria_prova_pdf_service import tem_modelo_pdf

    out: list[int] = []
    for m in modelos:
        try:
            mid = int(m.get("id") or 0)
            if mid and tem_modelo_pdf(mid):
                out.append(mid)
        except Exception:
            continue
    return out


def _as_str(value: Any, default: str = "") -> str:
    """Coerce valor do MySQL (int, etc.) para str antes de .strip()."""
    if value is None:
        return default
    return str(value).strip()


def limpar_nome_arquivo(texto: str) -> str:
    texto = str(texto).strip()
    texto = re.sub(r'[\\/*?:"<>|]', "", texto)
    texto = re.sub(r"\s+", "_", texto)
    return texto


def normalizar_gabinete(valor: str) -> str:
    numeros = re.findall(r"\d+", str(valor))
    if not numeros:
        return str(valor).strip()
    numero = numeros[-1]
    if len(numero) > 3:
        numero = numero[-3:]
    return numero.zfill(3)


def normalizar_quebras_para_corel(texto: Optional[str]) -> str:
    if texto is None:
        return ""
    texto = str(texto)
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    return texto.replace("\n", chr(13))


def enriquecer_variaveis_derivadas(dados: dict[str, Any]) -> dict[str, Any]:
    out = dict(dados)
    feminino = "deputada" in str(out.get("genero") or "").lower()
    out["artigo"] = "da" if feminino else "do"
    out["genero_curto"] = "Deputada" if feminino else "Deputado"
    return out


def extrair_variaveis(texto: Optional[str]) -> set[str]:
    if not texto:
        return set()
    variaveis = set(re.findall(r"\{([^{}]+)\}", str(texto)))
    if "nome_acessor" in variaveis:
        variaveis.remove("nome_acessor")
        variaveis.add("nome_assessor")
    return variaveis - VARIAVEIS_DERIVADAS


def parse_inline_bold(texto: str) -> tuple[str, list[tuple[int, int]]]:
    """Remove pares `**...**` e devolve texto plano + intervalos 0-based em negrito."""
    plain_parts: list[str] = []
    ranges: list[tuple[int, int]] = []
    plain_len = 0
    i = 0
    n = len(texto)
    while i < n:
        if texto.startswith("**", i):
            close = texto.find("**", i + 2)
            if close < 0:
                plain_parts.append(texto[i:])
                break
            inner = texto[i + 2 : close]
            if inner:
                start = plain_len
                plain_parts.append(inner)
                plain_len += len(inner)
                ranges.append((start, start + len(inner)))
            i = close + 2
            continue
        plain_parts.append(texto[i])
        plain_len += 1
        i += 1
    return "".join(plain_parts), ranges


def _substituir_placeholders(texto_modelo: str, dados: dict[str, Any]) -> str:
    resolvidos = enriquecer_variaveis_derivadas(dados)

    def trocar(match: re.Match[str]) -> str:
        nome_var = match.group(1).strip()
        if nome_var == "nome_acessor":
            nome_var = "nome_assessor"
        return str(resolvidos.get(nome_var, ""))

    return re.sub(r"\{([^{}]+)\}", trocar, texto_modelo)


def substituir_variaveis(texto_modelo: Optional[str], dados: dict[str, Any]) -> Optional[str]:
    if texto_modelo is None:
        return None

    texto = _substituir_placeholders(str(texto_modelo), dados)
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    plain, _ranges = parse_inline_bold(texto)
    return normalizar_quebras_para_corel(plain).replace(chr(13), "\n")


def normalize_corel_object_name(nome: str) -> str:
    t = unicodedata.normalize("NFKD", str(nome).strip())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", t.lower())


def _looks_english_campo_text(texto: str) -> bool:
    t = str(texto or "").lower()
    return bool(
        re.search(
            r"\b(chamber|annex|office|phones?|zip\s*code|federal\s+deputy)\b",
            t,
        )
    )


def resolve_canonical_campo_template(nome_campo: str, texto_inspect: str) -> Optional[str]:
    """
    Retorna template canônico para objetos Corel conhecidos quando o texto
    inspecionado não contém placeholders `{variavel}` (texto renderizado no .cdr).
    Preserva templates explícitos da planilha quando já possuem `{...}`.
    """
    if extrair_variaveis(texto_inspect):
        return None

    key = normalize_corel_object_name(nome_campo)
    if not key:
        return None

    if key == "endereco":
        return _COREL_ENDERECO_EN if _looks_english_campo_text(texto_inspect) else _COREL_ENDERECO_PT
    if key == "contato":
        return _COREL_CONTATO_EN if _looks_english_campo_text(texto_inspect) else _COREL_CONTATO_PT

    return COREL_CAMPO_TEMPLATES_CANONICOS.get(key)


def slugify_variavel_campo(nome: str, used: Optional[set[str]] = None) -> str:
    base = re.sub(r"[^\w\s-]", "", str(nome).strip())
    base = re.sub(r"\s+", "_", base).strip("_")[:64] or "campo"
    if not re.match(r"^[a-zA-Z]", base):
        base = f"c_{base}"
    if used is None:
        return base
    candidate = base
    suffix = 2
    while candidate in used:
        candidate = f"{base}_{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def normalize_campos_from_inspect(
    campos: dict[str, str],
) -> tuple[dict[str, str], list[str], dict[str, str]]:
    """Normaliza campos Corel sem `{variavel}` para placeholders editáveis."""
    normalized: dict[str, str] = {}
    variaveis_set: set[str] = set()
    labels: dict[str, str] = {}
    used_slugs: set[str] = set()

    for nome_campo, texto_raw in sorted(campos.items()):
        texto = str(texto_raw or "").strip()
        vars_in_text = extrair_variaveis(texto)
        if vars_in_text:
            normalized[nome_campo] = texto
            variaveis_set.update(vars_in_text)
            continue

        canonical = resolve_canonical_campo_template(nome_campo, texto)
        if canonical:
            normalized[nome_campo] = canonical
            variaveis_set.update(extrair_variaveis(canonical))
            continue

        slug = slugify_variavel_campo(nome_campo, used_slugs)
        normalized[nome_campo] = f"{{{slug}}}"
        variaveis_set.add(slug)
        labels[slug] = nome_campo

    return normalized, _order_variaveis_list(list(variaveis_set)), labels


def _order_variaveis_list(variaveis: list[str]) -> list[str]:
    ordenadas: list[str] = []
    seen: set[str] = set()
    for var in ORDEM_VARIAVEIS:
        if var in variaveis and var not in seen and var not in VARIAVEIS_DERIVADAS:
            ordenadas.append(var)
            seen.add(var)
    for var in sorted(variaveis):
        if var not in seen and var not in VARIAVEIS_DERIVADAS:
            ordenadas.append(var)
            seen.add(var)
    return ordenadas


def dividir_frente_verso(texto: Optional[str]) -> Optional[dict[int, str]]:
    if not texto:
        return None
    texto = str(texto).strip()
    if texto.startswith('"') and texto.endswith('"'):
        texto = texto[1:-1]
    texto = texto.replace("\r\n", "\n").replace("\r", "\n")
    padrao = re.compile(
        r"^\s*Frente:\s*\n?(.*?)\n\s*Verso:\s*\n?(.*?)\s*$",
        re.IGNORECASE | re.DOTALL,
    )
    match = padrao.match(texto)
    if not match:
        return None
    return {1: match.group(1).strip("\n"), 2: match.group(2).strip("\n")}


def normalizar_texto_produto(texto: str) -> str:
    if not texto:
        return ""
    t = unicodedata.normalize("NFKD", str(texto))
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-zA-Z0-9\s]", " ", t)
    return " ".join(t.lower().split())


def _parse_json_field(raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, (dict, list)):
        return raw
    if isinstance(raw, str):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
    return None


# ---------------------------------------------------------------------------
# Schema / tabela
# ---------------------------------------------------------------------------


_COLUNAS_EXISTENTES: set[str] = set()


def _table_has_column(column: str) -> bool:
    # Coluna não some: só a resposta positiva vai para o cache (uma consulta
    # por coluna e por modelo deixava list_modelos em ~0,85 s).
    if column in _COLUNAS_EXISTENTES:
        return True
    rows = db.execute_query(
        """
        SELECT COUNT(*) AS cnt
        FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA = DATABASE()
          AND TABLE_NAME = 'tabPapelariaModelos'
          AND COLUMN_NAME = %(col)s
        """,
        {"col": column},
    )
    if rows and rows[0].get("cnt"):
        _COLUNAS_EXISTENTES.add(column)
        return True
    return False


def ensure_papelaria_modelos_table() -> None:
    global _table_ready
    if _table_ready:
        return

    sql_path = PROJECT_ROOT / "deploy" / "sql" / "create_papelaria_modelos.sql"
    if sql_path.is_file():
        raw = sql_path.read_text(encoding="utf-8")
        for stmt in raw.split(";"):
            s = stmt.strip()
            if s:
                db.execute_query(s)

    legacy_migrations: list[tuple[str, str]] = [
        ("Produto", "VARCHAR(120) NULL"),
        ("FrenteVerso", "VARCHAR(32) NULL"),
        ("Cores", "VARCHAR(64) NULL"),
        ("ArquivoModelo", "VARCHAR(255) NULL"),
        ("NomeExibicao", "VARCHAR(255) NULL"),
        ("PastaImposicao", "VARCHAR(512) NULL"),
        ("ProvaEmailTemplatePdf", "VARCHAR(512) NULL"),
        ("ImposicaoConfigJson", "JSON NULL"),
        ("CamposJson", "JSON NULL"),
        ("VariaveisJson", "JSON NULL"),
        ("MockupConfigJson", "JSON NULL"),
        ("PreviewConfigJson", "JSON NULL"),
        ("Ativo", "TINYINT(1) NOT NULL DEFAULT 1"),
        ("Ordem", "INT NOT NULL DEFAULT 0"),
        # Frente/verso independentes: modelo padrão de cada face por produto + cores.
        ("PadraoFrente", "TINYINT(1) NOT NULL DEFAULT 0"),
        ("PadraoVerso", "TINYINT(1) NOT NULL DEFAULT 0"),
        # Face removida de um modelo antigo de 2 páginas (o outro lado continua).
        ("OcultarFrente", "TINYINT(1) NOT NULL DEFAULT 0"),
        ("OcultarVerso", "TINYINT(1) NOT NULL DEFAULT 0"),
        ("AtualizadoEm", "TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
    ]
    for col, definition in legacy_migrations:
        if not _table_has_column(col):
            try:
                db.execute_query(f"ALTER TABLE tabPapelariaModelos ADD COLUMN {col} {definition}")
            except Exception as exc:
                logger.warning("Migração coluna %s em tabPapelariaModelos: %s", col, exc)

    _migrate_cabecalho_genero_placeholders()
    _table_ready = True
    logger.info("Tabela tabPapelariaModelos verificada/criada")


def _migrate_cabecalho_genero_placeholders() -> None:
    """Atualiza cabeçalhos legados 'Gabinete do Deputado' para placeholders derivados."""
    for col in ("PreviewConfigJson", "CamposJson", "ConfigCampos"):
        if not _table_has_column(col):
            continue
        try:
            db.execute_query(
                f"""
                UPDATE tabPapelariaModelos
                SET {col} = REPLACE({col}, %(_legado)s, %(_novo)s)
                WHERE {col} IS NOT NULL
                  AND {col} LIKE %(_like)s
                """,
                {
                    "_legado": _CABECALHO_LEGADO,
                    "_novo": _CABECALHO_DERIVADO,
                    "_like": f"%{_CABECALHO_LEGADO}%",
                },
            )
        except Exception as exc:
            logger.warning("Migração cabeçalho gênero em %s: %s", col, exc)


# ---------------------------------------------------------------------------
# Planilha
# ---------------------------------------------------------------------------


def carregar_modelos_da_planilha() -> list[dict[str, Any]]:
    if not SPREADSHEET_PATH.is_file():
        raise FileNotFoundError(f"Planilha não encontrada: {SPREADSHEET_PATH}")

    from openpyxl import load_workbook

    wb = load_workbook(SPREADSHEET_PATH, data_only=True)
    ws = wb[ABA_PLANILHA]
    linha_campos = 2
    col_produto = 1
    col_frente_verso = 2
    col_cores = 3
    col_arquivo_modelo = 4
    col_inicio_campos = 5

    modelos: list[dict[str, Any]] = []

    for row in range(3, ws.max_row + 1):
        produto = ws.cell(row=row, column=col_produto).value
        frente_verso = ws.cell(row=row, column=col_frente_verso).value
        cores = ws.cell(row=row, column=col_cores).value
        arquivo_modelo = ws.cell(row=row, column=col_arquivo_modelo).value

        if not arquivo_modelo:
            continue

        arquivo_modelo = str(arquivo_modelo).strip()
        if not arquivo_modelo.lower().endswith(".cdr"):
            arquivo_modelo += ".cdr"

        campos: dict[str, str] = {}
        for col in range(col_inicio_campos, ws.max_column + 1):
            nome_campo_corel = ws.cell(row=linha_campos, column=col).value
            valor_modelo = ws.cell(row=row, column=col).value
            if not nome_campo_corel or valor_modelo is None or str(valor_modelo).strip() == "":
                continue
            campos[str(nome_campo_corel).strip()] = str(valor_modelo)

        if not campos:
            logger.info("Linha %s ignorada (sem campos válidos): %s", row, arquivo_modelo)
            continue

        variaveis: set[str] = set()
        for texto in campos.values():
            variaveis.update(extrair_variaveis(texto))

        modelos.append(
            {
                "linha_planilha": row,
                "produto": str(produto or "").strip(),
                "frente_verso": str(frente_verso or "").strip(),
                "cores": str(cores or "").strip(),
                "arquivo_modelo": arquivo_modelo,
                "campos": campos,
                "variaveis": sorted(variaveis),
            }
        )

    return modelos


def importar_planilha() -> dict[str, int]:
    ensure_papelaria_modelos_table()
    planilha = carregar_modelos_da_planilha()

    criados = 0
    atualizados = 0
    ignorados = 0

    has_legacy = _table_has_column("NomeProduto")

    for idx, modelo in enumerate(planilha):
        ordem = (idx + 1) * 10
        params = {
            "produto": modelo["produto"],
            "frente_verso": modelo["frente_verso"],
            "cores": modelo["cores"],
            "arquivo": modelo["arquivo_modelo"],
            "campos": json.dumps(modelo["campos"], ensure_ascii=False),
            "variaveis": json.dumps(modelo["variaveis"], ensure_ascii=False),
            "ordem": ordem,
        }

        existing = db.execute_query(
            """
            SELECT ID FROM tabPapelariaModelos
            WHERE Produto = %(produto)s
              AND FrenteVerso = %(frente_verso)s
              AND Cores = %(cores)s
              AND ArquivoModelo = %(arquivo)s
            LIMIT 1
            """,
            params,
        )

        if existing:
            modelo_id = existing[0]["ID"]
            if has_legacy:
                db.execute_query(
                    """
                    UPDATE tabPapelariaModelos SET
                        CamposJson = %(campos)s,
                        VariaveisJson = %(variaveis)s,
                        Ativo = 1,
                        Ordem = %(ordem)s,
                        NomeProduto = %(produto)s,
                        NomeArquivo = %(arquivo)s,
                        ConfigCampos = %(campos)s
                    WHERE ID = %(id)s
                    """,
                    {**params, "id": modelo_id},
                )
            else:
                db.execute_query(
                    """
                    UPDATE tabPapelariaModelos SET
                        CamposJson = %(campos)s,
                        VariaveisJson = %(variaveis)s,
                        Ativo = 1,
                        Ordem = %(ordem)s
                    WHERE ID = %(id)s
                    """,
                    {**params, "id": modelo_id},
                )
            atualizados += 1
        else:
            if has_legacy:
                db.execute_query(
                    """
                    INSERT INTO tabPapelariaModelos (
                        Produto, FrenteVerso, Cores, ArquivoModelo,
                        CamposJson, VariaveisJson, Ativo, Ordem,
                        NomeProduto, NomeArquivo, ConfigCampos
                    ) VALUES (
                        %(produto)s, %(frente_verso)s, %(cores)s, %(arquivo)s,
                        %(campos)s, %(variaveis)s, 1, %(ordem)s,
                        %(produto)s, %(arquivo)s, %(campos)s
                    )
                    """,
                    params,
                )
            else:
                db.execute_query(
                    """
                    INSERT INTO tabPapelariaModelos (
                        Produto, FrenteVerso, Cores, ArquivoModelo,
                        CamposJson, VariaveisJson, Ativo, Ordem
                    ) VALUES (
                        %(produto)s, %(frente_verso)s, %(cores)s, %(arquivo)s,
                        %(campos)s, %(variaveis)s, 1, %(ordem)s
                    )
                    """,
                    params,
                )
            criados += 1

    return {"criados": criados, "atualizados": atualizados, "ignorados": ignorados}


def _ensure_modelos_importados_se_vazio() -> None:
    ensure_papelaria_modelos_table()
    rows = db.execute_query("SELECT COUNT(*) AS cnt FROM tabPapelariaModelos WHERE Ativo = 1")
    if rows and rows[0].get("cnt", 0) > 0:
        return
    if not SPREADSHEET_PATH.is_file():
        logger.warning("Planilha papelaria ausente; modelos não importados automaticamente.")
        return
    try:
        result = importar_planilha()
        logger.info("Importação automática papelaria: %s", result)
    except Exception as exc:
        logger.error("Falha na importação automática da planilha papelaria: %s", exc)


# ---------------------------------------------------------------------------
# Leitura DB
# ---------------------------------------------------------------------------


def _json_column_from_row(row: dict[str, Any], column: str) -> Optional[str]:
    if column not in row:
        return None
    raw = row.get(column)
    if raw is None:
        return None
    if isinstance(raw, str):
        return raw.strip() or None
    if isinstance(raw, dict):
        return json.dumps(raw, ensure_ascii=False)
    return None


def _mockup_config_json_from_row(row: dict[str, Any]) -> Optional[str]:
    return _json_column_from_row(row, "MockupConfigJson")


def _preview_config_json_from_row(row: dict[str, Any]) -> Optional[str]:
    return _json_column_from_row(row, "PreviewConfigJson")


def _imposicao_config_json_from_row(row: dict[str, Any]) -> Optional[str]:
    return _json_column_from_row(row, "ImposicaoConfigJson")


def _tem_imposicao_disponivel(
    *,
    produto: str,
    modelo_imposicao_config_json: Any,
) -> bool:
    """True se houver Digital e/ou Offset (override do modelo ou padrão do produto)."""
    if not str(produto or "").strip() and not modelo_imposicao_config_json:
        return False
    try:
        from services import papelaria_produto_imposicao_service as produto_imp_svc

        opcoes = produto_imp_svc.resolve_imposicao_opcoes(
            produto=produto or "",
            modelo_imposicao_config_json=modelo_imposicao_config_json,
        )
        if opcoes.get("variantes_disponiveis"):
            return True
    except Exception:
        if modelo_imposicao_config_json:
            return True
    # Perfil v2 aprovado (Configurações → Papelaria → Imposição).
    try:
        from services import papelaria_imposicao_perfil_store as perfil_store

        nome = str(produto or "").strip().lower()
        return bool(nome) and nome in perfil_store.produtos_com_perfil_ativo()
    except Exception:
        return False


def _models_select_columns() -> str:
    cols = [
        "ID",
        "Produto",
        "FrenteVerso",
        "Cores",
        "ArquivoModelo",
        "CamposJson",
        "VariaveisJson",
        "Ativo",
        "Ordem",
    ]
    for legacy in ("NomeProduto", "NomeArquivo", "ConfigCampos"):
        if _table_has_column(legacy):
            cols.append(legacy)
    if _table_has_column("MockupConfigJson"):
        cols.append("MockupConfigJson")
    if _table_has_column("PreviewConfigJson"):
        cols.append("PreviewConfigJson")
    if _table_has_column("NomeExibicao"):
        cols.append("NomeExibicao")
    if _table_has_column("PastaImposicao"):
        cols.append("PastaImposicao")
    if _table_has_column("ProvaEmailTemplatePdf"):
        cols.append("ProvaEmailTemplatePdf")
    if _table_has_column("ImposicaoConfigJson"):
        cols.append("ImposicaoConfigJson")
    for col in ("PadraoFrente", "PadraoVerso", "OcultarFrente", "OcultarVerso"):
        if _table_has_column(col):
            cols.append(col)
    return ", ".join(cols)


def _build_nome_exibicao_padrao(produto: str, frente: str, cores: str) -> str:
    nome_exibicao = produto
    if frente:
        nome_exibicao += f" — {frente}"
    if cores:
        nome_exibicao += f" — {cores}"
    return nome_exibicao


_DRIVE_ABS_RE = re.compile(r"^[A-Za-z]:[\\/]")


def normalize_pasta_imposicao(value: Any) -> Optional[str]:
    """Valida e normaliza pasta UNC/absoluta; vazio → None (fallback Sefoc)."""
    raw = _as_str(value)
    if not raw:
        return None
    if len(raw) > 512:
        raise ValueError("Pasta de imposição deve ter no máximo 512 caracteres.")
    if raw.startswith("\\\\") or raw.startswith("//") or _DRIVE_ABS_RE.match(raw):
        return os.path.normpath(raw)
    raise ValueError(
        "Pasta de imposição deve ser caminho absoluto UNC (\\\\servidor\\...) "
        "ou com letra de unidade (ex.: C:\\pasta)."
    )


def _resolve_nome_exibicao(
    row: dict[str, Any],
    produto: str,
    frente: str,
    cores: str,
) -> str:
    if _table_has_column("NomeExibicao"):
        custom = _as_str(row.get("NomeExibicao"))
        if custom:
            return custom
    return _build_nome_exibicao_padrao(produto, frente, cores)


def _row_to_modelo(row: dict[str, Any], include_campos: bool = False) -> dict[str, Any]:
    campos = _parse_json_field(row.get("CamposJson"))
    if not campos and row.get("ConfigCampos") is not None:
        campos = _parse_json_field(row.get("ConfigCampos"))
    if isinstance(campos, list):
        campos = {f.get("key", f.get("nome", "")): f.get("valor", "") for f in campos if isinstance(f, dict)}

    variaveis = _parse_json_field(row.get("VariaveisJson"))
    if isinstance(campos, dict) and campos:
        if include_campos:
            campos, variaveis, _ = normalize_campos_from_inspect(campos)
        else:
            vars_from_text: set[str] = set()
            for texto in campos.values():
                vars_from_text.update(extrair_variaveis(str(texto)))
            if vars_from_text:
                if not variaveis:
                    variaveis = _order_variaveis_list(list(vars_from_text))
            elif not variaveis:
                _, variaveis, _ = normalize_campos_from_inspect(campos)
    if not isinstance(variaveis, list):
        variaveis = []

    produto = (row.get("Produto") or row.get("NomeProduto") or "").strip()
    arquivo = (row.get("ArquivoModelo") or row.get("NomeArquivo") or "").strip()
    frente = (row.get("FrenteVerso") or "").strip()
    cores = (row.get("Cores") or "").strip()

    nome_exibicao = _resolve_nome_exibicao(row, produto, frente, cores)

    mockup_json = _mockup_config_json_from_row(row)
    preview_json = _preview_config_json_from_row(row)
    imposicao_json = _imposicao_config_json_from_row(row)

    pasta_imposicao = None
    if _table_has_column("PastaImposicao"):
        pasta_raw = _as_str(row.get("PastaImposicao"))
        pasta_imposicao = pasta_raw or None

    prova_email_template_pdf = None
    if _table_has_column("ProvaEmailTemplatePdf"):
        tmpl_raw = _as_str(row.get("ProvaEmailTemplatePdf"))
        prova_email_template_pdf = tmpl_raw or None

    out: dict[str, Any] = {
        "id": row["ID"],
        "produto": produto,
        "frente_versao": frente,
        "cores": cores,
        "arquivo_modelo": arquivo,
        "variaveis": variaveis,
        "nome_exibicao": nome_exibicao,
        "pasta_imposicao": pasta_imposicao,
        "prova_email_template_pdf": prova_email_template_pdf,
        "ordem": row.get("Ordem") or 0,
        "mockup_config_json": mockup_json,
        "tem_mockup_config": bool(mockup_json),
        "preview_config_json": preview_json,
        "tem_preview_config": bool(preview_json),
        "imposicao_config_json": imposicao_json,
        "padrao_frente": bool(row.get("PadraoFrente")),
        "padrao_verso": bool(row.get("PadraoVerso")),
        "ocultar_frente": bool(row.get("OcultarFrente")),
        "ocultar_verso": bool(row.get("OcultarVerso")),
        "tem_imposicao_config": _tem_imposicao_disponivel(
            produto=produto,
            modelo_imposicao_config_json=imposicao_json,
        ),
    }
    if include_campos:
        out["campos"] = campos if isinstance(campos, dict) else {}
        from services.papelaria_variaveis_service import variaveis_do_pdf_do_modelo

        out["redes_bloco"] = _redes_bloco_publico(int(row["ID"]))
        variaveis_pdf = variaveis_do_pdf_do_modelo(int(row["ID"]))
        if variaveis_pdf is not None:
            # Prova PDF: os campos do formulário são as variáveis dos textos ligados no PDF.
            out["variaveis"] = variaveis_pdf
            out["campos_formulario"] = build_campos_formulario(
                variaveis_pdf, _infer_campo_labels(None, variaveis_pdf, preview_json)
            )
        else:
            out["campos_formulario"] = _build_campos_formulario_com_preview(
                variaveis,
                preview_json,
                campos if isinstance(campos, dict) else None,
            )
    # Mockup 3D vale por produto (só frente / frente e verso), não por modelo.
    from services.papelaria_produto_mockup_service import aplicar_no_modelo

    return aplicar_no_modelo(out)


def _redes_bloco_publico(modelo_id: int) -> Optional[dict[str, Any]]:
    """Bloco de redes sociais do modelo (Prova PDF) para o formulário da Papelaria."""
    try:
        from services import papelaria_prova_pdf_service as pdf_svc
        from services import papelaria_redes_service as redes_svc

        if not pdf_svc.caminho_pdf(modelo_id).is_file():
            return None
        bloco = pdf_svc.carregar_config(modelo_id).get("redes")
        if not isinstance(bloco, dict) or not bloco.get("ativo"):
            return None
        redes = redes_svc.redes_do_bloco(bloco)
        usados = {e for r in redes for e in (r.get("logos") or {})}
        return {
            "max": int(bloco.get("max") or 6),
            "estilo_padrao": bloco.get("estilo_padrao") or redes_svc.ESTILO_PADRAO,
            # Estilos com ao menos um logo entre as redes do bloco.
            "estilos": [e for e in redes_svc.ESTILOS if e["id"] in usados],
            "redes": [
                {
                    "chave": r["chave"],
                    "nome": r["nome"],
                    "exemplo": r["exemplo"],
                    "logo_url": f"/papelaria/redes/{r['chave']}/logo.png" if r.get("logo") else None,
                    "logos_url": {
                        e: f"/papelaria/redes/{r['chave']}/logo.png?estilo={e}" for e in (r.get("logos") or {})
                    },
                }
                for r in redes
            ],
        }
    except Exception as exc:
        logger.warning("Bloco de redes do modelo %s indisponível: %s", modelo_id, exc)
        return None


def _infer_campo_labels(
    campos: Optional[dict[str, str]],
    variaveis: list[str],
    preview_config_json: Optional[str],
) -> dict[str, str]:
    labels: dict[str, str] = {}
    if preview_config_json:
        try:
            from services import papelaria_live_preview_service as preview_svc

            parsed = preview_svc.parse_preview_config_json(preview_config_json)
            raw_labels = parsed.get("campoLabels") if parsed else None
            if isinstance(raw_labels, dict):
                labels = {str(k): str(v) for k, v in raw_labels.items() if str(k).strip()}
        except ValueError:
            pass

    if labels or not campos:
        return labels

    used_slugs: set[str] = set()
    for nome_campo, texto_raw in campos.items():
        texto = str(texto_raw or "").strip()
        if extrair_variaveis(texto):
            continue
        if resolve_canonical_campo_template(nome_campo, texto):
            continue
        slug = slugify_variavel_campo(nome_campo, used_slugs)
        if slug in variaveis:
            labels[slug] = str(nome_campo)
    return labels


def _build_campos_formulario_com_preview(
    variaveis: list[str],
    preview_config_json: Optional[str],
    campos: Optional[dict[str, str]] = None,
) -> list[dict[str, Any]]:
    """Formulário base + campos dinâmicos opcionais da prévia (retrocompatível)."""
    labels = _infer_campo_labels(campos, variaveis, preview_config_json)
    base = build_campos_formulario(variaveis, labels)
    if not preview_config_json:
        return base
    try:
        from services import papelaria_live_preview_service as preview_svc

        parsed = preview_svc.parse_preview_config_json(preview_config_json)
    except ValueError:
        return base
    if not parsed or not parsed.get("habilitarCamposDinamicos"):
        return base
    dinamicos = parsed.get("camposDinamicos") or []
    if not isinstance(dinamicos, list):
        return base
    keys_existentes = {f["key"] for f in base}
    for item in dinamicos:
        if not isinstance(item, dict):
            continue
        variavel = str(item.get("variavel") or item.get("key") or "").strip()
        if not variavel or variavel in keys_existentes or variavel in VARIAVEIS_DERIVADAS:
            continue
        field_type = item.get("tipo") or ("email" if variavel == "email" else "text")
        base.append(
            {
                "key": variavel,
                "label": item.get("label") or ROTULOS_VARIAVEIS.get(variavel, variavel),
                "type": field_type,
                "required": bool(item.get("required", False)),
                "rows": 3 if field_type == "textarea" else None,
                "dinamico": True,
            }
        )
        keys_existentes.add(variavel)
    return base


def list_modelos(
    produto: Optional[str] = None,
    cores: Optional[str] = None,
    frente_verso: Optional[str] = None,
) -> list[dict[str, Any]]:
    _ensure_modelos_importados_se_vazio()
    ensure_papelaria_modelos_table()

    query = f"""
        SELECT {_models_select_columns()}
        FROM tabPapelariaModelos
        WHERE Ativo = 1
    """
    params: dict[str, Any] = {}
    if produto:
        query += " AND (Produto = %(produto)s OR NomeProduto = %(produto)s)"
        params["produto"] = produto.strip()
    if cores:
        query += " AND Cores = %(cores)s"
        params["cores"] = cores.strip()
    if frente_verso:
        query += " AND FrenteVerso = %(frente_verso)s"
        params["frente_verso"] = frente_verso.strip()
    query += " ORDER BY Ordem ASC, Produto ASC, FrenteVerso ASC, Cores ASC"

    rows = db.execute_query(query, params or None)
    return [_row_to_modelo(r) for r in rows]


def _anexar_tem_prova_pdf(modelo: dict[str, Any]) -> dict[str, Any]:
    """Flag da prévia PDF ao vivo (mesmo critério de ``tem_modelo_pdf``)."""
    try:
        mid = int(modelo.get("id") or 0)
    except (TypeError, ValueError):
        mid = 0
    if not mid:
        modelo["tem_prova_pdf"] = False
        return modelo
    try:
        from services.papelaria_prova_pdf_service import tem_modelo_pdf

        modelo["tem_prova_pdf"] = bool(tem_modelo_pdf(mid))
    except Exception:
        modelo["tem_prova_pdf"] = False
    return modelo


def get_modelo_by_id(modelo_id: int) -> Optional[dict[str, Any]]:
    ensure_papelaria_modelos_table()
    rows = db.execute_query(
        f"""
        SELECT {_models_select_columns()}
        FROM tabPapelariaModelos
        WHERE ID = %(id)s AND Ativo = 1
        LIMIT 1
        """,
        {"id": modelo_id},
    )
    if not rows:
        return None
    return _anexar_tem_prova_pdf(
        _attach_preview_faces(_row_to_modelo(rows[0], include_campos=True))
    )


def list_modelos_admin() -> list[dict[str, Any]]:
    """Lista modelos para admin (inclui flag de mockup)."""
    ensure_papelaria_modelos_table()
    rows = db.execute_query(
        f"""
        SELECT {_models_select_columns()}
        FROM tabPapelariaModelos
        WHERE Ativo = 1
        ORDER BY Ordem ASC, Produto ASC, FrenteVerso ASC, Cores ASC
        """
    )
    return [_attach_preview_faces(_row_to_modelo(r)) for r in rows]


def get_modelo_admin_by_id(modelo_id: int) -> Optional[dict[str, Any]]:
    ensure_papelaria_modelos_table()
    rows = db.execute_query(
        f"""
        SELECT {_models_select_columns()}
        FROM tabPapelariaModelos
        WHERE ID = %(id)s AND Ativo = 1
        LIMIT 1
        """,
        {"id": modelo_id},
    )
    if not rows:
        return None
    return _row_to_modelo(rows[0], include_campos=False)


def update_modelo_nome_exibicao(
    modelo_id: int,
    nome_exibicao: Optional[str],
) -> dict[str, Any]:
    """Salva ou limpa o nome amigável do modelo (NULL = nome automático)."""
    ensure_papelaria_modelos_table()
    if not _table_has_column("NomeExibicao"):
        raise RuntimeError("Coluna NomeExibicao não disponível no banco.")

    nome = _as_str(nome_exibicao) or None
    if nome and len(nome) > 255:
        raise ValueError("Nome de exibição deve ter no máximo 255 caracteres.")

    existing = db.execute_query(
        "SELECT ID FROM tabPapelariaModelos WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET NomeExibicao = %(nome)s
        WHERE ID = %(id)s
        """,
        {"id": modelo_id, "nome": nome},
    )

    updated = get_modelo_admin_by_id(modelo_id)
    if not updated:
        raise LookupError("Modelo não encontrado após atualização.")
    return updated


def update_modelo_pasta_imposicao(
    modelo_id: int,
    pasta_imposicao: Optional[str],
) -> dict[str, Any]:
    """Salva ou limpa a pasta UNC do PDF de Imposição (NULL = Sefoc da OS)."""
    ensure_papelaria_modelos_table()
    if not _table_has_column("PastaImposicao"):
        raise RuntimeError("Coluna PastaImposicao não disponível no banco.")

    pasta = normalize_pasta_imposicao(pasta_imposicao)

    existing = db.execute_query(
        "SELECT ID FROM tabPapelariaModelos WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET PastaImposicao = %(pasta)s
        WHERE ID = %(id)s
        """,
        {"id": modelo_id, "pasta": pasta},
    )

    updated = get_modelo_admin_by_id(modelo_id)
    if not updated:
        raise LookupError("Modelo não encontrado após atualização.")
    return updated


PROVA_EMAIL_TEMPLATE_ROOT = (
    PROJECT_ROOT / "Modelos" / "papelaria" / "prova_email_templates"
)


def prova_email_template_relpath(modelo_id: int) -> str:
    return f"Modelos/papelaria/prova_email_templates/{int(modelo_id)}/template.pdf"


def resolve_prova_email_template_abs(rel_or_abs: str | None) -> Optional[str]:
    """Resolve caminho absoluto do PDF template; None se ausente/inexistente."""
    raw = (rel_or_abs or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = PROJECT_ROOT / raw.replace("\\", "/")
    if path.is_file():
        return str(path.resolve())
    return None


def save_prova_email_template_upload(
    modelo_id: int,
    *,
    filename: str,
    content: bytes,
) -> dict[str, Any]:
    """Grava PDF padrão de prova e-mail e persiste o caminho relativo no modelo."""
    ensure_papelaria_modelos_table()
    if not _table_has_column("ProvaEmailTemplatePdf"):
        raise RuntimeError("Coluna ProvaEmailTemplatePdf não disponível no banco.")
    if not content:
        raise ValueError("Arquivo vazio.")
    name = (filename or "").strip().lower()
    if not name.endswith(".pdf"):
        raise ValueError("O template de prova deve ser um arquivo PDF.")

    existing = db.execute_query(
        "SELECT ID FROM tabPapelariaModelos WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    rel = prova_email_template_relpath(modelo_id)
    dest = PROJECT_ROOT / rel.replace("\\", "/")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(content)

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET ProvaEmailTemplatePdf = %(path)s
        WHERE ID = %(id)s
        """,
        {"id": modelo_id, "path": rel},
    )
    updated = get_modelo_admin_by_id(modelo_id)
    if not updated:
        raise LookupError("Modelo não encontrado após upload.")
    return updated


def clear_prova_email_template(modelo_id: int) -> dict[str, Any]:
    """Remove o PDF padrão de prova e-mail do modelo."""
    ensure_papelaria_modelos_table()
    if not _table_has_column("ProvaEmailTemplatePdf"):
        raise RuntimeError("Coluna ProvaEmailTemplatePdf não disponível no banco.")

    existing = db.execute_query(
        "SELECT ID, ProvaEmailTemplatePdf FROM tabPapelariaModelos "
        "WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    rel = _as_str(existing[0].get("ProvaEmailTemplatePdf"))
    if rel:
        abs_path = resolve_prova_email_template_abs(rel)
        if abs_path:
            try:
                Path(abs_path).unlink(missing_ok=True)
            except OSError as exc:
                logger.warning("Falha ao apagar template prova e-mail %s: %s", abs_path, exc)

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET ProvaEmailTemplatePdf = NULL
        WHERE ID = %(id)s
        """,
        {"id": modelo_id},
    )
    updated = get_modelo_admin_by_id(modelo_id)
    if not updated:
        raise LookupError("Modelo não encontrado após limpeza.")
    return updated


def update_modelo_mockup_config(
    modelo_id: int,
    mockup_config_json: Any,
) -> dict[str, Any]:
    """Salva ou limpa MockupConfigJson do modelo."""
    ensure_papelaria_modelos_table()
    if not _table_has_column("MockupConfigJson"):
        raise RuntimeError("Coluna MockupConfigJson não disponível no banco.")

    from services import papelaria_mockup_config_service as mockup_svc

    normalized = mockup_svc.normalize_mockup_config_json(mockup_config_json)

    existing = db.execute_query(
        "SELECT ID FROM tabPapelariaModelos WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET MockupConfigJson = %(cfg)s
        WHERE ID = %(id)s
        """,
        {"id": modelo_id, "cfg": normalized},
    )

    updated = get_modelo_admin_by_id(modelo_id)
    if not updated:
        raise LookupError("Modelo não encontrado após atualização.")
    return updated


def validate_modelo_mockup_config(mockup_config_json: Any) -> dict[str, Any]:
    from services import papelaria_mockup_config_service as mockup_svc

    parsed = mockup_svc.parse_mockup_config_json(mockup_config_json)
    if parsed is None:
        return {"valid": True, "message": "Configuração vazia (usará preset automático)."}
    mockup_svc.validate_mockup_config_payload(parsed)
    return {"valid": True, "message": "Configuração válida."}


def update_modelo_imposicao_config(
    modelo_id: int,
    imposicao_config_json: Any,
) -> dict[str, Any]:
    """Salva ou limpa override de imposição do modelo ({digital, offset} ou legado)."""
    ensure_papelaria_modelos_table()
    if not _table_has_column("ImposicaoConfigJson"):
        raise RuntimeError("Coluna ImposicaoConfigJson não disponível no banco.")

    from services import papelaria_produto_imposicao_service as produto_imp_svc

    normalized = produto_imp_svc.normalize_modelo_variants_json(imposicao_config_json)

    existing = db.execute_query(
        "SELECT ID FROM tabPapelariaModelos WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET ImposicaoConfigJson = %(cfg)s
        WHERE ID = %(id)s
        """,
        {"id": modelo_id, "cfg": normalized},
    )

    updated = get_modelo_admin_by_id(modelo_id)
    if not updated:
        raise LookupError("Modelo não encontrado após atualização.")
    return updated


def validate_modelo_imposicao_config(imposicao_config_json: Any) -> dict[str, Any]:
    from services import papelaria_produto_imposicao_service as produto_imp_svc

    if imposicao_config_json is None or imposicao_config_json == "":
        return {"valid": True, "message": "Configuração vazia (usa padrão do produto)."}
    parsed = produto_imp_svc.parse_modelo_variants_override(imposicao_config_json)
    if not parsed["digital"] and not parsed["offset"]:
        return {"valid": True, "message": "Configuração vazia (usa padrão do produto)."}
    return {"valid": True, "message": "Configuração válida."}


def update_modelo_preview_config(
    modelo_id: int,
    preview_config_json: Any,
) -> dict[str, Any]:
    """Salva ou limpa PreviewConfigJson do modelo (prévia em tempo real DEV)."""
    ensure_papelaria_modelos_table()
    if not _table_has_column("PreviewConfigJson"):
        raise RuntimeError("Coluna PreviewConfigJson não disponível no banco.")

    from services import papelaria_live_preview_service as preview_svc

    normalized = preview_svc.normalize_preview_config_json(preview_config_json)

    existing = db.execute_query(
        "SELECT ID FROM tabPapelariaModelos WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET PreviewConfigJson = %(cfg)s
        WHERE ID = %(id)s
        """,
        {"id": modelo_id, "cfg": normalized},
    )

    updated = get_modelo_admin_by_id(modelo_id)
    if not updated:
        raise LookupError("Modelo não encontrado após atualização.")
    return updated


def delete_modelo_admin(modelo_id: int) -> None:
    """Desativa modelo (soft delete — não aparece mais na lista nem na Papelaria)."""
    ensure_papelaria_modelos_table()
    existing = db.execute_query(
        "SELECT ID FROM tabPapelariaModelos WHERE ID = %(id)s AND Ativo = 1 LIMIT 1",
        {"id": modelo_id},
    )
    if not existing:
        raise LookupError("Modelo não encontrado.")

    db.execute_query(
        """
        UPDATE tabPapelariaModelos
        SET Ativo = 0
        WHERE ID = %(id)s
        """,
        {"id": modelo_id},
    )


def validate_modelo_preview_config(preview_config_json: Any) -> dict[str, Any]:
    from services import papelaria_live_preview_service as preview_svc

    parsed = preview_svc.parse_preview_config_json(preview_config_json)
    if parsed is None:
        return {"valid": True, "message": "Configuração vazia (sem prévia em tempo real)."}
    preview_svc.validate_preview_config_payload(parsed)
    return {"valid": True, "message": "Configuração de prévia válida."}


def _attach_preview_faces(modelo: dict[str, Any]) -> dict[str, Any]:
    preview_json = modelo.get("preview_config_json")
    if not preview_json:
        modelo["preview_faces"] = []
        return modelo
    from services import papelaria_live_preview_service as preview_svc

    try:
        parsed = preview_svc.parse_preview_config_json(preview_json)
        from config_manager import config_manager

        api_prefix = f"{config_manager.get_api_path_prefix()}/papelaria"
        modelo["preview_faces"] = preview_svc.list_preview_faces_public(
            int(modelo["id"]),
            parsed,
            api_prefix=api_prefix,
        )
    except Exception:
        modelo["preview_faces"] = []
    return modelo


def get_modelo_with_preview(modelo_id: int) -> Optional[dict[str, Any]]:
    modelo = get_modelo_by_id(modelo_id)
    if not modelo:
        return None
    return _attach_preview_faces(modelo)


def build_campos_formulario(
    variaveis: list[str],
    labels: Optional[dict[str, str]] = None,
) -> list[dict[str, Any]]:
    from services.papelaria_variaveis_service import mapa as mapa_variaveis

    cadastro = mapa_variaveis()
    label_map = labels or {}
    if cadastro:
        # Ordem do cadastro universal; variáveis fora dele ficam no fim.
        ordem = {k: i for i, k in enumerate(cadastro)}
        ordenadas = sorted(
            dict.fromkeys(v for v in variaveis if v not in VARIAVEIS_DERIVADAS),
            key=lambda v: (ordem.get(v, 10_000), v),
        )
    else:
        ordenadas = _order_variaveis_list(variaveis)

    fields: list[dict[str, Any]] = []
    for var in ordenadas:
        if var in VARIAVEIS_DERIVADAS:
            continue
        cfg = cadastro.get(var)
        if cfg:
            # Cadastro universal (Configurações → Variáveis) manda no rótulo e no tipo.
            field_type = cfg["tipo"]
            label = cfg["rotulo"]
            required = bool(cfg["obrigatorio"])
        else:
            field_type = "email" if var == "email" else "text"
            if var in ("contato_assessor", "funcao_assessor"):
                field_type = "textarea"
            label = label_map.get(var) or ROTULOS_VARIAVEIS.get(var, var.replace("_", " "))
            required = var in ("nome_deputado", "genero", "partido", "uf", "gabinete")
        fields.append(
            {
                "key": var,
                "label": label,
                "type": field_type,
                "required": required,
                "rows": 3 if field_type == "textarea" else None,
            }
        )
    return fields


def build_previa_textual(campos: dict[str, str], dados: dict[str, str]) -> dict[str, str]:
    previa: dict[str, str] = {}
    for nome_campo, texto_modelo in campos.items():
        fv = dividir_frente_verso(texto_modelo)
        if fv:
            previa[nome_campo] = (
                f"[Frente]\n{substituir_variaveis(fv[1], dados)}\n\n"
                f"[Verso]\n{substituir_variaveis(fv[2], dados)}"
            )
        else:
            previa[nome_campo] = substituir_variaveis(texto_modelo, dados) or ""
    return previa


# ---------------------------------------------------------------------------
# Matching OS → modelos
# ---------------------------------------------------------------------------


def _normalizar_cores_os(cores: str) -> str:
    c = (cores or "").strip().lower()
    if "relev" in c or "relevo" in c:
        return "relev seco"
    if "ingl" in c or "port" in c:
        return "port/inglês"
    if "poli" in c or "cor" in c:
        return "policromia"
    return c


def is_relevo_seco_cores(cores: str | None) -> bool:
    """True quando a variante de cores indica relevo seco."""
    return _normalizar_cores_os(cores or "") == "relev seco"


def _normalizar_frente_verso_os(fv: str) -> str:
    """
    Canonicaliza Frente/Verso da OS para matching com modelos.
    tabDetalhesServico.FrenteVerso é boolean (0/1) no MySQL — não texto livre.
    """
    v = (fv or "").strip().lower()
    if not v:
        return ""

    if v in ("1", "true", "yes", "sim", "s", "on"):
        return "frente e verso"
    if v in ("0", "false", "no", "nao", "não", "n", "off"):
        return "somente frente"

    if (
        "frente e verso" in v
        or "frente/verso" in v
        or "f/v" in v
        or re.search(r"\bfv\b", v)
    ):
        return "frente e verso"
    if "somente frente" in v or "só frente" in v or "so frente" in v:
        return "somente frente"
    if v == "frente":
        return "somente frente"
    return ""


def _rotulo_frente_verso_os(fv: Any) -> str:
    """Rótulo legível para exibição na UI."""
    norm = _normalizar_frente_verso_os(_as_str(fv))
    if norm == "frente e verso":
        return "Frente e Verso"
    if norm == "somente frente":
        return "Somente Frente"
    raw = _as_str(fv)
    return raw if raw else ""


def match_modelos_para_os(
    produto_os: str,
    cores_os: str = "",
    frente_verso_os: str = "",
    modelos: Optional[list[dict[str, Any]]] = None,
) -> tuple[list[dict[str, Any]], list[str], Optional[int]]:
    produto_os = _as_str(produto_os)
    cores_os = _as_str(cores_os)
    frente_verso_os = _as_str(frente_verso_os)
    warnings: list[str] = []
    todos = modelos if modelos is not None else list_modelos()
    if not todos:
        warnings.append("Nenhum modelo Corel cadastrado. Importe a planilha de modelos.")
        return [], warnings, None

    # Frente removida (modelo antigo de 2 páginas): não é mais opção de card.
    todos = [m for m in todos if not m.get("ocultar_frente")]
    prod_norm = normalizar_texto_produto(produto_os)
    if not prod_norm:
        warnings.append("Produto da OS não identificado.")
        return [], warnings, None

    exatos = [m for m in todos if normalizar_texto_produto(m["produto"]) == prod_norm]
    candidatos = exatos

    if not candidatos:
        parciais = [
            m
            for m in todos
            if prod_norm in normalizar_texto_produto(m["produto"])
            or normalizar_texto_produto(m["produto"]) in prod_norm
        ]
        if len(parciais) == 1:
            candidatos = parciais
            warnings.append(
                f"Correspondência parcial de produto: '{parciais[0]['produto']}' para OS '{produto_os}'."
            )
        elif len(parciais) > 1:
            candidatos = parciais
            warnings.append(
                f"Múltiplas correspondências parciais para '{produto_os}'. Selecione o modelo manualmente."
            )
        else:
            warnings.append(f"Nenhum modelo encontrado para o produto '{produto_os}'.")
            return [], warnings, None

    cores_norm = _normalizar_cores_os(cores_os)
    fv_norm = _normalizar_frente_verso_os(frente_verso_os)

    filtrados = candidatos
    if cores_os.strip():
        por_cores = [
            m for m in candidatos if _normalizar_cores_os(m["cores"]) == cores_norm
        ]
        if por_cores:
            filtrados = por_cores
        else:
            warnings.append(
                f"Cores da OS ('{cores_os}') não batem com modelos; exibindo todas as variações do produto."
            )

    if fv_norm:
        por_fv = [
            m
            for m in filtrados
            if _normalizar_frente_verso_os(m["frente_versao"]) == fv_norm
        ]
        if not por_fv and fv_norm == "frente e verso":
            # Frentes e versos cadastrados separadamente: lista as frentes; o
            # verso é escolhido na composição (modo Prova PDF).
            por_fv = [
                m
                for m in filtrados
                if _normalizar_frente_verso_os(m["frente_versao"]) == "somente frente"
                and any(
                    "verso" in str(o.get("frente_versao") or "").lower()
                    and "frente" not in str(o.get("frente_versao") or "").lower()
                    for o in filtrados
                )
            ]
        if por_fv:
            filtrados = por_fv
        else:
            warnings.append(
                f"Frente/Verso da OS ('{_rotulo_frente_verso_os(frente_verso_os)}') "
                f"não bate com modelos; exibindo demais variações do produto."
            )

    auto_id: Optional[int] = None
    if len(filtrados) == 1:
        auto_id = filtrados[0]["id"]
    elif len(filtrados) > 1:
        warnings.append(
            f"{len(filtrados)} modelos compatíveis. Selecione cores/variação desejada."
        )

    return filtrados, warnings, auto_id


# ---------------------------------------------------------------------------
# Contexto OS + prefill Corel
# ---------------------------------------------------------------------------


def _parse_partido_uf(sigla: str, titulo: str) -> tuple[str, str]:
    raw = (sigla or "").strip()
    if not raw and titulo and "/" in titulo:
        raw = titulo.strip()
    if "/" in raw:
        partes = raw.split("/", 1)
        return partes[0].strip(), partes[1].strip().upper()
    return raw, ""


def build_prefill_corel(
    ano: int,
    nro: int,
    *,
    row: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    if row is None:
        rows = db.execute_query(
            """
            SELECT p.NomeUsuario, p.Titular, p.SiglaOrgao, p.GabSalaUsuario,
                   p.RamalUsuario, p.Localizacao, p.Andar,
                   d.Titulo, d.TipoPublicacaoLink, d.Cores, d.CoresDescricao,
                   d.FrenteVerso
            FROM tabProtocolos p
            LEFT JOIN tabDetalhesServico d
              ON p.NroProtocolo = d.NroProtocoloLinkDet
             AND p.AnoProtocolo = d.AnoProtocoloLinkDet
            WHERE p.NroProtocolo = %(nro)s AND p.AnoProtocolo = %(ano)s
            """,
            {"nro": nro, "ano": ano},
        )
        if not rows:
            return {}
        row = rows[0]

    nome = _as_str(row.get("Titular") or row.get("NomeUsuario"))
    partido, uf = _parse_partido_uf(
        _as_str(row.get("SiglaOrgao")),
        _as_str(row.get("Titulo")),
    )

    gab_raw = _as_str(row.get("GabSalaUsuario"))
    gabinete = normalizar_gabinete(gab_raw) if gab_raw else ""

    anexo = "IV"
    if gab_raw and re.search(r"anexo\s*iv\b", gab_raw, re.I):
        anexo = "IV"

    email = ""
    if nome:
        slug = re.sub(r"[^a-z0-9]", "", nome.split()[0].lower()) if nome.split() else ""
        if slug:
            email = f"dep.{slug}@camara.leg.br"

    dados: dict[str, str] = {
        "nome_deputado": nome,
        "genero": "",
        "partido": partido,
        "uf": uf.upper() if uf else "",
        "anexo": anexo,
        "gabinete": gabinete,
        "email": email,
        "nome_assessor": "",
        "contato_assessor": "",
        "funcao_assessor": "",
    }

    if nome and len(nome) >= 3:
        try:
            from services.deputados_camara_service import (
                aplicar_deputado_em_campos_corel,
                buscar_deputado_por_nome,
            )

            # Prefill do contexto não pode esperar a API Câmara (timeout 12s).
            dep = buscar_deputado_por_nome(nome, local_only=True)
            if dep:
                dados = aplicar_deputado_em_campos_corel(dados, dep)
        except Exception as exc:
            logger.warning("Prefill deputado (Corel) via cache local falhou: %s", exc)

    if not (dados.get("genero") or "").strip():
        dados["genero"] = "Deputado Federal"

    return dados


def is_papelaria_os_by_product(
    ano: int,
    nro: int,
    *,
    produto: Optional[str] = None,
    modelos: Optional[list[dict[str, Any]]] = None,
) -> bool:
    if produto is None:
        rows = db.execute_query(
            """
            SELECT d.TipoPublicacaoLink
            FROM tabProtocolos p
            LEFT JOIN tabDetalhesServico d
              ON p.NroProtocolo = d.NroProtocoloLinkDet
             AND p.AnoProtocolo = d.AnoProtocoloLinkDet
            WHERE p.NroProtocolo = %(nro)s AND p.AnoProtocolo = %(ano)s
            """,
            {"nro": nro, "ano": ano},
        )
        if not rows:
            return False
        produto = _as_str(rows[0].get("TipoPublicacaoLink"))
    else:
        produto = _as_str(produto)

    if not produto:
        return False

    prod_norm = normalizar_texto_produto(produto)
    if not prod_norm:
        return False

    todos = modelos if modelos is not None else list_modelos()
    return any(normalizar_texto_produto(m["produto"]) == prod_norm for m in todos)


def _job_ultima_prova(
    ano: int,
    nro: int,
    *,
    job_id: Optional[int] = None,
    exigir_pdf: bool = True,
) -> Optional[dict[str, Any]]:
    """
    Job da última prova relevante: o indicado por ``job_id`` (ex.: alteração
    do cliente) ou o último create concluído com PDF da OS.
    """
    try:
        from services.papelaria_jobs_service import (
            STATUS_COMPLETED,
            TIPO_JOB_CREATE,
            get_job,
            list_jobs_for_os,
        )

        if job_id:
            try:
                job = get_job(int(job_id))
            except Exception:
                job = None
            if job:
                return job

        from services.papelaria_jobs_service import job_somente_corel

        for job in list_jobs_for_os(ano, nro, limit=20):
            if (job.get("tipo_job") or "") != TIPO_JOB_CREATE:
                continue
            if job_somente_corel(job):
                continue  # «Gerar Corel» não é prova.
            if job.get("status") in ("failed", "cancelled"):
                continue
            if exigir_pdf:
                if not (
                    job.get("tem_arquivo_pdf") or job.get("status") == STATUS_COMPLETED
                ):
                    continue
            return job
    except Exception as exc:
        logger.warning("Última prova da SP %s/%s indisponível: %s", nro, ano, exc)
    return None


_INTERNOS_EXTRAS_KEYS = ("__campos_extras", "__campos_estilo")
_INTERNOS_ALTERACAO_KEYS = (
    "__textos",
    "__redes",
    "__redes_estilo",
    "__campos_extras",
    "__campos_estilo",
)


# Última prova: tudo o que o operador ajustou volta na próxima (textos da
# prévia, redes, extras, exclusões e se a prova saiu da repetição da SP).
_INTERNOS_ULTIMA_PROVA_KEYS = _INTERNOS_ALTERACAO_KEYS + ("__exclusoes", "__repeticao")


def _valores_formulario_do_job(dados: dict[str, Any]) -> dict[str, str]:
    """Campos do formulário gravados no job (sem chaves internas nem metadados da prova)."""
    return {
        str(k): v
        for k, v in (dados or {}).items()
        if isinstance(v, str) and not str(k).startswith("__") and not str(k).startswith("prova_")
    }


def _internos_de_dados(
    dados: dict[str, Any],
    *,
    chaves: tuple[str, ...] = _INTERNOS_ALTERACAO_KEYS,
) -> Optional[dict[str, str]]:
    """Filtra chaves internas não vazias de ``dados`` do job."""
    out: dict[str, str] = {}
    for k in chaves:
        v = str((dados or {}).get(k) or "").strip()
        if v:
            out[k] = v
    return out or None


def _ultima_prova_resumo(job: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """``modelo_id`` + composição do job para restaurar a seleção na UI."""
    if not job:
        return None
    try:
        mid = int(job.get("modelo_id") or 0)
    except (TypeError, ValueError):
        mid = 0
    if mid <= 0:
        return None
    from services.papelaria_faces_service import composicao_do_job

    dados = job.get("dados") if isinstance(job.get("dados"), dict) else {}
    return {
        "job_id": int(job.get("id") or 0) or None,
        "modelo_id": mid,
        "composicao": composicao_do_job(job),
        "internos": _internos_de_dados(dados, chaves=_INTERNOS_ULTIMA_PROVA_KEYS),
    }


def _campos_produto_da_ultima_prova(
    ano: int, nro: int
) -> tuple[Optional[dict[str, Any]], dict[str, str]]:
    """Campos do produto real da última prova criada (e seus valores)."""
    try:
        from services.papelaria_campos_produto import carregar_de_dados

        job = _job_ultima_prova(ano, nro, exigir_pdf=False)
        if not job:
            return None, {}
        dados = job.get("dados") if isinstance(job.get("dados"), dict) else {}
        produto = carregar_de_dados(dados)
        if not produto:
            return None, {}
        valores = {
            c["key"]: str(dados.get(c["key"]) or "")
            for c in produto.get("campos") or []
        }
        return produto, valores
    except Exception as exc:
        logger.warning("Campos do produto da SP %s/%s indisponíveis: %s", nro, ano, exc)
    return None, {}


def _json_dict(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    try:
        val = json.loads(raw) if isinstance(raw, str) and raw.strip() else {}
    except (TypeError, ValueError):
        return {}
    return val if isinstance(val, dict) else {}


def _textos_alterados_cliente(
    campos_alt: dict[str, Any],
    job_dados: dict[str, str],
    modelo_id: Any,
) -> list[dict[str, str]]:
    """
    Textos que o cliente editou na prévia do portal (``__textos``): marcador,
    texto antes (edição anterior ou o que o template gerava) e depois.
    """
    novos = _json_dict(campos_alt.get("__textos"))
    if not novos:
        return []
    anteriores = _json_dict(job_dados.get("__textos"))
    out: list[dict[str, str]] = []
    for chave, depois in novos.items():
        depois_s = str(depois or "").strip()
        antes = str(anteriores.get(chave) or "").strip()
        partes = str(chave).split(":", 2)
        marcador = partes[2] if len(partes) == 3 else str(chave)
        if not antes and len(partes) == 3:
            antes = _texto_padrao_do_campo(partes[0], partes[1], marcador, job_dados, modelo_id)
        if antes == depois_s:
            continue
        out.append({"chave": str(chave), "marcador": marcador, "antes": antes, "depois": depois_s})
    return out


def _texto_padrao_do_campo(
    modelo_txt: str, pagina_txt: str, marcador: str, job_dados: dict[str, str], modelo_id: Any
) -> str:
    """Texto que o campo do PDF gerava antes da edição (template + dados do job)."""
    try:
        from services import papelaria_prova_pdf_service as pdf_svc

        mid = int(modelo_txt or modelo_id or 0)
        pagina = int(pagina_txt or 0)
        for campo in pdf_svc.carregar_config(mid).get("campos") or []:
            if campo.get("marcador") != marcador:
                continue
            if campo.get("pagina") and int(campo["pagina"]) != pagina:
                continue
            dados = {k: v for k, v in job_dados.items() if not str(k).startswith("__")}
            texto, _ranges = pdf_svc._texto_do_campo(str(campo.get("template") or ""), dados)
            return texto.strip()
    except Exception as exc:  # noqa: BLE001 — só deixa o «antes» em branco
        logger.debug("Texto padrão do campo %s indisponível: %s", marcador, exc)
    return ""


def _redes_alteradas_cliente(
    campos_alt: dict[str, Any], job_dados: dict[str, str]
) -> list[dict[str, str]]:
    """Redes sociais incluídas, alteradas ou retiradas pelo cliente (``__redes``)."""
    if "__redes" not in campos_alt:
        return []

    def _lista(raw: Any) -> dict[str, str]:
        try:
            val = json.loads(raw) if isinstance(raw, str) and raw.strip() else raw
        except (TypeError, ValueError):
            return {}
        if not isinstance(val, list):
            return {}
        return {
            str(i.get("chave") or "").strip().lower(): str(i.get("valor") or "").strip()
            for i in val
            if isinstance(i, dict) and i.get("chave")
        }

    novas = _lista(campos_alt.get("__redes"))
    antigas = _lista(job_dados.get("__redes"))
    try:
        from services import papelaria_redes_service as redes_svc

        nomes = {str(r.get("chave")): str(r.get("nome") or r.get("chave")) for r in redes_svc.listar()}
    except Exception:  # noqa: BLE001
        nomes = {}
    out: list[dict[str, str]] = []
    for chave in [*novas.keys(), *[c for c in antigas if c not in novas]]:
        antes = antigas.get(chave, "")
        depois = novas.get(chave, "")
        if antes == depois:
            continue
        out.append({"chave": chave, "rede": nomes.get(chave, chave), "antes": antes, "depois": depois})
    return out


def _dados_do_job(job_id: Any) -> Optional[dict[str, Any]]:
    """Job pelo id (``None`` quando não há ou falha a leitura)."""
    try:
        jid = int(job_id or 0)
    except (TypeError, ValueError):
        return None
    if jid <= 0:
        return None
    try:
        from services.papelaria_jobs_service import get_job

        return get_job(jid)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Falha ao carregar job %s da alteração do cliente: %s", jid, exc)
        return None


def resumir_rodada_cliente(
    campos_alt: dict[str, Any],
    job_dados: dict[str, str],
    modelo_id: Any,
) -> dict[str, list[dict[str, str]]]:
    """
    O que o cliente mudou numa rodada, comparado com a prova que ele recebeu:
    campos do formulário, textos editados na prévia e redes sociais.
    """
    campos: list[dict[str, str]] = []
    for key, depois in (campos_alt or {}).items():
        if str(key).startswith("__"):
            continue  # textos / redes / composição: listas próprias
        antes = str(job_dados.get(str(key), "") or "").strip()
        depois_s = str(depois or "").strip()
        if antes != depois_s:
            campos.append({"key": str(key), "antes": antes, "depois": depois_s})
    return {
        "campos": campos,
        "textos": _textos_alterados_cliente(campos_alt or {}, job_dados, modelo_id),
        "redes": _redes_alteradas_cliente(campos_alt or {}, job_dados),
    }


def acumular_alteracoes_cliente(rodadas: list[dict[str, Any]]) -> dict[str, Any]:
    """
    Soma as rodadas de alteração desde a última aprovação (da mais antiga para
    a mais nova). Por item: ``antes`` é o valor original (antes do primeiro
    pedido), ``depois`` o último pedido e ``versao`` a prova em que foi pedido.
    Itens que o cliente voltou ao original saem da lista.
    """
    acum: dict[str, dict[tuple[str, str], dict[str, str]]] = {"campos": {}, "textos": {}, "redes": {}}
    chave_de = {"campos": "key", "textos": "chave", "redes": "chave"}
    resumo_rodadas: list[dict[str, Any]] = []
    jobs: dict[Any, dict[str, str]] = {}
    for rodada in rodadas:
        job_id = rodada.get("job_id")
        if job_id not in jobs:
            job = _dados_do_job(job_id)
            dados = job.get("dados") if job and isinstance(job.get("dados"), dict) else {}
            jobs[job_id] = {str(k): str(v) for k, v in (dados or {}).items()}
        resumo = resumir_rodada_cliente(rodada.get("campos") or {}, jobs[job_id], rodada.get("modelo_id"))
        versao = str(rodada.get("versao") or "")
        for tipo, itens in resumo.items():
            for item in itens:
                k = (tipo, item[chave_de[tipo]])
                atual = acum[tipo].get(k)
                if atual is None:
                    acum[tipo][k] = {**item, "versao": versao}
                else:
                    atual.update({k2: v for k2, v in item.items() if k2 != "antes"})
                    atual["versao"] = versao
        if "__textos" in (rodada.get("campos") or {}):
            # Textos que o cliente tirou da prova que recebeu (ex.: viraram
            # valor de campo) saem da soma; os que a prova já não tinha ficam.
            mantidos = set(_json_dict(rodada["campos"]["__textos"]).keys())
            recebidos = set(_json_dict(jobs[job_id].get("__textos")).keys())
            for k in [k for k in acum["textos"] if k[1] in recebidos and k[1] not in mantidos]:
                del acum["textos"][k]
        resumo_rodadas.append(
            {
                "versao": versao,
                "observacao_cliente": rodada.get("observacao_cliente") or "",
                "campos_alterados": resumo["campos"],
                "textos_alterados": resumo["textos"],
                "redes_alteradas": resumo["redes"],
            }
        )
    out: dict[str, Any] = {
        tipo: [i for i in itens.values() if (i.get("antes") or "") != (i.get("depois") or "")]
        for tipo, itens in acum.items()
    }
    out["rodadas"] = resumo_rodadas
    return out


def aplicar_alteracoes_acumuladas(
    dados: dict[str, str],
    acumulado: dict[str, Any],
    *,
    ultima_rodada: Optional[dict[str, Any]] = None,
) -> dict[str, str]:
    """
    Dados da prova base com tudo o que o cliente pediu. ``ultima_rodada`` (só
    enquanto a nova prova não foi gerada) entra inteira por cima; das rodadas
    anteriores, só volta o que se perdeu (valor original ou vazio) — o que o
    operador ajustou depois fica como está.
    """
    out = dict(dados)
    if ultima_rodada:
        out.update({str(k): str(v) for k, v in ultima_rodada.items()})
    for campo in acumulado.get("campos") or []:
        atual = str(out.get(campo["key"], "") or "").strip()
        if not atual or atual == campo.get("antes", ""):
            out[campo["key"]] = campo["depois"]
    textos_acum = acumulado.get("textos") or []
    if textos_acum:
        textos = {str(k): str(v) for k, v in _json_dict(out.get("__textos")).items()}
        for texto in textos_acum:
            atual = textos.get(texto["chave"])
            if atual is None or atual.strip() == (texto.get("antes") or "").strip():
                textos[texto["chave"]] = texto["depois"]
        if textos:
            out["__textos"] = json.dumps(textos, ensure_ascii=False)
    return out


def _repeticao_da_sp(ano: int, nro: int, observ: str) -> Optional[dict[str, Any]]:
    try:
        from services import papelaria_repeticao_service as rep_svc

        info = rep_svc.detectar_repeticao(observ)
        base = rep_svc.resumo_base(ano, nro)
        if base and base.get("propria"):
            info = None
        if not info and not base:
            # Prova da própria OS no padrão antigo (A4): a base editável é
            # montada a partir dela para a alteração.
            antiga = rep_svc.prova_antiga_da_os(ano, nro)
            if not antiga:
                return None
            return {
                "origem_nro": nro,
                "origem_ano": ano,
                "rotulo": f"{nro:04d}/{ano % 100:02d}",
                "base": None,
                "propria": True,
                "prova_antiga": antiga["arquivo"],
            }
        if base and base.get("propria"):
            return {
                "origem_nro": nro,
                "origem_ano": ano,
                "rotulo": f"{nro:04d}/{ano % 100:02d}",
                "base": base,
                "propria": True,
            }
        return {**(info or {"origem_nro": None, "origem_ano": None, "rotulo": None}), "base": base}
    except Exception as exc:  # noqa: BLE001
        logger.warning("Papelaria: repetição da SP %s/%s indisponível: %s", nro, ano, exc)
        return None


def _estado_da_sp(ano: int, nro: int) -> dict[str, Any]:
    try:
        from services.papelaria_sp_status_service import estado_da_sp

        return estado_da_sp(ano, nro)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Papelaria: estado da SP %s/%s indisponível: %s", nro, ano, exc)
        return {"andamento": None, "prova_status": None}


def build_os_context(ano: int, nro: int) -> dict[str, Any]:
    rows = db.execute_query(
        """
        SELECT p.NroProtocolo, p.AnoProtocolo, p.NomeUsuario, p.Titular,
               p.SiglaOrgao, p.GabSalaUsuario, p.RamalUsuario,
               d.Titulo, d.TipoPublicacaoLink, d.Cores, d.CoresDescricao, d.FrenteVerso,
               d.Observ
        FROM tabProtocolos p
        LEFT JOIN tabDetalhesServico d
          ON p.NroProtocolo = d.NroProtocoloLinkDet
         AND p.AnoProtocolo = d.AnoProtocoloLinkDet
        WHERE p.NroProtocolo = %(nro)s AND p.AnoProtocolo = %(ano)s
        """,
        {"nro": nro, "ano": ano},
    )
    if not rows:
        raise LookupError("OS não encontrada.")

    row = rows[0]
    produto = _as_str(row.get("TipoPublicacaoLink"))
    cores = _as_str(row.get("CoresDescricao") or row.get("Cores"))
    frente_verso = _as_str(row.get("FrenteVerso"))

    todos_modelos = list_modelos()
    if nro < 5000 and not is_papelaria_os_by_product(
        ano, nro, produto=produto, modelos=todos_modelos
    ):
        raise ValueError(
            "OS de papelaria deve ter número >= 5000 ou possuir produto de papelaria configurado."
        )

    prefill = build_prefill_corel(ano, nro, row=row)
    # Correções do operador no cadastro do cliente vencem a OS e a Câmara
    # (antes das fontes, para as derivadas usarem o valor corrigido).
    from services import papelaria_cliente_cadastro_service as cadastro_svc

    cadastro_cliente = cadastro_svc.carregar(cadastro_svc.chave_cliente(row))
    prefill = {**prefill, **cadastro_cliente}
    # Variáveis universais: cada uma recebe o valor da fonte configurada.
    from services import papelaria_variaveis_service as variaveis_svc

    fontes_os: dict[str, str] = {}
    try:
        fontes_os = variaveis_svc.calcular_fontes(ano=ano, nro=nro, row=row, dados=prefill)
        prefill = variaveis_svc.aplicar_no_prefill(prefill, fontes_os)
    except Exception as exc:
        logger.warning("Preenchimento por variáveis falhou (%s/%s): %s", nro, ano, exc)
    prefill = {**prefill, **cadastro_cliente}
    campos_produto, produto_valores = _campos_produto_da_ultima_prova(ano, nro)
    if produto_valores:
        prefill = {**prefill, **produto_valores}
    cliente_alteracao = None
    alt = None
    try:
        from services.proof_papelaria_service import (
            cliente_alteracao_ainda_pendente,
            load_cliente_alteracao_prova,
        )

        alt = load_cliente_alteracao_prova(ano, nro)
    except Exception as exc:
        logger.warning("Falha ao carregar alteração de prova do cliente: %s", exc)
        alt = None

    if alt:
        rodadas = alt.get("rodadas") or [alt]
        ultima = rodadas[-1]
        # Nova prova ainda não gerada: a base é a prova recusada, com o pedido
        # da última rodada por cima. Depois da nova prova, a base é ela (com o
        # que o operador ajustou) — as alterações do cliente seguem até aprovar.
        pendente = bool(cliente_alteracao_ainda_pendente(ano, nro, ultima))
        base_job = _dados_do_job(ultima.get("job_id")) if pendente else None
        if base_job is None and not pendente:
            base_job = _job_ultima_prova(ano, nro)
        if base_job is None:
            base_job = _dados_do_job(ultima.get("job_id"))
        job_dados_base: dict[str, str] = {}
        if base_job and isinstance(base_job.get("dados"), dict):
            job_dados_base = {str(k): str(v) for k, v in base_job["dados"].items()}

        acumulado = acumular_alteracoes_cliente(rodadas)
        dados_final = aplicar_alteracoes_acumuladas(
            job_dados_base,
            acumulado,
            ultima_rodada=(ultima.get("campos") or {}) if pendente else None,
        )
        prefill = {**prefill, **dados_final}
        # Valores do cliente que continuam no formulário (vencem o enriquecimento).
        campos_cliente = {
            c["key"]: c["depois"]
            for c in acumulado["campos"]
            if str(dados_final.get(c["key"], "")).strip() == c["depois"]
        }
        if pendente:
            campos_cliente.update(
                {k: v for k, v in (ultima.get("campos") or {}).items() if not str(k).startswith("__")}
            )

        obs_cli = (ultima.get("observacao_cliente") or "").strip()
        tem_algo = bool(obs_cli or acumulado["campos"] or acumulado["textos"] or acumulado["redes"])
        if tem_algo:
            base_job_id = base_job.get("id") if base_job else None
            base_modelo = base_job.get("modelo_id") if base_job else None
            cliente_alteracao = {
                "observacao": obs_cli,
                "versao": ultima.get("versao") or "",
                "modelo_id": ultima.get("modelo_id") if pendente else (base_modelo or ultima.get("modelo_id")),
                "job_id": ultima.get("job_id") if pendente else (base_job_id or ultima.get("job_id")),
                # True enquanto a nova prova não foi gerada (pedido em aberto).
                "pendente": pendente,
                "campos": campos_cliente or None,
                # Alterações de todas as rodadas desde a última aprovação.
                "campos_alterados": acumulado["campos"] or None,
                "textos_alterados": acumulado["textos"] or None,
                "redes_alteradas": acumulado["redes"] or None,
                "rodadas": [
                    {
                        "versao": r.get("versao") or "",
                        "observacao": r.get("observacao_cliente") or "",
                        "campos_alterados": r.get("campos_alterados") or [],
                        "textos_alterados": r.get("textos_alterados") or [],
                        "redes_alteradas": r.get("redes_alteradas") or [],
                    }
                    for r in acumulado["rodadas"]
                ],
                # Textos/redes/extras da prova com tudo o que o cliente pediu:
                # a prévia da Papelaria abre igual ao pedido.
                "internos": _internos_de_dados(dados_final, chaves=_INTERNOS_ALTERACAO_KEYS),
            }

    if not alt:
        # Sem pedido do cliente: o formulário volta como foi na última prova
        # (o que o operador corrigiu vence os dados da OS).
        job_anterior = _job_ultima_prova(ano, nro)
        if job_anterior and isinstance(job_anterior.get("dados"), dict):
            prefill = {**prefill, **_valores_formulario_do_job(job_anterior["dados"])}

    modelos, warnings, auto_id = match_modelos_para_os(
        produto, cores, frente_verso, todos_modelos
    )

    # Job da alteração pendente ou da última prova (modelo + composição).
    job_prova_id: Optional[int] = None
    if cliente_alteracao and cliente_alteracao.get("job_id"):
        try:
            job_prova_id = int(cliente_alteracao["job_id"])
        except (TypeError, ValueError):
            job_prova_id = None
    job_prova = _job_ultima_prova(ano, nro, job_id=job_prova_id)
    ultima_prova = _ultima_prova_resumo(job_prova)

    # Prioridade: alt pendente → última prova → match único / padrao_frente.
    resolved_from_prova: Optional[int] = None
    if cliente_alteracao:
        try:
            alt_modelo_id = int(cliente_alteracao.get("modelo_id") or 0)
        except (TypeError, ValueError):
            alt_modelo_id = 0
        if alt_modelo_id and any(m.get("id") == alt_modelo_id for m in modelos):
            resolved_from_prova = alt_modelo_id
    if resolved_from_prova is None and ultima_prova and ultima_prova.get("modelo_id"):
        mid = int(ultima_prova["modelo_id"])
        if any(m.get("id") == mid for m in modelos):
            resolved_from_prova = mid
    if resolved_from_prova is not None:
        auto_id = resolved_from_prova

    from services.papelaria_prova_modo import filtrar_modelos_para_modo, get_modo

    modelos, avisos_modo = filtrar_modelos_para_modo(modelos)
    warnings.extend(avisos_modo)
    if not any(m.get("id") == auto_id for m in modelos):
        auto_id = None
        if resolved_from_prova is not None and any(
            m.get("id") == resolved_from_prova for m in modelos
        ):
            auto_id = resolved_from_prova
        elif len(modelos) == 1:
            auto_id = modelos[0]["id"]
    if auto_id is None:
        # Sem prova anterior: o modelo marcado como frente padrão já vem selecionado.
        padroes = [m for m in modelos if m.get("padrao_frente")]
        if len(padroes) == 1:
            auto_id = padroes[0]["id"]

    auto_model: Optional[dict[str, Any]] = None
    if auto_id:
        try:
            auto_model = get_modelo_by_id(int(auto_id))
        except Exception as exc:
            logger.warning(
                "Falha ao embutir detalhe do modelo auto-selecionado %s: %s",
                auto_id,
                exc,
            )
            auto_model = None

    partido, uf = _parse_partido_uf(
        _as_str(row.get("SiglaOrgao")),
        _as_str(row.get("Titulo")),
    )

    # Chaves internas (__campos_produto, __exclusoes…) não são campos do formulário.
    prefill = {k: v for k, v in prefill.items() if not str(k).startswith("__")}

    return {
        "campos_produto": campos_produto,
        "os": {
            "nro": nro,
            "ano": ano,
            "produto": produto,
            "titulo": _as_str(row.get("Titulo")),
            "solicitante": _as_str(row.get("NomeUsuario")),
            "titular": _as_str(row.get("Titular")),
            "partido": partido,
            "uf": uf,
            "gabinete": _as_str(row.get("GabSalaUsuario")),
            "cores": cores,
            "frente_verso": _rotulo_frente_verso_os(frente_verso),
            "observ": _as_str(row.get("Observ")),
        },
        "prefill": prefill,
        # O front reaplica por cima do enriquecimento da Câmara.
        # Só o que a SP não mudou depois (última prova, pedido do cliente).
        "cadastro_cliente": {k: v for k, v in cadastro_cliente.items() if prefill.get(k) == v},
        "modelos": modelos,
        "autoSelectedModelId": auto_id,
        "autoSelectedModel": auto_model,
        "warnings": warnings,
        "cliente_alteracao": cliente_alteracao,
        "ultima_prova": ultima_prova,
        "prova_modo": get_modo(),
        "prova_pdf_modelos": _prova_pdf_modelos(modelos),
        # Situação atual e fase da prova (aprovada pelo cliente, pendente…):
        # decidem a visualização inicial e os badges da prova.
        **_estado_da_sp(ano, nro),
        # «Repetição da OS 1234/25» na observação → botão «Replicar SP».
        "repeticao": _repeticao_da_sp(ano, nro, _as_str(row.get("Observ"))),
        # Variável → fonte (o front reaplica após enriquecer com a Câmara).
        "variaveis_fonte": {
            v["chave"]: v["fonte"] for v in variaveis_svc.mapa().values() if v.get("fonte")
        },
    }
