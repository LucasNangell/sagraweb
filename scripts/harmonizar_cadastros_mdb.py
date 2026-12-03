#!/usr/bin/env python3
"""
Fase 1 do plano docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md — harmonizar as listas de apoio das
4 MDBs do Access, SÓ INCLUINDO o que falta em cada base.

Regras (invariantes):
  - nunca DELETE, nunca UPDATE de linha existente, nunca renomear ou renumerar;
  - um nome que falta numa base é copiado da linha de outra base (preferência: OS AntigaCore,
    OS Atual, Papelaria Atual, Papelaria Antiga). Código/sequência próprio (CodPapel, Cod,
    CodFormato, SetorSeq) = máximo DA PRÓPRIA BASE + 1; ProxSetor = 0; demais campos copiados;
  - papel/cor/formato (texto livre, sem integridade): pares de RENOMEAÇÃO — mesmo código com
    nomes diferentes que nunca coexistem numa base (ex.: 'ap 75gr' → 'ap 75gr AA') — não são
    incluídos, para não ressuscitar no Access um item renomeado;
  - ordem das bases: OS Atual, Papelaria Atual, Papelaria Antiga e por último OS AntigaCore
    (a que o cliente Access exibe). Uma transação por base; falha numa base interrompe as
    seguintes; cada inclusão é rechecada dentro da transação (idempotente).

Modos:
  (padrão)            só mostra o plano (abre as MDBs só para leitura)
  --ensaio            copia as 4 MDBs para uma pasta de trabalho, aplica nas CÓPIAS, verifica
                      integridade (linhas antigas intactas, relacionamentos, RI aceitando os
                      novos nomes e recusando nome inexistente) e mostra as consultas do Access
  --aplicar --confirmar-producao --backup-dir <pasta>
                      faz backup das 4 MDBs e aplica nas bases de PRODUÇÃO
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent))
import relatorio_cadastros_mdb as rel  # noqa: E402

PREFERENCIA_ORIGEM = ("os_antiga", "os_atual", "papelaria", "papelaria_antiga")
ORDEM_APLICACAO = tuple(b for b, _ in rel.BASES)  # os_atual, papelaria, papelaria_antiga, os_antiga
NOMES = dict(rel.BASES)
LISTAS_ALVO = tuple(lst for lst in rel.LISTAS if lst.categoria != "categoria")
# Coluna de código/sequência própria de cada base (recebe máx + 1). Os demais campos são copiados.
CODIGO_PROPRIO = {"tabSetor": "SetorSeq", "tabPapel": "CodPapel", "tabCores": "Cod", "tabFormatos": "CodFormato"}
ZERAR = {"tabSetor": ("ProxSetor",)}
# Onde testar a integridade referencial no ensaio: tabela de apoio -> (tabela da OS, coluna, PK)
TESTE_RI = {
    "tabSetor": ("tabAndamento", "SetorLink", ("CodStatus",)),
    "tabSituacao": ("tabAndamento", "SituacaoLink", ("CodStatus",)),
    "tabMaquinas": ("tabDetalhesServico", "MaquinaLink", ("NroProtocoloLinkDet", "AnoProtocoloLinkDet")),
    "tabTipoPubModelos": ("tabDetalhesServico", "TipoPublicacaoLink", ("NroProtocoloLinkDet", "AnoProtocoloLinkDet")),
}
ERROS_BLOQUEIO = ("3218", "3260", "3188", "3197", "-1036", "3045", "3051")


# --------------------------------------------------------------------------- planejamento (puro)


pares_renomeacao = rel.pares_renomeacao


def planejar(linhas_por_base: Dict[str, Dict[str, List[Dict[str, Any]]]]) -> Dict[str, List[Dict[str, Any]]]:
    """{base: [{tabela, coluna, nome, origem, linha_origem}]} — o que incluir em cada base."""
    plano: Dict[str, List[Dict[str, Any]]] = {b: [] for b in linhas_por_base}
    pulados: List[Dict[str, Any]] = []
    for lst in LISTAS_ALVO:
        por_base = {b: tabs[lst.tabela] for b, tabs in linhas_por_base.items()}
        renomeados = pares_renomeacao(por_base, lst.codigo, lst.coluna) if (lst.texto_livre and lst.codigo) else set()
        chaves = {b: {rel.chave(r.get(lst.coluna)) for r in linhas} for b, linhas in por_base.items()}
        todas: Dict[str, Tuple[str, Dict[str, Any]]] = {}
        for b in PREFERENCIA_ORIGEM:
            for r in por_base.get(b, []):
                k = rel.chave(r.get(lst.coluna))
                if k and k not in todas:
                    todas[k] = (b, r)
        for k in sorted(todas):
            origem, linha = todas[k]
            faltam = [b for b in ORDEM_APLICACAO if b in chaves and k not in chaves[b]]
            if not faltam:
                continue
            if k in renomeados:
                pulados.append({"tabela": lst.tabela, "nome": linha.get(lst.coluna), "motivo": "renomeação (mesmo código)",
                                "faltam": faltam})
                continue
            for b in faltam:
                plano[b].append({"tabela": lst.tabela, "coluna": lst.coluna, "nome": linha.get(lst.coluna),
                                 "origem": origem, "linha_origem": linha})
    plano["_pulados"] = pulados  # type: ignore[assignment]
    return plano


def montar_linha(tabela: str, linha_origem: Dict[str, Any], colunas_destino: Sequence[str],
                 proximo_codigo: Optional[int]) -> Dict[str, Any]:
    nova = {c: linha_origem.get(c) for c in colunas_destino if c in linha_origem}
    cod = CODIGO_PROPRIO.get(tabela)
    if cod and cod in colunas_destino:
        nova[cod] = proximo_codigo
    for c in ZERAR.get(tabela, ()):
        if c in colunas_destino:
            nova[c] = 0
    return nova


# --------------------------------------------------------------------------- IO


def _conectar(caminho: str, leitura: bool):
    import pyodbc

    if leitura:
        return pyodbc.connect(r"DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};DBQ=%s;ReadOnly=1;" % caminho,
                              readonly=True, autocommit=True)
    conn = pyodbc.connect(r"DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};DBQ=%s;Exclusive=0;" % caminho,
                          autocommit=False, timeout=30)
    return conn


def ler_tabelas(caminho: str) -> Dict[str, List[Dict[str, Any]]]:
    return rel.ler_listas_mdb(caminho)


def _colunas(cur, tabela: str) -> List[str]:
    cur.execute(f"SELECT TOP 1 * FROM [{tabela}]")
    cols = [d[0] for d in cur.description]
    cur.fetchall()
    return cols


def aplicar_base(caminho: str, itens: Sequence[Dict[str, Any]], tentativas: int = 4) -> List[Dict[str, Any]]:
    """Inclui ``itens`` numa base, numa transação. Devolve as linhas efetivamente inseridas."""
    ultimo_erro: Optional[Exception] = None
    for tentativa in range(1, tentativas + 1):
        conn = None
        try:
            conn = _conectar(caminho, leitura=False)
            cur = conn.cursor()
            inseridas: List[Dict[str, Any]] = []
            proximo: Dict[str, int] = {}
            for item in itens:
                tabela, coluna, nome = item["tabela"], item["coluna"], item["nome"]
                cur.execute(f"SELECT COUNT(*) FROM [{tabela}] WHERE [{coluna}] = ?", (nome,))
                if int(cur.fetchone()[0]) > 0:
                    continue  # já existe (idempotente)
                cols = _colunas(cur, tabela)
                cod = CODIGO_PROPRIO.get(tabela)
                if cod and tabela not in proximo:
                    cur.execute(f"SELECT MAX([{cod}]) FROM [{tabela}]")
                    proximo[tabela] = int(cur.fetchone()[0] or 0) + 1
                nova = montar_linha(tabela, item["linha_origem"], cols, proximo.get(tabela))
                campos = list(nova)
                cur.execute(
                    f"INSERT INTO [{tabela}] (" + ", ".join(f"[{c}]" for c in campos) + ") VALUES ("
                    + ", ".join("?" for _ in campos) + ")",
                    tuple(nova[c] for c in campos),
                )
                if cod:
                    proximo[tabela] += 1
                inseridas.append({"tabela": tabela, "linha": nova})
            for ins in inseridas:  # confere antes do commit
                col = next(i["coluna"] for i in itens if i["tabela"] == ins["tabela"])
                cur.execute(f"SELECT COUNT(*) FROM [{ins['tabela']}] WHERE [{col}] = ?", (ins["linha"][col],))
                if int(cur.fetchone()[0]) != 1:
                    raise RuntimeError(f"conferência falhou: {ins['tabela']} {ins['linha'][col]!r}")
            conn.commit()
            return inseridas
        except Exception as exc:
            ultimo_erro = exc
            if conn is not None:
                try:
                    conn.rollback()
                except Exception:
                    pass
            if tentativa < tentativas and any(c in str(exc) for c in ERROS_BLOQUEIO):
                espera = 10 * tentativa
                print(f"    base ocupada ({exc.__class__.__name__}); nova tentativa em {espera}s")
                time.sleep(espera)
                continue
            raise
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
    raise RuntimeError(f"falhou após {tentativas} tentativas: {ultimo_erro}")


def _json(v: Any) -> Any:
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def verificar(antes: Dict[str, Dict[str, List[Dict[str, Any]]]], depois: Dict[str, Dict[str, List[Dict[str, Any]]]],
              inseridas: Dict[str, List[Dict[str, Any]]]) -> List[str]:
    """Linhas antigas intactas e só as linhas planejadas a mais. Devolve a lista de problemas."""
    problemas: List[str] = []

    def assinatura(r):
        return tuple(sorted((k, repr(_json(v))) for k, v in r.items()))

    for b in antes:
        for lst in rel.LISTAS:
            t = lst.tabela
            sobra = [(assinatura(r), r) for r in depois[b][t]]
            for r in antes[b][t]:
                s = assinatura(r)
                idx = next((i for i, (sd, _) in enumerate(sobra) if sd == s), None)
                if idx is None:
                    problemas.append(f"{NOMES[b]} {t}: linha antiga alterada/sumiu: {r}")
                else:
                    sobra.pop(idx)
            esperadas = sorted(rel.chave(i["linha"][lst.coluna]) for i in inseridas.get(b, []) if i["tabela"] == t)
            novas = sorted(rel.chave(r.get(lst.coluna)) for _, r in sobra)
            if len(sobra) != len(esperadas):
                problemas.append(f"{NOMES[b]} {t}: {len(sobra)} linha(s) nova(s), esperadas {len(esperadas)}")
            elif novas != esperadas:
                problemas.append(f"{NOMES[b]} {t}: linhas novas diferentes do plano: {novas} × {esperadas}")
    return problemas


def testar_ri(caminho: str, inseridas: Sequence[Dict[str, Any]], relacoes: Sequence[Dict[str, Any]]) -> List[str]:
    """Só em CÓPIA: dentro de uma transação desfeita, grava cada nome novo numa OS existente
    (deve aceitar) e um nome inexistente (deve recusar onde há RI)."""
    resultados: List[str] = []
    com_ri = {(r["pai"].lower(), r["filho"].lower()) for r in relacoes if r["impoe_ri"]}
    conn = _conectar(caminho, leitura=False)
    try:
        cur = conn.cursor()
        testados = set()
        for ins in inseridas:
            t = ins["tabela"]
            if t not in TESTE_RI:
                continue
            filho, col, pk = TESTE_RI[t]
            lst = next(x for x in rel.LISTAS if x.tabela == t)
            valor = ins["linha"][lst.coluna]
            cur.execute(f"SELECT TOP 1 {', '.join('[' + p + ']' for p in pk)} FROM [{filho}]")
            alvo = cur.fetchone()
            if alvo is None:
                continue
            where = " AND ".join(f"[{p}] = ?" for p in pk)
            cur.execute(f"UPDATE [{filho}] SET [{col}] = ? WHERE {where}", (valor, *alvo))
            resultados.append(f"OK  {t}: {filho}.{col} = {valor!r} aceito")
            if (t.lower(), filho.lower()) in com_ri and t not in testados:
                testados.add(t)
                try:
                    cur.execute(f"UPDATE [{filho}] SET [{col}] = ? WHERE {where}", ("ZZ-NAO-EXISTE", *alvo))
                    resultados.append(f"ERRO {t}: valor inexistente foi ACEITO (RI não está valendo)")
                except Exception as exc:
                    resultados.append(f"OK  {t}: valor inexistente recusado pela RI ({str(exc)[:60]}…)")
    except Exception as exc:
        resultados.append(f"ERRO teste RI: {exc}")
    finally:
        try:
            conn.rollback()
        finally:
            conn.close()
    return resultados


CONSULTAS_ACCESS = {
    # SQL das caixas do cliente Access (export em analise-clients-access/.../queries e forms)
    "comboSetor": "SELECT tabSetor.Setor, tabSetor.SetorSeq FROM tabSetor ORDER BY tabSetor.SetorSeq",
    "consSituacao": "SELECT Situacao FROM tabSituacao WHERE Ocultar=False ORDER BY Seq, Situacao",
    "consMaquinas": "SELECT Maquina FROM tabMaquinas ORDER BY Seq, Maquina",
    "consTipoDeImpressos": "SELECT TipoPublicacaoLink FROM tabTipoPubModelos ORDER BY Seq, TipoPublicacaoLink",
    "consPapel": "SELECT Papel FROM tabPapel ORDER BY Papel, Disponivel, Disponibilidade, Seq",
    "comboFormato": "SELECT Formato FROM tabFormatos ORDER BY Seq, Formato",
    "tabCores": "SELECT Cor FROM tabCores",
}


def consultas_access(caminho: str) -> Dict[str, List[str]]:
    conn = _conectar(caminho, leitura=True)
    try:
        cur = conn.cursor()
        out = {}
        for nome, sql in CONSULTAS_ACCESS.items():
            cur.execute(sql)
            out[nome] = [str(r[0]) for r in cur.fetchall()]
        return out
    finally:
        conn.close()


def comparar_consultas(antes: Dict[str, List[str]], depois: Dict[str, List[str]]) -> List[str]:
    """As consultas do Access devem só ganhar itens; a ordem dos setores (posicional) não muda."""
    problemas = []
    for nome in antes:
        perdidos = [v for v in antes[nome] if v not in depois[nome]]
        if perdidos:
            problemas.append(f"{nome}: itens sumiram {perdidos}")
    if depois["comboSetor"][: len(antes["comboSetor"])] != antes["comboSetor"]:
        problemas.append("comboSetor: posições dos setores existentes mudaram")
    return problemas


# --------------------------------------------------------------------------- execução


def _imprimir_plano(plano) -> None:
    total = 0
    for b in ORDEM_APLICACAO:
        itens = plano.get(b, [])
        total += len(itens)
        print(f"\n{NOMES[b]}: {len(itens)} inclusão(ões)")
        for i in itens:
            print(f"   + {i['tabela']:18s} {i['nome']!r}  (copiado de {NOMES[i['origem']]})")
    if plano["_pulados"]:
        print("\nNão incluídos (renomeação no Access — não mexer):")
        for p in plano["_pulados"]:
            print(f"   = {p['tabela']:18s} {p['nome']!r}  falta em {', '.join(NOMES[b] for b in p['faltam'])}")
    print(f"\nTotal: {total} inclusão(ões); nenhuma exclusão ou alteração.")


def executar(dir_bases: Path, escrever: bool, ensaio: bool, log_path: Path) -> int:
    caminhos = {b: str(dir_bases / f"Sagra Base - {nome}.mdb") for b, nome in rel.BASES}
    for b, c in caminhos.items():
        if not Path(c).exists():
            print(f"Base não encontrada: {c}")
            return 2
    print("Lendo listas …")
    antes = {b: ler_tabelas(c) for b, c in caminhos.items()}
    consultas_antes = consultas_access(caminhos["os_antiga"])
    plano = planejar(antes)
    _imprimir_plano(plano)
    if not escrever:
        return 0

    relacoes_antes = {b: rel.ler_relacoes_dao(c) for b, c in caminhos.items()}
    inseridas: Dict[str, List[Dict[str, Any]]] = {}
    registro: Dict[str, Any] = {"inicio": datetime.now().isoformat(), "bases": caminhos, "inseridas": inseridas}
    try:
        for b in ORDEM_APLICACAO:
            itens = plano.get(b, [])
            if not itens:
                inseridas[b] = []
                continue
            print(f"\nAplicando em {NOMES[b]} …")
            inseridas[b] = aplicar_base(caminhos[b], itens)
            print(f"   {len(inseridas[b])} linha(s) incluída(s) e conferida(s)")
    finally:
        registro["fim"] = datetime.now().isoformat()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.write_text(json.dumps(registro, ensure_ascii=False, indent=1, default=_json), encoding="utf-8")
        print(f"\nRegistro: {log_path}")

    print("\nVerificando …")
    depois = {b: ler_tabelas(c) for b, c in caminhos.items()}
    problemas = verificar(antes, depois, inseridas)
    relacoes_depois = {b: rel.ler_relacoes_dao(c) for b, c in caminhos.items()}
    if relacoes_depois != relacoes_antes:
        problemas.append("relacionamentos mudaram")
    problemas += comparar_consultas(consultas_antes, consultas_access(caminhos["os_antiga"]))
    sobra = planejar(depois)
    if any(sobra.get(b) for b in ORDEM_APLICACAO):
        problemas.append("ainda há inclusões pendentes após aplicar")
    if ensaio:
        print("\nTeste de integridade referencial (transação desfeita, só nas cópias):")
        for b in ORDEM_APLICACAO:
            for linha in testar_ri(caminhos[b], inseridas.get(b, []), relacoes_depois[b]):
                print(f"   {NOMES[b]}: {linha}")
                if linha.startswith("ERRO"):
                    problemas.append(f"{NOMES[b]}: {linha}")
        depois2 = {b: ler_tabelas(c) for b, c in caminhos.items()}
        if depois2 != depois:
            problemas.append("teste de RI deixou alteração nas listas")
    if problemas:
        print("\nPROBLEMAS:")
        for p in problemas:
            print("   -", p)
        return 1
    print("\nOK: só inclusões; linhas existentes, relacionamentos e consultas do Access intactos; "
          "nenhuma pendência restante.")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--origem-dir", type=Path, default=Path(rel.ORIGEM_PADRAO))
    ap.add_argument("--ensaio", action="store_true")
    ap.add_argument("--pasta-trabalho", type=Path)
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--confirmar-producao", action="store_true")
    ap.add_argument("--backup-dir", type=Path)
    ap.add_argument("--log", type=Path)
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    log = args.log or (rel.ROOT / "analise-clients-access" / f"harmonizacao_{'ensaio' if args.ensaio else 'producao'}_{ts}.json")

    if args.ensaio:
        pasta = args.pasta_trabalho or Path(tempfile.mkdtemp(prefix="sagra_harmonizar_"))
        print(f"Ensaio: copiando as MDBs para {pasta}")
        rel.copiar_mdbs(pasta, args.origem_dir)
        try:
            return executar(pasta, escrever=True, ensaio=True, log_path=log)
        finally:
            if not args.pasta_trabalho:
                shutil.rmtree(pasta, ignore_errors=True)

    if args.aplicar:
        if not (args.confirmar_producao and args.backup_dir):
            print("Produção exige --confirmar-producao e --backup-dir.")
            return 2
        destino = args.backup_dir / f"cadastros_mdb_{ts}"
        print(f"Backup das 4 MDBs em {destino}")
        info = rel.copiar_mdbs(destino, args.origem_dir)
        for b, i in info.items():
            if Path(i["copia"]).stat().st_size != Path(i["origem"]).stat().st_size:
                print(f"Backup de {NOMES[b]} com tamanho diferente da origem — abortado.")
                return 2
        return executar(args.origem_dir, escrever=True, ensaio=False, log_path=log)

    # Só o plano: lê de cópias, como o relatório (as bases de produção não são abertas).
    pasta = Path(tempfile.mkdtemp(prefix="sagra_harmonizar_plano_"))
    try:
        rel.copiar_mdbs(pasta, args.origem_dir)
        return executar(pasta, escrever=False, ensaio=False, log_path=log)
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
