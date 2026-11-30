#!/usr/bin/env python3
"""
Triggers do MySQL para o sync orientado a eventos (docs/PLANO_SYNC_ORIENTADO_A_EVENTOS.md, 3.2).

Seis triggers AFTER INSERT/UPDATE/DELETE em tabandamento, tabprotocolos e tabdetalhesservico.
Cada um faz só um INSERT em sync_eventos (mesma transação da gravação da web). As colunas
comparadas são as que o sync compara: o payload do andamento e a allowlist de Protocolos e
Detalhes (lida de sync_andamentos_v2_Old.py sem executá-lo) ∩ as colunas reais da tabela.

Não geram evento:
  - gravações com @sagra_origem = 'sync' ou 'manutencao';
  - alteração só em colunas fora da lista (UltimoStatus, email_pt_*, ...);
  - anos < 2024 (mesmo filtro do sync).

Uso (com o config/.env do ambiente, ou --env para outro):
  python deploy/scripts/gerar_sync_triggers.py --gerar          # escreve deploy/sql/*.sql (só lê o banco)
  python deploy/scripts/gerar_sync_triggers.py --testar         # testa em tabelas zz_trgteste_* e remove tudo
  python deploy/scripts/gerar_sync_triggers.py --testar --env "Z:\\shared\\config\\.env"

O teste nunca toca nas tabelas reais: cria cópias vazias (CREATE TABLE ... LIKE), cria os
triggers nelas apontando para uma cópia de sync_eventos, roda os cenários e apaga tudo.
"""
from __future__ import annotations

import argparse
import ast
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "sync_andamentos_v2_Old.py"
SQL_DIR = ROOT / "deploy" / "sql"

ANO_MINIMO = 2024
NRO_PAPELARIA = 5000
ORIGENS_IGNORADAS = ("sync", "manutencao")
PREFIXO_TESTE = "zz_trgteste_"

# Colunas do payload do andamento (sync_andamentos_service._canonical_payload) + a chave.
# UltimoStatus fica de fora de propósito: é derivado e o consumidor recalcula.
COLUNAS_ANDAMENTO = (
    "CodStatus", "NroProtocoloLink", "AnoProtocoloLink", "SituacaoLink", "SetorLink",
    "Data", "Observaçao", "Ponto",
)

# tabela real (minúscula) -> definição
TABELAS: Dict[str, Dict[str, Any]] = {
    "tabandamento": {
        "evento": "tabAndamento", "curto": "andamento",
        "nro": "NroProtocoloLink", "ano": "AnoProtocoloLink", "chave": "codstatus",
    },
    "tabprotocolos": {
        "evento": "tabProtocolos", "curto": "protocolos",
        "nro": "NroProtocolo", "ano": "AnoProtocolo", "chave": "nro_ano",
        "allowlist": ("_PROTOCOL_SYNC_ALLOWLIST_BASE", "_PROTOCOL_SYNC_EXTENDED"),
    },
    "tabdetalhesservico": {
        "evento": "tabDetalhesServico", "curto": "detalhes",
        "nro": "NroProtocoloLinkDet", "ano": "AnoProtocoloLinkDet", "chave": "nro_ano",
        "allowlist": ("_DETAILS_SYNC_ALLOWLIST_BASE", "_DETAILS_SYNC_EXTENDED"),
    },
}


# ---------------------------------------------------------------------------
# Funções puras
# ---------------------------------------------------------------------------

def ler_allowlists(caminho: Path = CORE) -> Dict[str, set]:
    """Conjuntos de nomes do core, lidos por AST (sem importar/executar o módulo)."""
    arvore = ast.parse(caminho.read_text(encoding="utf-8"))
    achados: Dict[str, set] = {}
    for no in arvore.body:
        if isinstance(no, ast.Assign) and len(no.targets) == 1 and isinstance(no.targets[0], ast.Name):
            nome = no.targets[0].id
            if isinstance(no.value, ast.Set):
                try:
                    achados[nome] = set(ast.literal_eval(no.value))
                except ValueError:
                    pass
    saida: Dict[str, set] = {}
    for tabela, spec in TABELAS.items():
        if "allowlist" in spec:
            faltando = [n for n in spec["allowlist"] if n not in achados]
            if faltando:
                raise RuntimeError(f"allowlist {faltando} não encontrada em {caminho.name}")
            saida[tabela] = set().union(*(achados[n] for n in spec["allowlist"]))
    saida["tabandamento"] = set(COLUNAS_ANDAMENTO)
    return saida


def colunas_comparadas(reais: Sequence[str], lista: Iterable[str]) -> Tuple[List[str], List[str]]:
    """(colunas reais na ordem da tabela que estão na lista, nomes da lista sem coluna real).

    Nome de coluna no MySQL não diferencia maiúsculas; a grafia usada é a da tabela.
    """
    pedidos = {n.casefold(): n for n in lista}
    usadas = [c for c in reais if c.casefold() in pedidos]
    achadas = {c.casefold() for c in usadas}
    sem_coluna = sorted(n for k, n in pedidos.items() if k not in achadas)
    return usadas, sem_coluna


def _q(nome: str) -> str:
    return "`" + nome.replace("`", "``") + "`"


def _lit(texto: str) -> str:
    return "'" + texto.replace("\\", "\\\\").replace("'", "''") + "'"


def nome_trigger(tabela: str, sufixo: str, prefixo: str = "trg_sync_") -> str:
    return f"{prefixo}{TABELAS[tabela]['curto']}_{sufixo}"


def _expr_chave(tabela: str, lado: str) -> str:
    spec = TABELAS[tabela]
    if spec["chave"] == "codstatus":
        return f"LEFT(COALESCE({lado}.{_q('CodStatus')}, ''), 40)"
    return (
        f"LEFT(CONCAT(COALESCE({lado}.{_q(spec['nro'])}, ''), '/', "
        f"COALESCE({lado}.{_q(spec['ano'])}, '')), 40)"
    )


def _insert_evento(tabela: str, operacao: str, lado: str, *, tabela_eventos: str,
                   chave_anterior: str = "NULL", indent: str = "    ") -> str:
    spec = TABELAS[tabela]
    nro = f"{lado}.{_q(spec['nro'])}"
    ano = f"{lado}.{_q(spec['ano'])}"
    # Toda expressão tem valor válido para as colunas NOT NULL: o trigger nunca pode falhar
    # (se falhar, a gravação da web falha junto).
    return (
        f"{indent}INSERT INTO {_q(tabela_eventos)} "
        "(guid, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano, usuario)\n"
        f"{indent}VALUES (UUID(), 'mysql_trigger', "
        f"IF(COALESCE({nro}, 0) < {NRO_PAPELARIA}, 'OS_Atual', 'Papelaria'), "
        f"{_lit(spec['evento'])}, {_lit(operacao)}, {_expr_chave(tabela, lado)}, {chave_anterior},\n"
        f"{indent}        {nro}, IF({ano} BETWEEN 0 AND 32767, {ano}, NULL), "
        "LEFT(COALESCE(@sagra_usuario, CURRENT_USER()), 64));"
    )


def _guarda() -> str:
    lista = ", ".join(_lit(o) for o in ORIGENS_IGNORADAS)
    return f"COALESCE(@sagra_origem, '') NOT IN ({lista})"


def gerar_triggers(
    colunas: Dict[str, Sequence[str]],
    *,
    tabelas_alvo: Optional[Dict[str, str]] = None,
    tabela_eventos: str = "sync_eventos",
    prefixo: str = "trg_sync_",
) -> List[Tuple[str, str]]:
    """[(nome, CREATE TRIGGER ...)] — sem DELIMITER (cada item é 1 comando).

    ``colunas``: tabela (minúscula) -> colunas comparadas (grafia real).
    ``tabelas_alvo``: tabela (minúscula) -> nome real em que criar (no teste, a cópia zz_).
    """
    alvo = tabelas_alvo or {}
    saida: List[Tuple[str, str]] = []
    for tabela, spec in TABELAS.items():
        cols = list(colunas.get(tabela) or [])
        if not cols:
            raise ValueError(f"sem colunas para comparar em {tabela}")
        real = alvo.get(tabela, tabela)
        nro, ano = _q(spec["nro"]), _q(spec["ano"])

        nome = nome_trigger(tabela, "ai", prefixo)
        corpo = _insert_evento(tabela, "I", "NEW", tabela_eventos=tabela_eventos, indent="    ")
        saida.append((nome, (
            f"CREATE TRIGGER {_q(nome)} AFTER INSERT ON {_q(real)} FOR EACH ROW\n"
            "BEGIN\n"
            f"  IF {_guarda()} AND NEW.{ano} >= {ANO_MINIMO} THEN\n"
            f"{corpo}\n"
            "  END IF;\n"
            "END"
        )))

        diferencas = "\n      OR ".join(f"NOT (OLD.{_q(c)} <=> NEW.{_q(c)})" for c in cols)
        chave_old, chave_new = _expr_chave(tabela, "OLD"), _expr_chave(tabela, "NEW")
        novo = _insert_evento(
            tabela, "U", "NEW", tabela_eventos=tabela_eventos, indent="      ",
            chave_anterior=f"IF({chave_old} <=> {chave_new}, NULL, {chave_old})",
        )
        antigo = _insert_evento(tabela, "U", "OLD", tabela_eventos=tabela_eventos, indent="      ")
        nome = nome_trigger(tabela, "au", prefixo)
        saida.append((nome, (
            f"CREATE TRIGGER {_q(nome)} AFTER UPDATE ON {_q(real)} FOR EACH ROW\n"
            "BEGIN\n"
            f"  IF {_guarda()} AND (\n"
            f"         {diferencas}\n"
            "  ) THEN\n"
            f"    IF NEW.{ano} >= {ANO_MINIMO} THEN\n"
            f"{novo}\n"
            "    END IF;\n"
            "    -- mudou de OS: a OS antiga também precisa ser reconciliada\n"
            f"    IF (NOT (OLD.{nro} <=> NEW.{nro}) OR NOT (OLD.{ano} <=> NEW.{ano})) "
            f"AND OLD.{ano} >= {ANO_MINIMO} THEN\n"
            f"{antigo}\n"
            "    END IF;\n"
            "  END IF;\n"
            "END"
        )))

        nome = nome_trigger(tabela, "ad", prefixo)
        corpo = _insert_evento(tabela, "D", "OLD", tabela_eventos=tabela_eventos, indent="    ")
        saida.append((nome, (
            f"CREATE TRIGGER {_q(nome)} AFTER DELETE ON {_q(real)} FOR EACH ROW\n"
            "BEGIN\n"
            f"  IF {_guarda()} AND OLD.{ano} >= {ANO_MINIMO} THEN\n"
            f"{corpo}\n"
            "  END IF;\n"
            "END"
        )))
    return saida


def nomes_triggers(prefixo: str = "trg_sync_") -> List[str]:
    return [nome_trigger(t, s, prefixo) for t in TABELAS for s in ("ai", "au", "ad")]


def script_drop(prefixo: str = "trg_sync_") -> str:
    linhas = [
        "-- Desligamento de emergência dos triggers do sync (plano 3.2). Leva segundos.",
        "-- A web continua gravando normalmente; o sync antigo e o dual-write cobrem o MDB.",
        "-- Gerado por deploy/scripts/gerar_sync_triggers.py.",
        "",
        "SET SESSION lock_wait_timeout = 10;",
        "",
    ]
    linhas += [f"DROP TRIGGER IF EXISTS {_q(n)};" for n in nomes_triggers(prefixo)]
    return "\n".join(linhas) + "\n"


def script_create(triggers: Sequence[Tuple[str, str]], cabecalho: Sequence[str] = ()) -> str:
    linhas = [
        "-- Triggers do sync orientado a eventos (plano 3.2). GERADO: não editar à mão,",
        "-- rode de novo deploy/scripts/gerar_sync_triggers.py --gerar.",
        "-- Pré-requisitos: sync_eventos com as colunas da E3 (nro, ano) — o consumidor 0.141.0+",
        "-- aplica sozinho, ou deploy/sql/sync_eventos_e3_sombra.sql.",
        "-- Para remover: deploy/sql/drop_sync_triggers.sql.",
        *[f"-- {c}" for c in cabecalho],
        "",
        "SET SESSION lock_wait_timeout = 10;",
        "",
        "DELIMITER $$",
        "",
    ]
    for nome, sql in triggers:
        linhas.append(f"DROP TRIGGER IF EXISTS {_q(nome)}$$")
        linhas.append(sql + "$$")
        linhas.append("")
    linhas.append("DELIMITER ;")
    return "\n".join(linhas) + "\n"


# ---------------------------------------------------------------------------
# Banco
# ---------------------------------------------------------------------------

def _ler_env(caminho: str) -> Dict[str, str]:
    saida: Dict[str, str] = {}
    for linha in open(caminho, encoding="utf-8-sig"):
        linha = linha.strip()
        if linha and not linha.startswith("#") and "=" in linha:
            k, _, v = linha.partition("=")
            saida[k.strip()] = v.strip().strip('"')
    return saida


def conectar(env: Optional[str]):
    import pymysql

    if env:
        e = _ler_env(env)
        cfg = {
            "host": e.get("DB_HOST", "127.0.0.1"), "port": int(e.get("DB_PORT") or 3306),
            "user": e.get("DB_USER", ""), "password": e.get("DB_PASSWORD", ""),
            "database": e.get("DB_NAME") or "sagrafulldb",
        }
    else:
        sys.path.insert(0, str(ROOT / "app" / "backend"))
        from config_manager import config_manager

        cfg = config_manager.get_mysql_config()
    return pymysql.connect(charset="utf8mb4", autocommit=True, read_timeout=120, **cfg)


def nome_real(cur, tabela: str) -> str:
    cur.execute(
        "SELECT table_name FROM information_schema.tables "
        "WHERE table_schema = DATABASE() AND LOWER(table_name) = %s",
        (tabela.lower(),),
    )
    row = cur.fetchone()
    if not row:
        raise RuntimeError(f"tabela {tabela} não existe")
    return str(row[0])


def info_colunas(cur, tabela_real: str) -> List[Dict[str, Any]]:
    cur.execute(
        "SELECT column_name, data_type, column_type, is_nullable, column_default, extra, "
        "character_maximum_length FROM information_schema.columns "
        "WHERE table_schema = DATABASE() AND table_name = %s ORDER BY ordinal_position",
        (tabela_real,),
    )
    chaves = ("nome", "tipo", "tipo_col", "nulo", "default", "extra", "tam")
    return [dict(zip(chaves, r)) for r in cur.fetchall()]


def colunas_do_banco(cur, allowlists: Dict[str, set]) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
    usadas, faltando = {}, {}
    for tabela in TABELAS:
        reais = [c["nome"] for c in info_colunas(cur, nome_real(cur, tabela))]
        usadas[tabela], faltando[tabela] = colunas_comparadas(reais, allowlists[tabela])
    return usadas, faltando


def cmd_gerar(args) -> int:
    allowlists = ler_allowlists()
    conn = conectar(args.env)
    try:
        with conn.cursor() as cur:
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            usadas, faltando = colunas_do_banco(cur, allowlists)
            cur.execute("SELECT VERSION()")
            versao = cur.fetchone()[0]
    finally:
        conn.close()
    cabecalho = [f"Colunas lidas de {versao}."]
    for t in TABELAS:
        cabecalho.append(f"{t}: {len(usadas[t])} colunas comparadas")
        if faltando[t]:
            cabecalho.append(f"  da lista, sem coluna na tabela: {', '.join(faltando[t])}")
    SQL_DIR.mkdir(parents=True, exist_ok=True)
    (SQL_DIR / "create_sync_triggers.sql").write_text(
        script_create(gerar_triggers(usadas), cabecalho), encoding="utf-8", newline="\r\n"
    )
    (SQL_DIR / "drop_sync_triggers.sql").write_text(script_drop(), encoding="utf-8", newline="\r\n")
    print("\n".join(cabecalho))
    print("gerados: deploy/sql/create_sync_triggers.sql, deploy/sql/drop_sync_triggers.sql")
    return 0


# ---------------------------------------------------------------------------
# Teste em tabelas zz_trgteste_* (nunca nas reais)
# ---------------------------------------------------------------------------

def _valor_minimo(col: Dict[str, Any]) -> Any:
    tipo = str(col["tipo"]).lower()
    if tipo in ("int", "integer", "bigint", "smallint", "tinyint", "mediumint", "decimal",
                "numeric", "float", "double", "real", "bit", "year"):
        return 0
    if tipo in ("date",):
        return "2026-01-01"
    if tipo in ("datetime", "timestamp"):
        return "2026-01-01 00:00:00"
    if tipo == "time":
        return "00:00:00"
    if tipo == "enum":
        return str(col["tipo_col"]).split("'")[1]
    return "x"


def _valor_teste(col: Dict[str, Any], n: int) -> Any:
    tipo = str(col["tipo"]).lower()
    if tipo in ("int", "integer", "bigint", "smallint", "mediumint", "decimal", "numeric",
                "float", "double", "real"):
        return 100 + n
    if tipo in ("tinyint", "bit"):
        return n % 2
    if tipo == "date":
        return f"2026-02-{(n % 27) + 1:02d}"
    if tipo in ("datetime", "timestamp"):
        return f"2026-02-{(n % 27) + 1:02d} 10:00:00"
    texto = f"trg{n}"
    tam = col.get("tam")
    return texto[: int(tam)] if tam else texto


class Teste:
    def __init__(self, conn, log=print):
        self.conn = conn
        self.cur = conn.cursor()
        self.log = log
        self.falhas: List[str] = []
        self.ok = 0
        self.eventos = PREFIXO_TESTE + "sync_eventos"
        self.reais: Dict[str, str] = {}
        self.cols: Dict[str, List[Dict[str, Any]]] = {}
        self.ultimo_id = 0

    # -- infraestrutura ----------------------------------------------------
    def limpar(self) -> None:
        self.cur.execute(
            "SELECT trigger_name FROM information_schema.triggers "
            "WHERE trigger_schema = DATABASE() AND trigger_name LIKE %s",
            (PREFIXO_TESTE.replace("_", "\\_") + "%",),
        )
        for (nome,) in self.cur.fetchall():
            self.cur.execute(f"DROP TRIGGER IF EXISTS {_q(nome)}")
        self.cur.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE table_schema = DATABASE() AND table_name LIKE %s",
            (PREFIXO_TESTE.replace("_", "\\_") + "%",),
        )
        for (nome,) in self.cur.fetchall():
            assert str(nome).startswith(PREFIXO_TESTE)
            self.cur.execute(f"DROP TABLE IF EXISTS {_q(nome)}")

    def preparar(self, allowlists: Dict[str, set]) -> Dict[str, List[str]]:
        self.cur.execute("SET SESSION lock_wait_timeout = 5")
        self.cur.execute("SET @sagra_origem = NULL, @sagra_usuario = NULL")
        self.limpar()
        usadas, _ = colunas_do_banco(self.cur, allowlists)
        for tabela in TABELAS:
            real = nome_real(self.cur, tabela)
            copia = PREFIXO_TESTE + tabela
            self.cur.execute(f"CREATE TABLE {_q(copia)} LIKE {_q(real)}")
            self.reais[tabela] = copia
            self.cols[tabela] = info_colunas(self.cur, copia)
        self.cur.execute(f"CREATE TABLE {_q(self.eventos)} LIKE {_q(nome_real(self.cur, 'sync_eventos'))}")
        existentes = {c["nome"].lower() for c in info_colunas(self.cur, self.eventos)}
        if "nro" not in existentes:  # sync_eventos ainda sem a E3 (produção antes do deploy)
            self.cur.execute(
                f"ALTER TABLE {_q(self.eventos)} ADD COLUMN nro INT NULL AFTER chave_anterior, "
                "ADD COLUMN ano SMALLINT NULL AFTER nro"
            )
        triggers = gerar_triggers(
            usadas, tabelas_alvo=self.reais, tabela_eventos=self.eventos, prefixo=PREFIXO_TESTE
        )
        for _nome, sql in triggers:
            self.cur.execute(sql)
        self.log(f"criados: {len(self.reais) + 1} tabelas de teste e {len(triggers)} triggers")
        return usadas

    # -- auxiliares --------------------------------------------------------
    def _col(self, tabela: str, nome: str) -> Dict[str, Any]:
        for c in self.cols[tabela]:
            if c["nome"].casefold() == nome.casefold():
                return c
        raise KeyError(nome)

    def inserir(self, tabela: str, valores: Dict[str, Any]) -> None:
        dados = {}
        for c in self.cols[tabela]:
            if c["nulo"] == "NO" and c["default"] is None and "auto_increment" not in str(c["extra"]) \
                    and "GENERATED" not in str(c["extra"]).upper():
                dados[c["nome"]] = _valor_minimo(c)
        for k, v in valores.items():
            dados[self._col(tabela, k)["nome"]] = v
        cols = ", ".join(_q(k) for k in dados)
        marc = ", ".join(["%s"] * len(dados))
        self.cur.execute(f"INSERT INTO {_q(self.reais[tabela])} ({cols}) VALUES ({marc})", list(dados.values()))

    def alterar(self, tabela: str, valores: Dict[str, Any], onde: Dict[str, Any]) -> int:
        sets = ", ".join(f"{_q(self._col(tabela, k)['nome'])} = %s" for k in valores)
        conds = " AND ".join(f"{_q(self._col(tabela, k)['nome'])} = %s" for k in onde)
        return self.cur.execute(
            f"UPDATE {_q(self.reais[tabela])} SET {sets} WHERE {conds}",
            list(valores.values()) + list(onde.values()),
        )

    def excluir(self, tabela: str, onde: Dict[str, Any]) -> None:
        conds = " AND ".join(f"{_q(self._col(tabela, k)['nome'])} = %s" for k in onde)
        self.cur.execute(f"DELETE FROM {_q(self.reais[tabela])} WHERE {conds}", list(onde.values()))

    def novos_eventos(self) -> List[Dict[str, Any]]:
        self.cur.execute(
            f"SELECT id, origem, banco, tabela, operacao, chave, chave_anterior, nro, ano "
            f"FROM {_q(self.eventos)} WHERE id > %s ORDER BY id",
            (self.ultimo_id,),
        )
        chaves = ("id", "origem", "banco", "tabela", "operacao", "chave", "chave_anterior", "nro", "ano")
        rows = [dict(zip(chaves, r)) for r in self.cur.fetchall()]
        if rows:
            self.ultimo_id = int(rows[-1]["id"])
        return rows

    def esperar(self, titulo: str, esperados: List[Dict[str, Any]]) -> None:
        obtidos = self.novos_eventos()
        problemas = []
        if len(obtidos) != len(esperados):
            problemas.append(f"{len(obtidos)} eventos, esperado {len(esperados)}")
        for obt, esp in zip(obtidos, esperados):
            for k, v in esp.items():
                if obt.get(k) != v:
                    problemas.append(f"{k}={obt.get(k)!r}, esperado {v!r}")
            if obt.get("origem") != "mysql_trigger":
                problemas.append(f"origem={obt.get('origem')!r}")
        if problemas:
            self.falhas.append(f"{titulo}: " + "; ".join(problemas))
            self.log(f"  FALHOU  {titulo}: " + "; ".join(problemas))
        else:
            self.ok += 1
            self.log(f"  ok      {titulo} ({len(obtidos)} evento(s))")

    # -- cenários ----------------------------------------------------------
    def cenarios_andamento(self) -> None:
        t, ev = "tabandamento", "tabAndamento"
        cod = "000012026-01"
        self.log("tabandamento")
        self.inserir(t, {"CodStatus": cod, "NroProtocoloLink": 1, "AnoProtocoloLink": 2026,
                         "SituacaoLink": "Em andamento", "Observaçao": "a", "UltimoStatus": 1})
        self.esperar("INSERT ano 2026", [dict(tabela=ev, operacao="I", chave=cod, chave_anterior=None,
                                              nro=1, ano=2026, banco="OS_Atual")])
        self.alterar(t, {"UltimoStatus": 0}, {"CodStatus": cod})
        self.esperar("UPDATE só UltimoStatus", [])
        self.alterar(t, {"Observaçao": "a"}, {"CodStatus": cod})
        self.esperar("UPDATE sem mudar valor", [])
        self.alterar(t, {"Observaçao": "b"}, {"CodStatus": cod})
        self.esperar("UPDATE Observaçao", [dict(operacao="U", chave=cod, chave_anterior=None, nro=1)])
        self.alterar(t, {"Ponto": "123"}, {"CodStatus": cod})
        self.esperar("UPDATE Ponto (NULL -> valor)", [dict(operacao="U", chave=cod)])
        for origem in ORIGENS_IGNORADAS:
            self.cur.execute("SET @sagra_origem = %s", (origem,))
            self.alterar(t, {"Observaçao": f"por {origem}"}, {"CodStatus": cod})
            self.cur.execute("SET @sagra_origem = NULL")
            self.esperar(f"UPDATE com @sagra_origem='{origem}'", [])
        self.cur.execute("SET @sagra_origem = 'web'")
        self.alterar(t, {"SetorLink": "SEFOC"}, {"CodStatus": cod})
        self.cur.execute("SET @sagra_origem = NULL")
        self.esperar("UPDATE com @sagra_origem='web' gera", [dict(operacao="U")])
        novo = "000012026-02"
        self.alterar(t, {"CodStatus": novo}, {"CodStatus": cod})
        self.esperar("UPDATE CodStatus", [dict(operacao="U", chave=novo, chave_anterior=cod)])
        self.alterar(t, {"NroProtocoloLink": 6000}, {"CodStatus": novo})
        self.esperar("UPDATE muda de OS (2 eventos)", [
            dict(operacao="U", chave=novo, nro=6000, ano=2026, banco="Papelaria"),
            dict(operacao="U", chave=novo, chave_anterior=None, nro=1, ano=2026, banco="OS_Atual"),
        ])
        self.alterar(t, {"AnoProtocoloLink": 2023}, {"CodStatus": novo})
        self.esperar("UPDATE para ano 2023 (só a OS antiga)", [dict(operacao="U", nro=6000, ano=2026)])
        self.excluir(t, {"CodStatus": novo})
        self.esperar("DELETE ano 2023", [])
        velho = "000022023-01"
        self.inserir(t, {"CodStatus": velho, "NroProtocoloLink": 2, "AnoProtocoloLink": 2023})
        self.alterar(t, {"Observaçao": "x"}, {"CodStatus": velho})
        self.esperar("INSERT/UPDATE ano 2023", [])
        self.excluir(t, {"CodStatus": velho})
        cod2 = "060012026-03"
        self.inserir(t, {"CodStatus": cod2, "NroProtocoloLink": 6001, "AnoProtocoloLink": 2026})
        self.excluir(t, {"CodStatus": cod2})
        self.esperar("INSERT + DELETE Papelaria", [
            dict(operacao="I", chave=cod2, banco="Papelaria"),
            dict(operacao="D", chave=cod2, nro=6001, ano=2026, banco="Papelaria"),
        ])
        self.cur.execute("SET @sagra_origem = 'sync'")
        self.inserir(t, {"CodStatus": cod2, "NroProtocoloLink": 6001, "AnoProtocoloLink": 2026})
        self.excluir(t, {"CodStatus": cod2})
        self.cur.execute("SET @sagra_origem = NULL")
        self.esperar("INSERT + DELETE pelo sync", [])

    def cenarios_relacionada(self, tabela: str, usadas: Sequence[str]) -> None:
        spec = TABELAS[tabela]
        ev, nro, ano = spec["evento"], spec["nro"], spec["ano"]
        self.log(tabela)
        comparadas = [c for c in usadas if c.casefold() not in (nro.casefold(), ano.casefold())]
        fora = [c["nome"] for c in self.cols[tabela]
                if c["nome"] not in usadas and "GENERATED" not in str(c["extra"]).upper()]
        onde = {nro: 7, ano: 2026}
        self.inserir(tabela, onde)
        self.esperar("INSERT", [dict(tabela=ev, operacao="I", chave="7/2026", nro=7, ano=2026,
                                     banco="OS_Atual")])
        for i, nome in enumerate(comparadas):
            self.alterar(tabela, {nome: _valor_teste(self._col(tabela, nome), i)}, onde)
        self.esperar(f"UPDATE em cada coluna comparada ({len(comparadas)})",
                     [dict(operacao="U", chave="7/2026")] * len(comparadas))
        for i, nome in enumerate(fora):
            self.alterar(tabela, {nome: _valor_teste(self._col(tabela, nome), i)}, onde)
        self.esperar(f"UPDATE em colunas fora da lista ({', '.join(fora) or 'nenhuma'})", [])
        self.cur.execute("SET @sagra_origem = 'sync'")
        self.alterar(tabela, {comparadas[0]: _valor_teste(self._col(tabela, comparadas[0]), 50)}, onde)
        self.cur.execute("SET @sagra_origem = NULL")
        self.esperar("UPDATE pelo sync", [])
        self.alterar(tabela, {nro: 5007}, onde)
        self.esperar("UPDATE muda de OS (2 eventos)", [
            dict(operacao="U", chave="5007/2026", chave_anterior="7/2026", banco="Papelaria"),
            dict(operacao="U", chave="7/2026", chave_anterior=None, nro=7, banco="OS_Atual"),
        ])
        self.excluir(tabela, {nro: 5007, ano: 2026})
        self.esperar("DELETE", [dict(operacao="D", chave="5007/2026", nro=5007, banco="Papelaria")])
        self.inserir(tabela, {nro: 8, ano: 2023})
        self.alterar(tabela, {comparadas[0]: _valor_teste(self._col(tabela, comparadas[0]), 60)},
                     {nro: 8, ano: 2023})
        self.excluir(tabela, {nro: 8, ano: 2023})
        self.esperar("INSERT/UPDATE/DELETE ano 2023", [])

    def medir(self, n: int = 300) -> Tuple[float, float]:
        """ms por UPDATE (autocommit) no andamento de teste: com e sem trigger."""
        t = "tabandamento"
        cod = "000092026-01"
        self.inserir(t, {"CodStatus": cod, "NroProtocoloLink": 9, "AnoProtocoloLink": 2026})

        def rodada(rotulo: str) -> float:
            ini = time.perf_counter()
            for i in range(n):
                self.alterar(t, {"Observaçao": f"{rotulo}{i}"}, {"CodStatus": cod})
            return (time.perf_counter() - ini) * 1000.0 / n

        com = rodada("c")
        self.cur.execute(f"DROP TRIGGER IF EXISTS {_q(nome_trigger(t, 'au', PREFIXO_TESTE))}")
        sem = rodada("s")
        self.novos_eventos()
        return com, sem


def cmd_testar(args) -> int:
    allowlists = ler_allowlists()
    conn = conectar(args.env)
    teste = Teste(conn)
    try:
        teste.cur.execute("SELECT VERSION(), DATABASE(), CURRENT_USER()")
        print("banco: %s / %s / %s" % teste.cur.fetchone())
        usadas = teste.preparar(allowlists)
        teste.cenarios_andamento()
        teste.cenarios_relacionada("tabprotocolos", usadas["tabprotocolos"])
        teste.cenarios_relacionada("tabdetalhesservico", usadas["tabdetalhesservico"])
        com, sem = teste.medir()
        print(f"tempo por UPDATE (autocommit): com trigger {com:.2f} ms, sem trigger {sem:.2f} ms")
    except Exception as exc:
        teste.falhas.append(f"erro: {exc}")
        print(f"ERRO: {exc}")
    finally:
        try:
            teste.cur.execute("SET @sagra_origem = NULL")
            teste.limpar()
            print("tabelas e triggers de teste removidos")
        except Exception as exc:
            teste.falhas.append(f"limpeza: {exc}")
            print(f"ERRO NA LIMPEZA (remover à mão as tabelas/triggers {PREFIXO_TESTE}*): {exc}")
        conn.close()
    print(f"\n{teste.ok} cenários ok, {len(teste.falhas)} falha(s)")
    for f in teste.falhas:
        print(f"  - {f}")
    return 1 if teste.falhas else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    grupo = parser.add_mutually_exclusive_group(required=True)
    grupo.add_argument("--gerar", action="store_true", help="escreve deploy/sql/create|drop_sync_triggers.sql")
    grupo.add_argument("--testar", action="store_true", help="testa em tabelas zz_trgteste_* e remove tudo")
    parser.add_argument("--env", help="caminho de um .env (DB_HOST, DB_USER, ...) em vez do config/.env")
    args = parser.parse_args()
    return cmd_gerar(args) if args.gerar else cmd_testar(args)


if __name__ == "__main__":
    raise SystemExit(main())
