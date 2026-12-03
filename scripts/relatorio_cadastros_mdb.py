#!/usr/bin/env python3
"""
Fase 0 do plano docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md — relatório SÓ DE LEITURA.

Compara as listas de apoio (setor, situação, máquina, produto, papel, cor, formato,
categoria) entre as 4 MDBs do Access, o catálogo da aba Sistema (tabSystemCatalog) e os
valores já gravados em OS no MySQL. Gera um Markdown com as divergências e as decisões
pendentes, e um JSON para a Fase 1.

Segurança:
  - as MDBs de produção NUNCA são abertas: o script copia cada arquivo para uma pasta de
    trabalho e lê a cópia (pyodbc read-only; relacionamentos via DAO, também read-only);
  - o MySQL é lido numa transação READ ONLY.

Uso:
  python scripts/relatorio_cadastros_mdb.py
  python scripts/relatorio_cadastros_mdb.py --mdb-dir <pasta com cópias já feitas>
  python scripts/relatorio_cadastros_mdb.py --sem-mysql --sem-dao --saida relatorio.md
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "app" / "backend"

# Ordem = ordem de inclusão do plano (bases que validam primeiro, a que exibe por último).
BASES: Tuple[Tuple[str, str], ...] = (
    ("os_atual", "OS Atual"),
    ("papelaria", "Papelaria Atual"),
    ("papelaria_antiga", "Papelaria Antiga"),
    ("os_antiga", "OS AntigaCore"),
)

CARACTERES_PROIBIDOS = ("'", '"', "#", "[", "]", "|")


@dataclass(frozen=True)
class Lista:
    categoria: str          # chave em tabSystemCatalog.Categoria
    rotulo: str
    tabela: str             # tabela de apoio no MDB
    coluna: str             # coluna com o nome
    codigo: Optional[str]   # coluna de código/sequência (None se a PK é o nome)
    limite: int             # tamanho efetivo (menor entre a lista e o campo que referencia)
    uso_tabela: str         # onde o valor é gravado na OS (MySQL)
    uso_coluna: str
    uso_ano: str
    texto_livre: bool = False  # o campo da OS não é ligado à lista (sem integridade)


LISTAS: Tuple[Lista, ...] = (
    Lista("setor", "Setores", "tabSetor", "Setor", "SetorSeq", 20,
          "tabAndamento", "SetorLink", "AnoProtocoloLink"),
    # tabSituacao.Seq agrupa (1 Entrada, 2 demais, 11 Cancelado, 15 Entregue): não é código.
    Lista("situacao", "Situações", "tabSituacao", "Situacao", None, 50,
          "tabAndamento", "SituacaoLink", "AnoProtocoloLink"),
    Lista("maquina", "Máquinas", "tabMaquinas", "Maquina", None, 20,
          "tabDetalhesServico", "MaquinaLink", "AnoProtocoloLinkDet"),
    Lista("produto", "Produtos", "tabTipoPubModelos", "TipoPublicacaoLink", None, 30,
          "tabDetalhesServico", "TipoPublicacaoLink", "AnoProtocoloLinkDet"),
    Lista("categoria", "Categorias", "tabCategorias", "Categoria", None, 10,
          "tabProtocolos", "CategoriaLink", "AnoProtocolo"),
    Lista("papel", "Papel", "tabPapel", "Papel", "CodPapel", 20,
          "tabDetalhesServico", "PapelLink", "AnoProtocoloLinkDet", texto_livre=True),
    Lista("cor", "Cores", "tabCores", "Cor", "Cod", 16,
          "tabDetalhesServico", "Cores", "AnoProtocoloLinkDet", texto_livre=True),
    Lista("formato", "Formatos", "tabFormatos", "Formato", "CodFormato", 60,
          "tabDetalhesServico", "FormatoLink", "AnoProtocoloLinkDet", texto_livre=True),
)

TABELAS_RELACOES = {lst.tabela.lower() for lst in LISTAS}


# --------------------------------------------------------------------------- funções puras


def normalizar(valor: Any) -> str:
    return " ".join(str(valor or "").split())


def chave(valor: Any) -> str:
    """Como o Access compara textos: sem diferenciar maiúsculas e sem espaços sobrando."""
    return normalizar(valor).casefold()


def problemas_texto(valor: Any, limite: int) -> List[str]:
    bruto = "" if valor is None else str(valor)
    probs: List[str] = []
    if bruto != bruto.strip():
        probs.append("espaço nas pontas")
    if "  " in bruto.strip():
        probs.append("espaços repetidos")
    if len(normalizar(bruto)) > limite:
        probs.append(f"passa de {limite} caracteres")
    try:
        bruto.encode("cp1252")
    except UnicodeEncodeError:
        probs.append("caractere fora do cp1252")
    proibidos = [c for c in CARACTERES_PROIBIDOS if c in bruto]
    if proibidos:
        probs.append("caractere que quebra o VBA (" + " ".join(proibidos) + ")")
    return probs


def presenca(nomes_por_base: Dict[str, Sequence[str]]) -> List[Dict[str, Any]]:
    """Valores (por chave) que não estão em todas as bases, com as grafias encontradas."""
    bases = list(nomes_por_base)
    grafias: Dict[str, Dict[str, List[str]]] = {}
    for base, nomes in nomes_por_base.items():
        for nome in nomes:
            k = chave(nome)
            if not k:
                continue
            grafias.setdefault(k, {}).setdefault(str(nome), []).append(base)
    saida = []
    for k in sorted(grafias):
        por_grafia = grafias[k]
        tem = sorted({b for lst in por_grafia.values() for b in lst}, key=bases.index)
        falta = [b for b in bases if b not in tem]
        variantes = len(por_grafia) > 1
        if falta or variantes:
            saida.append({
                "valor": sorted(por_grafia, key=lambda g: -len(por_grafia[g]))[0],
                "tem": tem,
                "falta": falta,
                "grafias": {g: sorted(bs, key=bases.index) for g, bs in por_grafia.items()},
            })
    return saida


def conflitos_codigo(linhas_por_base: Dict[str, Sequence[Dict[str, Any]]], col_cod: str,
                     col_nome: str) -> List[Dict[str, Any]]:
    """Mesmo código com nomes diferentes entre as bases."""
    bases = list(linhas_por_base)
    por_cod: Dict[str, Dict[str, List[str]]] = {}
    for base, linhas in linhas_por_base.items():
        for linha in linhas:
            cod = linha.get(col_cod)
            if cod is None:
                continue
            cod_txt = str(int(cod)) if isinstance(cod, float) and cod.is_integer() else str(cod)
            por_cod.setdefault(cod_txt, {}).setdefault(normalizar(linha.get(col_nome)), []).append(base)
    saida = []
    for cod in sorted(por_cod, key=lambda c: (len(c), c)):
        nomes = por_cod[cod]
        if len({chave(n) for n in nomes}) > 1:
            saida.append({"codigo": cod,
                          "nomes": {n: sorted(bs, key=bases.index) for n, bs in nomes.items()}})
    return saida


def pares_renomeacao(linhas_por_base: Dict[str, Sequence[Dict[str, Any]]], col_cod: str,
                     col_nome: str) -> set:
    """Chaves de nomes envolvidos em renomeação no Access: mesmo código, nomes que nunca
    coexistem numa base (ex.: 'ap 75gr' → 'ap 75gr AA'). Não devem ser incluídos."""
    chaves_por_base = {b: {chave(r.get(col_nome)) for r in linhas} for b, linhas in linhas_por_base.items()}
    saida: set = set()
    for conf in conflitos_codigo(linhas_por_base, col_cod, col_nome):
        nomes = [chave(n) for n in conf["nomes"]]
        for i, x in enumerate(nomes):
            for y in nomes[i + 1:]:
                if not any(x in ks and y in ks for ks in chaves_por_base.values()):
                    saida.update((x, y))
    return saida


def catalogo_vs_mdb(catalogo: Sequence[Dict[str, Any]], nomes_por_base: Dict[str, Sequence[str]],
                    limite: int) -> List[Dict[str, Any]]:
    """Itens do catálogo web ausentes em alguma base ou com texto inválido para o Access."""
    chaves = {b: {chave(n) for n in nomes} for b, nomes in nomes_por_base.items()}
    saida = []
    for item in catalogo:
        rotulo = item.get("Rotulo")
        falta = [b for b, ks in chaves.items() if chave(rotulo) not in ks]
        probs = problemas_texto(rotulo, limite)
        if falta or probs:
            saida.append({
                "rotulo": rotulo,
                "ativo": bool(item.get("Ativo")),
                "origem": item.get("Origem"),
                "falta": falta,
                "problemas": probs,
            })
    return saida


def uso_fora_do_mdb(usados: Sequence[Dict[str, Any]], nomes_por_base: Dict[str, Sequence[str]]
                    ) -> List[Dict[str, Any]]:
    """Valores gravados em OS (MySQL) que não existem, exatamente, em nenhuma base.

    ``proximo`` aponta a grafia do MDB quando só muda maiúscula/espaço (ex.: 'SEDIR ').
    """
    exatos = {str(n) for nomes in nomes_por_base.values() for n in nomes}
    por_chave: Dict[str, str] = {}
    for nomes in nomes_por_base.values():
        for n in nomes:
            por_chave.setdefault(chave(n), str(n))
    saida = []
    for u in usados:
        v = u.get("valor")
        if v is None or str(v) in exatos:
            continue
        saida.append({
            "valor": str(v),
            "qtd": int(u.get("qtd") or 0),
            "ultimo_ano": u.get("ultimo_ano"),
            "proximo": por_chave.get(chave(v)),
        })
    saida.sort(key=lambda r: (-r["qtd"], r["valor"]))
    return saida


def problemas_nas_bases(nomes_por_base: Dict[str, Sequence[str]], limite: int) -> List[Dict[str, Any]]:
    vistos: Dict[str, Dict[str, Any]] = {}
    for base, nomes in nomes_por_base.items():
        for n in nomes:
            probs = problemas_texto(n, limite)
            if probs:
                vistos.setdefault(str(n), {"valor": str(n), "problemas": probs, "bases": []})["bases"].append(base)
    return sorted(vistos.values(), key=lambda r: r["valor"])


def analisar(lista: Lista, linhas_por_base: Dict[str, Sequence[Dict[str, Any]]],
             catalogo: Optional[Sequence[Dict[str, Any]]],
             usados: Optional[Sequence[Dict[str, Any]]]) -> Dict[str, Any]:
    nomes = {b: [r.get(lista.coluna) for r in linhas if r.get(lista.coluna) is not None]
             for b, linhas in linhas_por_base.items()}
    renomeados = (pares_renomeacao(linhas_por_base, lista.codigo, lista.coluna)
                  if (lista.texto_livre and lista.codigo) else set())
    pres = presenca(nomes)
    for p in pres:
        p["renomeacao"] = chave(p["valor"]) in renomeados
    return {
        "categoria": lista.categoria,
        "rotulo": lista.rotulo,
        "tabela": lista.tabela,
        "limite": lista.limite,
        "texto_livre": lista.texto_livre,
        "contagem": {b: len(v) for b, v in nomes.items()},
        "presenca": pres,
        "conflitos_codigo": conflitos_codigo(linhas_por_base, lista.codigo, lista.coluna) if lista.codigo else [],
        "problemas_bases": problemas_nas_bases(nomes, lista.limite),
        "catalogo": catalogo_vs_mdb(catalogo, nomes, lista.limite) if catalogo is not None else None,
        "uso_fora": uso_fora_do_mdb(usados, nomes) if usados is not None else None,
    }


def decisoes(resultados: Sequence[Dict[str, Any]]) -> List[str]:
    """Itens que precisam de decisão humana antes da Fase 1."""
    itens: List[str] = []
    for r in resultados:
        rot = r["rotulo"]
        faltas = [p for p in r["presenca"] if p["falta"] and len(p["grafias"]) == 1 and not p.get("renomeacao")]
        if faltas:
            itens.append(f"**{rot}** — incluir {len(faltas)} nome(s) nas bases onde faltam "
                         f"(seção {rot}, 'Faltando em alguma base'). Sugestão: incluir.")
        variantes = [p for p in r["presenca"] if len(p["grafias"]) > 1]
        if variantes:
            itens.append(f"**{rot}** — {len(variantes)} nome(s) com grafias diferentes entre as bases: "
                         "escolher a grafia oficial (renomear é proibido; só dá para incluir a que falta).")
        if r["conflitos_codigo"]:
            itens.append(f"**{rot}** — {len(r['conflitos_codigo'])} código(s) com nomes diferentes entre as bases. "
                         "Sugestão: não mexer (o vínculo é pelo nome); confirmar.")
        cat = [c for c in (r["catalogo"] or []) if c["falta"] and c["ativo"]]
        if cat:
            itens.append(f"**{rot}** — {len(cat)} item(ns) ativo(s) na web sem existir no Access: "
                         "incluir no Access ou desativar na web.")
        sem_par = [u for u in (r["uso_fora"] or []) if not u["proximo"]]
        if sem_par and not r["texto_livre"]:
            itens.append(f"**{rot}** — {len(sem_par)} valor(es) gravado(s) em OS sem nenhum equivalente no Access: "
                         "manter como histórico, corrigir no MySQL ou incluir no Access.")
        invalidos = [p for p in r["problemas_bases"]]
        if invalidos:
            itens.append(f"**{rot}** — {len(invalidos)} nome(s) já existentes no Access com texto problemático "
                         "(não serão alterados; só informativo).")
    return itens


def _bases_txt(bases: Iterable[str], nomes: Dict[str, str]) -> str:
    return ", ".join(nomes.get(b, b) for b in bases) or "—"


def _cel(v: Any) -> str:
    return str(v).replace("|", "\\|").replace("\n", " ")


def _rep(v: Any) -> str:
    """Mostra o valor com espaços visíveis nas pontas."""
    s = "" if v is None else str(v)
    return f"`{_cel(s)}`" if s == s.strip() and s else f"`{_cel(s)!r}`"


def montar_markdown(meta: Dict[str, Any], resultados: Sequence[Dict[str, Any]],
                    relacoes: Optional[Dict[str, List[Dict[str, Any]]]]) -> str:
    nomes = dict(BASES)
    ordem = [b for b, _ in BASES if b in meta["bases"]]
    L: List[str] = []
    L.append("# Relatório de cadastros — Access (MDB) × aba Sistema (web)")
    L.append("")
    L.append(f"Gerado em {meta['gerado_em']} por `scripts/relatorio_cadastros_mdb.py` "
             "(Fase 0 de `docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md`). Só leitura: as MDBs foram "
             "lidas de cópias; o MySQL numa transação READ ONLY.")
    L.append("")
    L.append("| Base | Arquivo de origem | Modificado na origem |")
    L.append("|---|---|---|")
    for b in ordem:
        info = meta["bases"][b]
        L.append(f"| {nomes[b]} | `{_cel(info.get('origem') or info['copia'])}` | {info.get('origem_mtime') or '—'} |")
    L.append("")
    L.append(f"MySQL: {'lido' if meta.get('mysql') else 'não lido (' + _cel(meta.get('mysql_erro') or '--sem-mysql') + ')'}. "
             f"Relacionamentos: {'lidos via DAO' if relacoes is not None else 'não lidos (' + _cel(meta.get('dao_erro') or '--sem-dao') + ')'}.")
    L.append("")

    L.append("## Decisões pendentes")
    L.append("")
    itens = decisoes(resultados)
    L.extend(f"{i}. {t}" for i, t in enumerate(itens, 1)) if itens else L.append("Nenhuma.")
    L.append("")

    if relacoes is not None:
        L.append("## Integridade referencial das listas (por base)")
        L.append("")
        L.append("| Lista → tabela da OS | " + " | ".join(nomes[b] for b in ordem) + " |")
        L.append("|---|" + "---|" * len(ordem))
        pares = sorted({(r["pai"], r["filho"], tuple(tuple(c) for c in r["campos"]))
                        for b in ordem for r in relacoes.get(b, [])})
        for pai, filho, campos in pares:
            celulas = []
            for b in ordem:
                rel = next((r for r in relacoes.get(b, []) if r["pai"] == pai and r["filho"] == filho), None)
                if rel is None:
                    celulas.append("—")
                elif not rel["impoe_ri"]:
                    celulas.append("sem RI")
                else:
                    celulas.append("RI" + (" + cascata update" if rel["cascata_update"] else "")
                                   + (" + cascata delete" if rel["cascata_delete"] else ""))
            campos_txt = ", ".join(f"{a}→{c}" for a, c in campos)
            L.append(f"| {pai} → {filho} ({campos_txt}) | " + " | ".join(celulas) + " |")
        L.append("")

    for r in resultados:
        L.append(f"## {r['rotulo']} — `{r['tabela']}` (limite efetivo {r['limite']})")
        L.append("")
        L.append("Linhas por base: " + ", ".join(f"{nomes[b]} {n}" for b, n in r["contagem"].items())
                 + (". Campo da OS é texto livre (sem integridade)." if r["texto_livre"] else "."))
        L.append("")
        faltas = [p for p in r["presenca"] if p["falta"] and len(p["grafias"]) == 1 and not p.get("renomeacao")]
        renom = [p for p in r["presenca"] if p.get("renomeacao")]
        if renom:
            L.append("**Renomeações no Access (mesmo código; não incluir)**")
            L.append("")
            L.append("| Nome | Existe em | Falta em |")
            L.append("|---|---|---|")
            for p in renom:
                L.append(f"| {_rep(p['valor'])} | {_bases_txt(p['tem'], nomes)} | {_bases_txt(p['falta'], nomes)} |")
            L.append("")
        if faltas:
            L.append("**Faltando em alguma base**")
            L.append("")
            L.append("| Nome | Existe em | Falta em |")
            L.append("|---|---|---|")
            for p in faltas:
                L.append(f"| {_rep(p['valor'])} | {_bases_txt(p['tem'], nomes)} | {_bases_txt(p['falta'], nomes)} |")
            L.append("")
        variantes = [p for p in r["presenca"] if len(p["grafias"]) > 1]
        if variantes:
            L.append("**Mesmo nome com grafias diferentes**")
            L.append("")
            L.append("| Grafias (bases) |")
            L.append("|---|")
            for p in variantes:
                L.append("| " + "; ".join(f"{_rep(g)} ({_bases_txt(bs, nomes)})" for g, bs in p["grafias"].items()) + " |")
            L.append("")
        if r["conflitos_codigo"]:
            L.append("**Mesmo código com nomes diferentes**")
            L.append("")
            L.append("| Código | Nomes (bases) |")
            L.append("|---|---|")
            for c in r["conflitos_codigo"]:
                L.append(f"| {c['codigo']} | " + "; ".join(f"{_rep(n)} ({_bases_txt(bs, nomes)})" for n, bs in c["nomes"].items()) + " |")
            L.append("")
        if r["catalogo"]:
            L.append("**Catálogo web (aba Sistema) × Access**")
            L.append("")
            L.append("| Item na web | Ativo | Origem | Falta em | Problemas |")
            L.append("|---|---|---|---|---|")
            for c in r["catalogo"]:
                L.append(f"| {_rep(c['rotulo'])} | {'sim' if c['ativo'] else 'não'} | {c['origem']} | "
                         f"{_bases_txt(c['falta'], nomes)} | {'; '.join(c['problemas']) or '—'} |")
            L.append("")
        if r["uso_fora"]:
            limite_linhas = 15 if r["texto_livre"] else 1000
            sem_par = [u for u in r["uso_fora"] if not u["proximo"]]
            com_par = [u for u in r["uso_fora"] if u["proximo"]]
            if sem_par:
                L.append(f"**Gravado em OS (MySQL) sem equivalente no Access** — {len(sem_par)} valor(es)"
                         + (f", mostrando os {limite_linhas} mais usados" if len(sem_par) > limite_linhas else ""))
                L.append("")
                L.append("| Valor | Linhas | Último ano |")
                L.append("|---|---|---|")
                for u in sem_par[:limite_linhas]:
                    L.append(f"| {_rep(u['valor'])} | {u['qtd']} | {u['ultimo_ano'] or '—'} |")
                L.append("")
            if com_par:
                L.append(f"**Variações de maiúscula/espaço** — {len(com_par)} valor(es). O Access compara sem "
                         "diferenciar maiúsculas e ignora espaço no fim, então a integridade aceita (informativo)"
                         + (f"; mostrando os {limite_linhas} mais usados" if len(com_par) > limite_linhas else ""))
                L.append("")
                L.append("| Valor gravado | Linhas | Último ano | Nome no Access |")
                L.append("|---|---|---|---|")
                for u in com_par[:limite_linhas]:
                    L.append(f"| {_rep(u['valor'])} | {u['qtd']} | {u['ultimo_ano'] or '—'} | {_rep(u['proximo'])} |")
                L.append("")
        if r["problemas_bases"]:
            L.append("**Nomes já existentes no Access com texto problemático** (informativo)")
            L.append("")
            L.append("| Nome | Problemas | Bases |")
            L.append("|---|---|---|")
            for p in r["problemas_bases"]:
                L.append(f"| {_rep(p['valor'])} | {'; '.join(p['problemas'])} | {_bases_txt(p['bases'], nomes)} |")
            L.append("")
        if not (faltas or renom or variantes or r["conflitos_codigo"] or r["catalogo"] or r["uso_fora"] or r["problemas_bases"]):
            L.append("Sem divergências.")
            L.append("")
    return "\n".join(L).rstrip() + "\n"


# --------------------------------------------------------------------------- leitura (IO)


# Pasta das bases de produção (a mesma de config_manager DEFAULTS). Não usa o config do DEV,
# que pode apontar para cópias locais (ex.: c:\_sagra).
ORIGEM_PADRAO = r"\\redecamara\DfsData\CGraf\ControleDeTrabalhos\BaseDeDados - SAGRA2"


def _caminhos_origem(origem_dir: Path) -> Dict[str, str]:
    return {b: str(origem_dir / f"Sagra Base - {nome}.mdb") for b, nome in BASES}


def copiar_mdbs(destino: Path, origem_dir: Path) -> Dict[str, Dict[str, Any]]:
    """Copia cada MDB de produção para ``destino``. Só lê os arquivos de origem."""
    destino.mkdir(parents=True, exist_ok=True)
    bases: Dict[str, Dict[str, Any]] = {}
    for b, origem in _caminhos_origem(origem_dir).items():
        src = Path(origem)
        dst = destino / src.name
        print(f"  copiando {src.name} …", flush=True)
        shutil.copy2(src, dst)
        bases[b] = {
            "copia": str(dst),
            "origem": str(src),
            "origem_mtime": datetime.fromtimestamp(src.stat().st_mtime).strftime("%d/%m/%Y %H:%M"),
        }
    return bases


def localizar_copias(pasta: Path) -> Dict[str, Dict[str, Any]]:
    bases: Dict[str, Dict[str, Any]] = {}
    for b, nome in BASES:
        arq = pasta / f"Sagra Base - {nome}.mdb"
        if arq.exists():
            bases[b] = {"copia": str(arq), "origem": None, "origem_mtime": None}
    if not bases:
        raise SystemExit(f"Nenhuma cópia 'Sagra Base - *.mdb' em {pasta}")
    return bases


def ler_listas_mdb(caminho: str) -> Dict[str, List[Dict[str, Any]]]:
    import pyodbc

    conn = pyodbc.connect(
        r"DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};DBQ=%s;ReadOnly=1;" % caminho,
        readonly=True, autocommit=True,
    )
    try:
        cur = conn.cursor()
        saida: Dict[str, List[Dict[str, Any]]] = {}
        for lst in LISTAS:
            cur.execute(f"SELECT * FROM [{lst.tabela}]")
            cols = [d[0] for d in cur.description]
            saida[lst.tabela] = [dict(zip(cols, row)) for row in cur.fetchall()]
        return saida
    finally:
        conn.close()


def ler_relacoes_dao(caminho: str) -> List[Dict[str, Any]]:
    import win32com.client  # pywin32

    eng = win32com.client.Dispatch("DAO.DBEngine.120")
    db = eng.OpenDatabase(caminho, False, True)  # não exclusivo, somente leitura
    try:
        rels = []
        for i in range(db.Relations.Count):
            r = db.Relations(i)
            if r.Table.lower() not in TABELAS_RELACOES:
                continue
            a = int(r.Attributes)
            rels.append({
                "pai": r.Table,
                "filho": r.ForeignTable,
                "campos": [[r.Fields(j).Name, r.Fields(j).ForeignName] for j in range(r.Fields.Count)],
                "impoe_ri": not (a & 2),
                "cascata_update": bool(a & 256),
                "cascata_delete": bool(a & 4096),
            })
        return rels
    finally:
        db.Close()


def ler_mysql() -> Tuple[Dict[str, List[Dict[str, Any]]], Dict[str, List[Dict[str, Any]]]]:
    """(catálogo por categoria, valores usados em OS por categoria) — transação READ ONLY."""
    sys.path.insert(0, str(BACKEND))
    import pymysql
    from config_manager import config_manager  # noqa: E402

    conn = pymysql.connect(
        host=config_manager.get("db_host"),
        port=int(config_manager.get("db_port") or 3306),
        user=config_manager.get("db_user"),
        password=config_manager.get("db_password") or "",
        database=config_manager.get("db_name"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=15,
        read_timeout=300,
    )
    try:
        cur = conn.cursor()
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        cur.execute("START TRANSACTION READ ONLY")
        catalogo: Dict[str, List[Dict[str, Any]]] = {lst.categoria: [] for lst in LISTAS}
        cur.execute("SHOW TABLES LIKE 'tabSystemCatalog'")
        if cur.fetchall():
            cur.execute("SELECT Categoria, Rotulo, Ativo, Origem FROM tabSystemCatalog ORDER BY Categoria, Rotulo")
            for row in cur.fetchall():
                if row["Categoria"] in catalogo:
                    catalogo[row["Categoria"]].append(row)
        usados: Dict[str, List[Dict[str, Any]]] = {}
        for lst in LISTAS:
            # Agrupa pelo valor EXATO (BINARY): a collation do MySQL ignora espaço no fim e
            # maiúsculas, e juntaria 'SEDIR' com 'SEDIR ' devolvendo qualquer um dos dois.
            # Dentro de um grupo binário todos os valores são idênticos, então MIN() é exato.
            col, tab = f"`{lst.uso_coluna}`", f"`{lst.uso_tabela}`"
            try:
                cur.execute(
                    f"SELECT MIN({col}) AS valor, COUNT(*) AS qtd, MAX(`{lst.uso_ano}`) AS ultimo_ano "
                    f"FROM {tab} WHERE {col} IS NOT NULL GROUP BY BINARY {col}"
                )
            except Exception:
                cur.execute(
                    f"SELECT MIN({col}) AS valor, COUNT(*) AS qtd, NULL AS ultimo_ano "
                    f"FROM {tab} WHERE {col} IS NOT NULL GROUP BY BINARY {col}"
                )
            usados[lst.categoria] = list(cur.fetchall())
        conn.rollback()
        return catalogo, usados
    finally:
        conn.close()


def _padrao_saida() -> Path:
    # analise-clients-access/ fica fora do git: o relatório traz dados de produção.
    return ROOT / "analise-clients-access" / "RELATORIO_CADASTROS_MDB.md"


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mdb-dir", type=Path, help="Pasta com cópias 'Sagra Base - *.mdb' já feitas (não copia de novo)")
    ap.add_argument("--origem-dir", type=Path, default=Path(ORIGEM_PADRAO),
                    help="Pasta das MDBs de produção (só são copiadas, nunca abertas)")
    ap.add_argument("--pasta-trabalho", type=Path, help="Onde copiar as MDBs (padrão: pasta temporária)")
    ap.add_argument("--manter-copias", action="store_true", help="Não apagar as cópias ao terminar")
    ap.add_argument("--sem-mysql", action="store_true")
    ap.add_argument("--sem-dao", action="store_true", help="Não ler os relacionamentos (requer pywin32 + Access)")
    ap.add_argument("--saida", type=Path, default=_padrao_saida())
    args = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    temporaria: Optional[Path] = None
    meta: Dict[str, Any] = {"gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M"), "bases": {}}
    relacoes: Optional[Dict[str, List[Dict[str, Any]]]] = None
    try:
        if args.mdb_dir:
            bases = localizar_copias(args.mdb_dir)
        else:
            pasta = args.pasta_trabalho or Path(tempfile.mkdtemp(prefix="sagra_cadastros_"))
            if not args.pasta_trabalho and not args.manter_copias:
                temporaria = pasta
            print(f"Copiando MDBs de {args.origem_dir} para {pasta} (as originais não são abertas)")
            bases = copiar_mdbs(pasta, args.origem_dir)
        meta["bases"] = bases

        print("Lendo listas das cópias …", flush=True)
        listas_por_base = {b: ler_listas_mdb(info["copia"]) for b, info in bases.items()}

        if not args.sem_dao:
            try:
                relacoes = {b: ler_relacoes_dao(info["copia"]) for b, info in bases.items()}
            except Exception as exc:  # pywin32/DAO ausente: o resto do relatório continua
                meta["dao_erro"] = f"{exc.__class__.__name__}: {exc}"[:200]
                print(f"  relacionamentos não lidos: {meta['dao_erro']}")
    finally:
        if temporaria is not None:
            shutil.rmtree(temporaria, ignore_errors=True)

    catalogo = usados = None
    if not args.sem_mysql:
        try:
            print("Lendo MySQL (READ ONLY) …", flush=True)
            catalogo, usados = ler_mysql()
            meta["mysql"] = True
        except Exception as exc:
            meta["mysql_erro"] = f"{exc.__class__.__name__}: {exc}"[:200]
            print(f"  MySQL não lido: {meta['mysql_erro']}")

    resultados = [
        analisar(
            lst,
            {b: listas_por_base[b][lst.tabela] for b, _ in BASES if b in listas_por_base},
            catalogo.get(lst.categoria) if catalogo is not None else None,
            usados.get(lst.categoria) if usados is not None else None,
        )
        for lst in LISTAS
    ]

    args.saida.parent.mkdir(parents=True, exist_ok=True)
    args.saida.write_text(montar_markdown(meta, resultados, relacoes), encoding="utf-8")
    json_path = args.saida.with_suffix(".json")
    json_path.write_text(json.dumps({"meta": meta, "relacoes": relacoes, "listas": resultados},
                                    ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"Relatório: {args.saida}")
    print(f"Dados (Fase 1): {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
