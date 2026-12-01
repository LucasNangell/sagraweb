"""Cadastro de solicitantes (usuários de RS) — Deputados, Órgãos e Mesa.

Espelha o formulário ``formUsuariosRS`` do Access (``formUsuariosAfastamento`` e
``formUsuariosDepsDesativar`` incluídos). As tabelas ficam no MDB **OS AntigaCore**:

  tabDeputados(CodDep T10, NomeDep T51, CodigoRequisic T10, NroGab T5, Andar T7, Ramal T5,
               Anexo T9, SiglaPartido T10, EstadoDep T2, CotaInicial Long, CotaSaldo Long,
               MotivoAfastamento T20, Inativo Sim/Não, NomeCivil T90 (índice único),
               LegUlt Simples, LegAtual Simples, Foto Sim/Não)
  tabOrgaos(CodOrgao T10 PK, NomeOrgao T90, CodigoRequisic T10, SiglaOrgao T10,
            TitularOrgao T50, NroSala T7, Andar T7, Anexo T9, Ramal T5, Foto Sim/Não,
            LogoOrgao T20)
  tabMesa(CodMesa T9 PK, NomeMesa T50, CodigoRequisic T10, TitularMesa T50, NroSala T50,
          Anexo T9, Andar T7, Ramal T5, NomeCivil T90, Foto Sim/Não)
  tabMotivoAfastamento(Seq T50, MotivoAfastamento T30 PK)

Regras do Access reproduzidas:
  - código do usuário = prefixo + 5 dígitos, seguinte ao último da tabela
    (``Dep-02318``, ``Org-00234``); a Mesa não aceita inclusão nem exclusão;
  - deputado novo exige Nome Civil (único) e entra **inativo**; opcionalmente assume o
    gabinete de um deputado ativo, que passa a inativo com o motivo informado;
  - "Gerar Cód. RS" só quando o usuário não tem código: maior código das três tabelas + 1;
  - excluir só o último usuário da categoria e só se não houver OS em seu nome
    (``tabProtocolos.CodUsuarioLink``);
  - inativar pede o motivo (``MotivoAfastamento`` Texto(20)); reativar limpa o motivo.

Com o dual-write ligado o MDB é a fonte (o Access continua editando as mesmas tabelas):
as gravações vão primeiro ao MDB, numa transação, e o MySQL recebe um espelho.
Com ``MYSQL_ONLY`` o MySQL é a única fonte.
"""
from __future__ import annotations

import hashlib
import logging
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

logger = logging.getLogger(__name__)


class SolicitanteErro(ValueError):
    """Erro de validação/regra de negócio (vira HTTP 400/404/409)."""

    def __init__(self, mensagem: str, status: int = 400):
        super().__init__(mensagem)
        self.status = status


class MdbIndisponivelErro(RuntimeError):
    """MDB AntigaCore inacessível com o dual-write ligado."""


# --------------------------------------------------------------------------- esquema


@dataclass(frozen=True)
class Campo:
    nome: str
    tipo: str  # text | long | single | bool
    tamanho: int = 0
    rotulo: str = ""


@dataclass(frozen=True)
class Categoria:
    chave: str  # valor de tabcategorias.Categoria / tabProtocolos.CategoriaLink
    rotulo: str
    tabela: str
    campo_cod: str
    campo_nome: str
    prefixo: str
    campos: tuple[Campo, ...]
    editaveis: tuple[str, ...]
    obrigatorios_criacao: tuple[str, ...] = ()
    pode_criar: bool = True
    pode_excluir: bool = True
    tem_inativo: bool = False

    def campo(self, nome: str) -> Campo:
        for c in self.campos:
            if c.nome == nome:
                return c
        raise KeyError(nome)

    @property
    def colunas(self) -> list[str]:
        return [c.nome for c in self.campos]


_DEPUTADO = Categoria(
    chave="Deputado",
    rotulo="Deputados",
    tabela="tabDeputados",
    campo_cod="CodDep",
    campo_nome="NomeDep",
    prefixo="Dep-",
    campos=(
        Campo("CodDep", "text", 10, "Código"),
        Campo("NomeDep", "text", 51, "Nome do deputado"),
        Campo("CodigoRequisic", "text", 10, "Código RS"),
        Campo("NroGab", "text", 5, "Gabinete"),
        Campo("Andar", "text", 7, "Andar"),
        Campo("Ramal", "text", 5, "Ramal"),
        Campo("Anexo", "text", 9, "Anexo"),
        Campo("SiglaPartido", "text", 10, "Partido"),
        Campo("EstadoDep", "text", 2, "UF"),
        Campo("CotaInicial", "long"),
        Campo("CotaSaldo", "long"),
        Campo("MotivoAfastamento", "text", 20, "Afastado por"),
        Campo("Inativo", "bool"),
        Campo("NomeCivil", "text", 90, "Nome civil"),
        Campo("LegUlt", "single"),
        Campo("LegAtual", "single"),
        Campo("Foto", "bool"),
    ),
    editaveis=(
        "NomeDep",
        "NomeCivil",
        "NroGab",
        "Andar",
        "Anexo",
        "Ramal",
        "SiglaPartido",
        "EstadoDep",
        "CodigoRequisic",
    ),
    obrigatorios_criacao=("NomeDep", "NomeCivil"),
    tem_inativo=True,
)

_ORGAO = Categoria(
    chave="Orgao",
    rotulo="Órgãos",
    tabela="tabOrgaos",
    campo_cod="CodOrgao",
    campo_nome="NomeOrgao",
    prefixo="Org-",
    campos=(
        Campo("CodOrgao", "text", 10, "Código"),
        Campo("NomeOrgao", "text", 90, "Nome do órgão"),
        Campo("CodigoRequisic", "text", 10, "Código RS"),
        Campo("SiglaOrgao", "text", 10, "Sigla"),
        Campo("TitularOrgao", "text", 50, "Titular"),
        Campo("NroSala", "text", 7, "Sala"),
        Campo("Andar", "text", 7, "Andar"),
        Campo("Anexo", "text", 9, "Anexo"),
        Campo("Ramal", "text", 5, "Ramal"),
        Campo("Foto", "bool"),
        Campo("LogoOrgao", "text", 20, "Logo"),
    ),
    editaveis=(
        "NomeOrgao",
        "SiglaOrgao",
        "TitularOrgao",
        "NroSala",
        "Andar",
        "Anexo",
        "Ramal",
        "LogoOrgao",
        "CodigoRequisic",
    ),
    obrigatorios_criacao=("NomeOrgao",),
)

_MESA = Categoria(
    chave="Mesa",
    rotulo="Mesa",
    tabela="tabMesa",
    campo_cod="CodMesa",
    campo_nome="NomeMesa",
    prefixo="Msa-",
    campos=(
        Campo("CodMesa", "text", 9, "Código"),
        Campo("NomeMesa", "text", 50, "Nome do órgão da Mesa"),
        Campo("CodigoRequisic", "text", 10, "Código RS"),
        Campo("TitularMesa", "text", 50, "Titular"),
        Campo("NroSala", "text", 50, "Sala"),
        Campo("Anexo", "text", 9, "Anexo"),
        Campo("Andar", "text", 7, "Andar"),
        Campo("Ramal", "text", 5, "Ramal"),
        Campo("NomeCivil", "text", 90, "Nome civil do titular"),
        Campo("Foto", "bool"),
    ),
    editaveis=(
        "NomeMesa",
        "TitularMesa",
        "NomeCivil",
        "NroSala",
        "Andar",
        "Anexo",
        "Ramal",
        "CodigoRequisic",
    ),
    pode_criar=False,
    pode_excluir=False,
)

CATEGORIAS: Dict[str, Categoria] = {c.chave: c for c in (_DEPUTADO, _ORGAO, _MESA)}

MOTIVO_TAMANHO = 20  # tabDeputados.MotivoAfastamento Texto(20)
MOTIVO_LISTA_TAMANHO = 30  # tabMotivoAfastamento.MotivoAfastamento Texto(30)
COD_DIGITOS = 5
_RS_RE = re.compile(r"^\d{1,10}$")
_TODAS_TABELAS_RS = ("tabDeputados", "tabMesa", "tabOrgaos")


_ALIASES = {
    "deputado": _DEPUTADO,
    "orgao": _ORGAO,
    "órgão": _ORGAO,
    "orgão": _ORGAO,
    "mesa": _MESA,
}


def obter_categoria(chave: str) -> Categoria:
    cat = _ALIASES.get((chave or "").strip().casefold())
    if cat is None:
        raise SolicitanteErro(f"Categoria inválida: {chave}")
    return cat


def categorias_meta() -> list[dict[str, Any]]:
    out = []
    for cat in CATEGORIAS.values():
        out.append(
            {
                "chave": cat.chave,
                "rotulo": cat.rotulo,
                "campo_cod": cat.campo_cod,
                "campo_nome": cat.campo_nome,
                "pode_criar": cat.pode_criar,
                "pode_excluir": cat.pode_excluir,
                "tem_inativo": cat.tem_inativo,
                "editaveis": list(cat.editaveis),
                "obrigatorios_criacao": list(cat.obrigatorios_criacao),
                "campos": [
                    {"nome": c.nome, "rotulo": c.rotulo or c.nome, "tamanho": c.tamanho}
                    for c in cat.campos
                    if c.tipo == "text"
                ],
            }
        )
    return out


# --------------------------------------------------------------------------- normalização


def _texto(valor: Any) -> Optional[str]:
    if valor is None:
        return None
    s = str(valor).strip()
    return s or None


def _bool(valor: Any) -> bool:
    if isinstance(valor, str):
        return valor.strip().lower() in ("1", "true", "sim", "-1", "yes")
    return bool(valor)


def normalizar_linha(cat: Categoria, raw: Dict[str, Any]) -> Dict[str, Any]:
    linha: Dict[str, Any] = {}
    for c in cat.campos:
        v = raw.get(c.nome)
        if c.tipo == "text":
            # preserva o texto como está no banco (só remove o None)
            linha[c.nome] = None if v is None else str(v)
        elif c.tipo == "bool":
            linha[c.nome] = _bool(v)
        elif c.tipo == "long":
            try:
                linha[c.nome] = None if v is None or v == "" else int(v)
            except (TypeError, ValueError):
                linha[c.nome] = None
        else:
            try:
                linha[c.nome] = None if v is None or v == "" else float(v)
            except (TypeError, ValueError):
                linha[c.nome] = None
    return linha


def numero_do_codigo(cat: Categoria, cod: Any) -> Optional[int]:
    s = _texto(cod)
    if not s or not s.startswith(cat.prefixo):
        return None
    resto = s[len(cat.prefixo) :]
    return int(resto) if resto.isdigit() else None


def proximo_codigo(cat: Categoria, codigos: Iterable[Any]) -> str:
    nums = [n for n in (numero_do_codigo(cat, c) for c in codigos) if n is not None]
    seguinte = (max(nums) if nums else 0) + 1
    cod = f"{cat.prefixo}{seguinte:0{COD_DIGITOS}d}"
    tamanho = cat.campo(cat.campo_cod).tamanho
    if len(cod) > tamanho:
        raise SolicitanteErro(f"Limite de códigos de {cat.rotulo} atingido ({cod}).")
    return cod


def ultimo_codigo(cat: Categoria, codigos: Iterable[Any]) -> Optional[str]:
    melhor: Optional[tuple[int, str]] = None
    for c in codigos:
        n = numero_do_codigo(cat, c)
        if n is not None and (melhor is None or n > melhor[0]):
            melhor = (n, str(c).strip())
    return melhor[1] if melhor else None


def proximo_codigo_rs(codigos: Iterable[Any]) -> str:
    nums = [int(s) for s in (_texto(c) for c in codigos) if s and s.isdigit()]
    seguinte = (max(nums) if nums else 0) + 1
    rs = str(seguinte)
    if len(rs) > 10:
        raise SolicitanteErro("Limite do Código RS atingido.")
    return rs


def truncar_motivo(motivo: Any) -> Optional[str]:
    s = _texto(motivo)
    return s[:MOTIVO_TAMANHO] if s else None


def validar_valores(
    cat: Categoria, valores: Dict[str, Any], *, criando: bool
) -> Dict[str, Optional[str]]:
    """Limpa e valida os campos editáveis enviados (respeita os tamanhos do MDB)."""
    limpos: Dict[str, Optional[str]] = {}
    for nome, bruto in (valores or {}).items():
        if nome not in cat.editaveis:
            continue
        campo = cat.campo(nome)
        v = _texto(bruto)
        if v is not None and nome == "EstadoDep":
            v = v.upper()
        if v is not None and len(v) > campo.tamanho:
            raise SolicitanteErro(
                f"{campo.rotulo or nome}: máximo de {campo.tamanho} caracteres ({len(v)} informados)."
            )
        if v is not None and nome == "CodigoRequisic" and not _RS_RE.match(v):
            raise SolicitanteErro("Código RS deve conter apenas números (até 10 dígitos).")
        limpos[nome] = v
    obrigatorios = cat.obrigatorios_criacao if criando else (cat.campo_nome,)
    for nome in obrigatorios:
        if criando or nome in limpos:
            if not limpos.get(nome):
                raise SolicitanteErro(f"Informe {cat.campo(nome).rotulo.lower()}.")
    return limpos


def _dobra(s: Any) -> str:
    return " ".join(str(s or "").split()).casefold()


# --------------------------------------------------------------------------- repositórios


class _Repo:
    """Acesso mínimo às tabelas (MDB via pyodbc ou MySQL via PyMySQL)."""

    origem = ""

    def ler(self, cat: Categoria) -> list[Dict[str, Any]]:  # pragma: no cover - interface
        raise NotImplementedError

    def ler_coluna(self, tabela: str, coluna: str) -> list[Any]:  # pragma: no cover
        raise NotImplementedError

    def inserir(self, tabela: str, valores: Dict[str, Any]) -> None:  # pragma: no cover
        raise NotImplementedError

    def atualizar(self, tabela: str, chave: str, cod: str, valores: Dict[str, Any]) -> int:  # pragma: no cover
        raise NotImplementedError

    def excluir(self, tabela: str, chave: str, cod: str) -> int:  # pragma: no cover
        raise NotImplementedError

    def conta_os_do_usuario(self, cod: str) -> int:  # pragma: no cover
        raise NotImplementedError

    def motivos(self) -> list[str]:  # pragma: no cover
        raise NotImplementedError


class MdbRepo(_Repo):
    origem = "mdb"

    def __init__(self, cursor):
        self.cur = cursor

    def _rows(self) -> list[Dict[str, Any]]:
        cols = [d[0] for d in self.cur.description]
        return [dict(zip(cols, r)) for r in self.cur.fetchall()]

    def ler(self, cat: Categoria) -> list[Dict[str, Any]]:
        cols = ", ".join(f"[{c}]" for c in cat.colunas)
        self.cur.execute(f"SELECT {cols} FROM [{cat.tabela}]")
        return self._rows()

    def ler_coluna(self, tabela: str, coluna: str) -> list[Any]:
        self.cur.execute(f"SELECT [{coluna}] FROM [{tabela}]")
        return [r[0] for r in self.cur.fetchall()]

    def inserir(self, tabela: str, valores: Dict[str, Any]) -> None:
        cols = list(valores)
        sql = (
            f"INSERT INTO [{tabela}] ({', '.join(f'[{c}]' for c in cols)}) "
            f"VALUES ({', '.join('?' for _ in cols)})"
        )
        self.cur.execute(sql, [valores[c] for c in cols])

    def atualizar(self, tabela: str, chave: str, cod: str, valores: Dict[str, Any]) -> int:
        if not valores:
            return 0
        sets = ", ".join(f"[{c}] = ?" for c in valores)
        self.cur.execute(
            f"UPDATE [{tabela}] SET {sets} WHERE [{chave}] = ?", [*valores.values(), cod]
        )
        return int(self.cur.rowcount or 0)

    def excluir(self, tabela: str, chave: str, cod: str) -> int:
        self.cur.execute(f"DELETE FROM [{tabela}] WHERE [{chave}] = ?", (cod,))
        return int(self.cur.rowcount or 0)

    def conta_os_do_usuario(self, cod: str) -> int:
        try:
            self.cur.execute(
                "SELECT COUNT(*) FROM [tabProtocolos] WHERE [CodUsuarioLink] = ?", (cod,)
            )
            return int(self.cur.fetchone()[0] or 0)
        except Exception:
            # AntigaCore sem tabProtocolos/CodUsuarioLink: a checagem no MySQL cobre
            return 0

    def motivos(self) -> list[str]:
        self.cur.execute(
            "SELECT [MotivoAfastamento] FROM [tabMotivoAfastamento] ORDER BY [Seq], [MotivoAfastamento]"
        )
        return [str(r[0]) for r in self.cur.fetchall() if r[0]]


class MysqlRepo(_Repo):
    origem = "mysql"

    def __init__(self, cursor):
        self.cur = cursor

    def _rows(self) -> list[Dict[str, Any]]:
        rows = self.cur.fetchall() or []
        if rows and not isinstance(rows[0], dict):
            cols = [d[0] for d in self.cur.description]
            return [dict(zip(cols, r)) for r in rows]
        return list(rows)

    def ler(self, cat: Categoria) -> list[Dict[str, Any]]:
        cols = ", ".join(f"`{c}`" for c in cat.colunas)
        self.cur.execute(f"SELECT {cols} FROM `{cat.tabela}`")
        return self._rows()

    def ler_coluna(self, tabela: str, coluna: str) -> list[Any]:
        self.cur.execute(f"SELECT `{coluna}` AS v FROM `{tabela}`")
        return [r["v"] if isinstance(r, dict) else r[0] for r in self.cur.fetchall() or []]

    def inserir(self, tabela: str, valores: Dict[str, Any]) -> None:
        cols = list(valores)
        sql = (
            f"INSERT INTO `{tabela}` ({', '.join(f'`{c}`' for c in cols)}) "
            f"VALUES ({', '.join('%s' for _ in cols)})"
        )
        self.cur.execute(sql, [_mysql_valor(valores[c]) for c in cols])

    def atualizar(self, tabela: str, chave: str, cod: str, valores: Dict[str, Any]) -> int:
        if not valores:
            return 0
        sets = ", ".join(f"`{c}` = %s" for c in valores)
        self.cur.execute(
            f"UPDATE `{tabela}` SET {sets} WHERE `{chave}` = %s",
            [*(_mysql_valor(v) for v in valores.values()), cod],
        )
        return int(self.cur.rowcount or 0)

    def excluir(self, tabela: str, chave: str, cod: str) -> int:
        self.cur.execute(f"DELETE FROM `{tabela}` WHERE `{chave}` = %s", (cod,))
        return int(self.cur.rowcount or 0)

    def conta_os_do_usuario(self, cod: str) -> int:
        self.cur.execute(
            "SELECT COUNT(*) AS n FROM tabProtocolos WHERE CodUsuarioLink = %s", (cod,)
        )
        row = self.cur.fetchone()
        if isinstance(row, dict):
            return int(row.get("n") or 0)
        return int((row or [0])[0] or 0)

    def motivos(self) -> list[str]:
        self.cur.execute(
            "SELECT MotivoAfastamento AS m FROM tabMotivoAfastamento ORDER BY Seq, MotivoAfastamento"
        )
        out = []
        for r in self.cur.fetchall() or []:
            v = r["m"] if isinstance(r, dict) else r[0]
            if v:
                out.append(str(v))
        return out


def _mysql_valor(v: Any) -> Any:
    return int(v) if isinstance(v, bool) else v


# --------------------------------------------------------------------------- MySQL (espelho)

_DDL_DEPUTADOS = """
CREATE TABLE IF NOT EXISTS tabDeputados (
    CodDep VARCHAR(10) NULL,
    NomeDep VARCHAR(51) NULL,
    CodigoRequisic VARCHAR(10) NULL,
    NroGab VARCHAR(5) NULL,
    Andar VARCHAR(7) NULL,
    Ramal VARCHAR(5) NULL,
    Anexo VARCHAR(9) NULL,
    SiglaPartido VARCHAR(10) NULL,
    EstadoDep VARCHAR(2) NULL,
    CotaInicial INT NULL,
    CotaSaldo INT NULL,
    MotivoAfastamento VARCHAR(20) NULL,
    Inativo TINYINT(1) NOT NULL DEFAULT 0,
    NomeCivil VARCHAR(90) NULL,
    LegUlt FLOAT NULL,
    LegAtual FLOAT NULL,
    Foto TINYINT(1) NOT NULL DEFAULT 0,
    KEY idx_tabdeputados_coddep (CodDep),
    KEY idx_tabdeputados_nomecivil (NomeCivil)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_DDL_ORGAOS = """
CREATE TABLE IF NOT EXISTS tabOrgaos (
    CodOrgao VARCHAR(10) NULL,
    NomeOrgao VARCHAR(90) NULL,
    CodigoRequisic VARCHAR(10) NULL,
    SiglaOrgao VARCHAR(10) NULL,
    TitularOrgao VARCHAR(50) NULL,
    NroSala VARCHAR(7) NULL,
    Andar VARCHAR(7) NULL,
    Anexo VARCHAR(9) NULL,
    Ramal VARCHAR(5) NULL,
    Foto TINYINT(1) NOT NULL DEFAULT 0,
    LogoOrgao VARCHAR(20) NULL,
    KEY idx_taborgaos_codorgao (CodOrgao)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_DDL_MESA = """
CREATE TABLE IF NOT EXISTS tabMesa (
    CodMesa VARCHAR(9) NULL,
    NomeMesa VARCHAR(50) NULL,
    CodigoRequisic VARCHAR(10) NULL,
    TitularMesa VARCHAR(50) NULL,
    NroSala VARCHAR(50) NULL,
    Anexo VARCHAR(9) NULL,
    Andar VARCHAR(7) NULL,
    Ramal VARCHAR(5) NULL,
    NomeCivil VARCHAR(90) NULL,
    Foto TINYINT(1) NOT NULL DEFAULT 0,
    KEY idx_tabmesa_codmesa (CodMesa)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_DDL_MOTIVO = """
CREATE TABLE IF NOT EXISTS tabMotivoAfastamento (
    Seq VARCHAR(50) NULL,
    MotivoAfastamento VARCHAR(30) NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""

_DDL = {
    "tabDeputados": _DDL_DEPUTADOS,
    "tabOrgaos": _DDL_ORGAOS,
    "tabMesa": _DDL_MESA,
    "tabMotivoAfastamento": _DDL_MOTIVO,
}

_schema_lock = threading.Lock()
_schema_ok = False


def _tipo_mysql(cat: Optional[Categoria], tabela: str, coluna: str) -> str:
    if tabela == "tabMotivoAfastamento":
        return "VARCHAR(50) NULL" if coluna == "Seq" else "VARCHAR(30) NULL"
    assert cat is not None
    c = cat.campo(coluna)
    if c.tipo == "text":
        return f"VARCHAR({c.tamanho}) NULL"
    if c.tipo == "bool":
        return "TINYINT(1) NOT NULL DEFAULT 0"
    if c.tipo == "long":
        return "INT NULL"
    return "FLOAT NULL"


def ensure_mysql_schema() -> None:
    """Cria as tabelas do espelho; tabelas vazias criadas como TEXT recebem os tipos do MDB."""
    global _schema_ok
    if _schema_ok:
        return
    from database import db

    with _schema_lock:
        if _schema_ok:
            return
        for tabela, ddl in _DDL.items():
            db.execute_query(ddl)
            cat = next((c for c in CATEGORIAS.values() if c.tabela == tabela), None)
            cols = db.execute_query(
                """
                SELECT COLUMN_NAME AS c, DATA_TYPE AS t FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE() AND LOWER(TABLE_NAME) = LOWER(%s)
                """,
                (tabela,),
            ) or []
            conhecidas = set(cat.colunas) if cat else {"Seq", "MotivoAfastamento"}
            em_text = [
                r["c"]
                for r in cols
                if str(r["t"]).lower() in ("text", "mediumtext", "longtext") and r["c"] in conhecidas
            ]
            if not em_text:
                continue
            vazia = db.execute_query(f"SELECT COUNT(*) AS n FROM `{tabela}`")
            if vazia and int(vazia[0]["n"] or 0) > 0:
                logger.info("Solicitantes: %s já tem dados em TEXT; tipos mantidos", tabela)
                continue
            mods = ", ".join(f"MODIFY `{c}` {_tipo_mysql(cat, tabela, c)}" for c in em_text)
            logger.info("Solicitantes: ajustando tipos de %s ao MDB", tabela)
            db.execute_query(f"ALTER TABLE `{tabela}` {mods}")
        _schema_ok = True


def reset_schema_cache_for_tests() -> None:
    global _schema_ok
    _schema_ok = False
    _assinaturas.clear()


_assinaturas: Dict[str, str] = {}


def _assinatura(linhas: Sequence[Dict[str, Any]], colunas: Sequence[str]) -> str:
    h = hashlib.sha1()
    for linha in sorted(linhas, key=lambda r: tuple(str(r.get(c)) for c in colunas)):
        h.update(repr(tuple(linha.get(c) for c in colunas)).encode("utf-8"))
    return h.hexdigest()


def espelhar_mysql(tabela: str, colunas: Sequence[str], linhas: Sequence[Dict[str, Any]]) -> bool:
    """Substitui o conteúdo do espelho no MySQL quando difere do último espelhado."""
    assinatura = _assinatura(linhas, colunas)
    if _assinaturas.get(tabela) == assinatura:
        return False
    from database import db

    try:
        ensure_mysql_schema()

        def _tx(cursor):
            cursor.execute(f"DELETE FROM `{tabela}`")
            if linhas:
                sql = (
                    f"INSERT INTO `{tabela}` ({', '.join(f'`{c}`' for c in colunas)}) "
                    f"VALUES ({', '.join('%s' for _ in colunas)})"
                )
                cursor.executemany(
                    sql, [[_mysql_valor(l.get(c)) for c in colunas] for l in linhas]
                )
            return True

        db.execute_transaction([_tx])
        _assinaturas[tabela] = assinatura
        return True
    except Exception as exc:
        logger.warning("Solicitantes: falha ao espelhar %s no MySQL: %s", tabela, exc)
        return False


# --------------------------------------------------------------------------- execução


def mdb_ligado() -> bool:
    from config_manager import config_manager

    return config_manager.is_mdb_write_enabled()


def _caminho_mdb() -> str:
    from config_manager import config_manager

    caminho = config_manager.get_mdb_paths().get("os_antiga")
    if not caminho:
        raise MdbIndisponivelErro("Caminho do MDB AntigaCore não configurado.")
    return caminho


def _abrir_mdb():
    import pyodbc
    from config_manager import config_manager

    caminho = _caminho_mdb()
    try:
        conn = pyodbc.connect(config_manager.get_mdb_connection_string(caminho), timeout=30)
    except Exception as exc:
        logger.warning("Solicitantes: MDB AntigaCore indisponível: %s", exc)
        raise MdbIndisponivelErro(
            "Banco do Access (AntigaCore) indisponível no momento. Tente novamente."
        ) from exc
    conn.autocommit = False
    return conn


def executar(operacao: Callable[[_Repo], Any], *, escrita: bool) -> tuple[Any, str]:
    """Executa ``operacao`` na fonte ativa. Retorna (resultado, origem)."""
    if mdb_ligado():
        conn = _abrir_mdb()
        try:
            resultado = operacao(MdbRepo(conn.cursor()))
            if escrita:
                conn.commit()
            return resultado, "mdb"
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                conn.close()
            except Exception:
                pass

    from database import db

    ensure_mysql_schema()
    if escrita:
        return db.execute_transaction([lambda cur: operacao(MysqlRepo(cur))])[0], "mysql"
    conn = db.pool.get_connection()
    try:
        with conn.cursor() as cur:
            return operacao(MysqlRepo(cur)), "mysql"
    finally:
        db.pool.return_connection(conn)


def _ordenar(cat: Categoria, linhas: list[Dict[str, Any]]) -> list[Dict[str, Any]]:
    return sorted(linhas, key=lambda r: (_dobra(r.get(cat.campo_nome)), str(r.get(cat.campo_cod) or "")))


def _apos_escrita(cat: Categoria, repo_linhas: Optional[list[Dict[str, Any]]], origem: str) -> None:
    if origem == "mdb" and repo_linhas is not None:
        espelhar_mysql(cat.tabela, cat.colunas, repo_linhas)


def _usuario(cat: Categoria, linhas: Sequence[Dict[str, Any]], cod: str) -> Dict[str, Any]:
    for linha in linhas:
        if _texto(linha.get(cat.campo_cod)) == cod:
            return linha
    raise SolicitanteErro("Usuário não encontrado (pode ter sido alterado no Access).", 404)


def _checar_rs_unico(repo: _Repo, rs: Optional[str], ignorar: tuple[str, str] = ("", "")) -> None:
    if not rs:
        return
    tabela_ign, cod_ign = ignorar
    for tabela in _TODAS_TABELAS_RS:
        cat = next(c for c in CATEGORIAS.values() if c.tabela == tabela)
        for linha in repo.ler(cat):
            if _texto(linha.get("CodigoRequisic")) != rs:
                continue
            if tabela == tabela_ign and _texto(linha.get(cat.campo_cod)) == cod_ign:
                continue
            raise SolicitanteErro(
                f"Código RS {rs} já pertence a {linha.get(cat.campo_nome) or linha.get(cat.campo_cod)}.",
                409,
            )


def _checar_nome_civil(
    repo: _Repo, cat: Categoria, nome_civil: Optional[str], cod_ign: str = ""
) -> None:
    if cat is not _DEPUTADO or not nome_civil:
        return
    alvo = _dobra(nome_civil)
    for linha in repo.ler(cat):
        if _texto(linha.get(cat.campo_cod)) == cod_ign and cod_ign:
            continue
        if _dobra(linha.get("NomeCivil")) == alvo:
            raise SolicitanteErro(
                f"Nome civil já usado por outro deputado ({linha.get('NomeDep')}).", 409
            )


def _serializar(cat: Categoria, linhas: Sequence[Dict[str, Any]]) -> list[Dict[str, Any]]:
    ultimo = ultimo_codigo(cat, (l.get(cat.campo_cod) for l in linhas))
    out = []
    for linha in _ordenar(cat, [normalizar_linha(cat, l) for l in linhas]):
        cod = _texto(linha.get(cat.campo_cod))
        item = dict(linha)
        item["cod"] = cod
        item["nome"] = linha.get(cat.campo_nome)
        item["ultimo"] = bool(cod and cod == ultimo)
        out.append(item)
    return out


# --------------------------------------------------------------------------- casos de uso


def listar(categoria: str) -> dict[str, Any]:
    cat = obter_categoria(categoria)

    def op(repo: _Repo):
        return repo.ler(cat)

    try:
        linhas, origem = executar(op, escrita=False)
    except MdbIndisponivelErro:
        # leitura cai para o espelho do MySQL; gravações continuam bloqueadas
        from database import db

        ensure_mysql_schema()
        conn = db.pool.get_connection()
        try:
            with conn.cursor() as cur:
                linhas = MysqlRepo(cur).ler(cat)
        finally:
            db.pool.return_connection(conn)
        origem = "mysql-espelho"
    else:
        if origem == "mdb":
            espelhar_mysql(cat.tabela, cat.colunas, [normalizar_linha(cat, l) for l in linhas])
    return {
        "categoria": cat.chave,
        "origem": origem,
        "somente_leitura": origem == "mysql-espelho",
        "itens": _serializar(cat, linhas),
    }


def listar_motivos() -> list[str]:
    try:
        motivos, origem = executar(lambda repo: repo.motivos(), escrita=False)
    except Exception as exc:
        logger.warning("Solicitantes: motivos de afastamento indisponíveis: %s", exc)
        return []
    if origem == "mdb":
        espelhar_mysql(
            "tabMotivoAfastamento",
            ("Seq", "MotivoAfastamento"),
            [{"Seq": None, "MotivoAfastamento": m} for m in motivos],
        )
    return motivos


def _gravar(cat: Categoria, operacao: Callable[[_Repo], Any]) -> Any:
    """Executa a escrita e devolve (resultado); espelha a categoria no MySQL."""

    def op(repo: _Repo):
        resultado = operacao(repo)
        return resultado, [normalizar_linha(cat, l) for l in repo.ler(cat)]

    (resultado, linhas), origem = executar(op, escrita=True)
    _apos_escrita(cat, linhas, origem)
    return resultado


def criar(
    categoria: str,
    valores: Dict[str, Any],
    *,
    substituir_cod: Optional[str] = None,
    motivo_substituido: Optional[str] = None,
) -> dict[str, Any]:
    cat = obter_categoria(categoria)
    if not cat.pode_criar:
        raise SolicitanteErro(f"{cat.rotulo}: inclusão não permitida (igual ao Access).")
    limpos = validar_valores(cat, valores, criando=True)
    substituir_cod = _texto(substituir_cod)
    if substituir_cod and cat is not _DEPUTADO:
        raise SolicitanteErro("Substituição só existe para deputados.")
    motivo = truncar_motivo(motivo_substituido)
    if substituir_cod and not motivo:
        raise SolicitanteErro("Informe o motivo do afastamento do deputado substituído.")

    def op(repo: _Repo):
        linhas = repo.ler(cat)
        cod = proximo_codigo(cat, (l.get(cat.campo_cod) for l in linhas))
        _checar_rs_unico(repo, limpos.get("CodigoRequisic"))
        _checar_nome_civil(repo, cat, limpos.get("NomeCivil"))
        registro: Dict[str, Any] = {cat.campo_cod: cod, **limpos}
        if cat is _DEPUTADO:
            registro["Inativo"] = True  # Access grava o deputado novo como inativo
        repo.inserir(cat.tabela, registro)
        if substituir_cod:
            _substituir(repo, cat, linhas + [registro], cod, substituir_cod, motivo)
        return cod

    cod = _gravar(cat, op)
    return {"cod": cod}


def _substituir(
    repo: _Repo,
    cat: Categoria,
    linhas: Sequence[Dict[str, Any]],
    cod_ativar: str,
    cod_inativar: str,
    motivo: Optional[str],
) -> None:
    """formUsuariosDepsDesativar: o ativado assume gabinete/andar/ramal/anexo do outro."""
    if cod_ativar == cod_inativar:
        raise SolicitanteErro("Escolha outro deputado para substituir.")
    alvo = _usuario(cat, linhas, cod_ativar)
    sai = _usuario(cat, linhas, cod_inativar)
    if _bool(sai.get("Inativo")):
        raise SolicitanteErro(f"{sai.get('NomeDep')} já está inativo.", 409)
    del alvo  # só valida a existência
    repo.atualizar(
        cat.tabela,
        cat.campo_cod,
        cod_ativar,
        {
            "NroGab": sai.get("NroGab"),
            "Andar": sai.get("Andar"),
            "Ramal": sai.get("Ramal"),
            "Anexo": sai.get("Anexo"),
            "Inativo": False,
            "MotivoAfastamento": "",
        },
    )
    repo.atualizar(
        cat.tabela,
        cat.campo_cod,
        cod_inativar,
        {"Inativo": True, "MotivoAfastamento": motivo},
    )


def atualizar(categoria: str, cod: str, valores: Dict[str, Any]) -> dict[str, Any]:
    cat = obter_categoria(categoria)
    cod = _texto(cod) or ""
    limpos = validar_valores(cat, valores, criando=False)
    if not limpos:
        raise SolicitanteErro("Nada para salvar.")

    def op(repo: _Repo):
        linhas = repo.ler(cat)
        atual = _usuario(cat, linhas, cod)
        if "CodigoRequisic" in limpos and limpos["CodigoRequisic"] != _texto(atual.get("CodigoRequisic")):
            _checar_rs_unico(repo, limpos["CodigoRequisic"], (cat.tabela, cod))
        if "NomeCivil" in limpos and _dobra(limpos["NomeCivil"]) != _dobra(atual.get("NomeCivil")):
            _checar_nome_civil(repo, cat, limpos["NomeCivil"], cod)
        alterados = {
            k: v for k, v in limpos.items() if v != _texto(atual.get(k))
        }
        if alterados:
            repo.atualizar(cat.tabela, cat.campo_cod, cod, alterados)
        return sorted(alterados)

    alterados = _gravar(cat, op)
    return {"cod": cod, "alterados": alterados}


def gerar_codigo_rs(categoria: str, cod: str) -> dict[str, Any]:
    cat = obter_categoria(categoria)
    cod = _texto(cod) or ""

    def op(repo: _Repo):
        atual = _usuario(cat, repo.ler(cat), cod)
        if _texto(atual.get("CodigoRequisic")):
            raise SolicitanteErro("Este usuário já tem Código RS.", 409)
        todos: list[Any] = []
        for tabela in _TODAS_TABELAS_RS:
            todos += repo.ler_coluna(tabela, "CodigoRequisic")
        rs = proximo_codigo_rs(todos)
        repo.atualizar(cat.tabela, cat.campo_cod, cod, {"CodigoRequisic": rs})
        return rs

    rs = _gravar(cat, op)
    return {"cod": cod, "codigo_rs": rs}


def excluir(categoria: str, cod: str) -> dict[str, Any]:
    cat = obter_categoria(categoria)
    if not cat.pode_excluir:
        raise SolicitanteErro(f"{cat.rotulo}: exclusão não permitida (igual ao Access).")
    cod = _texto(cod) or ""

    def op(repo: _Repo):
        linhas = repo.ler(cat)
        _usuario(cat, linhas, cod)
        if ultimo_codigo(cat, (l.get(cat.campo_cod) for l in linhas)) != cod:
            raise SolicitanteErro(
                "Usuário não pode ser excluído pois não é o último da lista.", 409
            )
        if _conta_os(repo, cod) > 0:
            raise SolicitanteErro(
                "Usuário tem pelo menos um serviço em seu nome e não pode ser excluído.", 409
            )
        repo.excluir(cat.tabela, cat.campo_cod, cod)
        return cod

    _gravar(cat, op)
    return {"cod": cod}


def _conta_os_mysql(cod: str) -> int:
    from database import db

    rows = db.execute_query(
        "SELECT COUNT(*) AS n FROM tabProtocolos WHERE CodUsuarioLink = %s", (cod,)
    )
    return int((rows or [{"n": 0}])[0]["n"] or 0)


def _conta_os(repo: _Repo, cod: str) -> int:
    total = repo.conta_os_do_usuario(cod)
    if repo.origem == "mdb":
        # o MySQL tem todas as faixas (OS Atual, Papelaria e antigas)
        try:
            total += _conta_os_mysql(cod)
        except Exception as exc:
            logger.warning("Solicitantes: checagem de OS no MySQL falhou: %s", exc)
            raise SolicitanteErro(
                "Não foi possível confirmar se há OS em nome do usuário. Tente novamente.", 503
            ) from exc
    return total


def inativar(categoria: str, cod: str, motivo: Any) -> dict[str, Any]:
    cat = obter_categoria(categoria)
    if not cat.tem_inativo:
        raise SolicitanteErro("Só deputados podem ser inativados.")
    cod = _texto(cod) or ""
    motivo_t = truncar_motivo(motivo)
    if not motivo_t:
        raise SolicitanteErro("Informe o motivo do afastamento.")

    def op(repo: _Repo):
        _usuario(cat, repo.ler(cat), cod)
        repo.atualizar(
            cat.tabela, cat.campo_cod, cod, {"Inativo": True, "MotivoAfastamento": motivo_t}
        )
        return motivo_t

    _gravar(cat, op)
    return {"cod": cod, "motivo": motivo_t}


def ativar(
    categoria: str,
    cod: str,
    *,
    substituir_cod: Optional[str] = None,
    motivo_substituido: Optional[str] = None,
) -> dict[str, Any]:
    cat = obter_categoria(categoria)
    if not cat.tem_inativo:
        raise SolicitanteErro("Só deputados podem ser ativados.")
    cod = _texto(cod) or ""
    substituir_cod = _texto(substituir_cod)
    motivo = truncar_motivo(motivo_substituido)
    if substituir_cod and not motivo:
        raise SolicitanteErro("Informe o motivo do afastamento do deputado substituído.")

    def op(repo: _Repo):
        linhas = repo.ler(cat)
        _usuario(cat, linhas, cod)
        if substituir_cod:
            _substituir(repo, cat, linhas, cod, substituir_cod, motivo)
        else:
            repo.atualizar(
                cat.tabela, cat.campo_cod, cod, {"Inativo": False, "MotivoAfastamento": ""}
            )
        return True

    _gravar(cat, op)
    return {"cod": cod, "substituido": substituir_cod}
