"""Antes de ligar CATALOGO_MDB_MODO=ativo: inativa na WEB os itens do catálogo da aba Sistema
que não existem em NENHUMA das 4 MDBs (docs/PLANO_SYNC_CADASTROS_SISTEMA_MDB.md, Fase 2).

Regra pedida: só cadastros NOVOS (feitos depois de ativar) vão para o Access; os que já
existem só na web não são gravados no MDB — ficam inativos.

- Não grava nada no Access: as MDBs são COPIADAS para uma pasta temporária e lidas só da cópia.
- No MySQL só faz ``UPDATE tabSystemCatalog SET Ativo = 0`` (nada é excluído), e só com
  ``--aplicar``. Sem ``--aplicar`` apenas lista o que faria.
- Itens já controlados pela fila (pendente / sincronizado / falhou) não são tocados.
- O nome é comparado como o Access compara (sem maiúsculas, sem espaços sobrando).

Uso:
  python scripts/inativar_catalogo_fora_mdb.py                 # simula
  python scripts/inativar_catalogo_fora_mdb.py --aplicar       # grava (Ativo = 0)
  python scripts/inativar_catalogo_fora_mdb.py --mdb-dir <pasta com cópias>
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "app" / "backend"
sys.path.insert(0, str(BACKEND))

_spec = importlib.util.spec_from_file_location("relatorio_cadastros_mdb", ROOT / "scripts" / "relatorio_cadastros_mdb.py")
rel = importlib.util.module_from_spec(_spec)
sys.modules["relatorio_cadastros_mdb"] = rel
_spec.loader.exec_module(rel)

from services.catalog_mdb_policy import POLITICAS, chave  # noqa: E402

PONTO = "inativa-fora-mdb"
# Estados controlados pela fila do módulo: não mexer.
ESTADOS_DA_FILA = ("pendente", "sincronizado", "falhou")


def escolher_inativacoes(catalogo: Sequence[Dict[str, Any]],
                         nomes_por_tabela: Dict[str, Dict[str, Sequence[str]]]) -> List[Dict[str, Any]]:
    """Itens ATIVOS do catálogo, de listas que existem no Access, ausentes de todas as bases.

    ``catalogo``: linhas de tabSystemCatalog (ID, Categoria, Rotulo, Ativo, EstadoAccess).
    ``nomes_por_tabela``: tabela MDB -> {base: [nomes]}.
    """
    chaves: Dict[str, set] = {}
    for pol in POLITICAS.values():
        por_base = nomes_por_tabela.get(pol.tabela) or {}
        chaves[pol.categoria] = {chave(n) for nomes in por_base.values() for n in nomes if chave(n)}
    saida = []
    for row in catalogo:
        cat = str(row.get("Categoria") or "").lower()
        if cat not in POLITICAS or not row.get("Ativo"):
            continue
        if row.get("EstadoAccess") in ESTADOS_DA_FILA:
            continue
        if not chaves.get(cat):
            # Sem leitura da tabela nas bases: não decide nada (nunca inativa às cegas).
            continue
        if chave(row.get("Rotulo")) in chaves[cat]:
            continue
        saida.append({"id": int(row["ID"]), "categoria": cat, "rotulo": row.get("Rotulo"),
                      "origem": row.get("Origem"), "estado_access": row.get("EstadoAccess")})
    return saida


def _ler_nomes(bases: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, List[str]]]:
    por_tabela: Dict[str, Dict[str, List[str]]] = {}
    for b, info in bases.items():
        linhas = rel.ler_listas_mdb(info["copia"])
        for lst in rel.LISTAS:
            por_tabela.setdefault(lst.tabela, {})[b] = [
                str(r.get(lst.coluna) or "") for r in linhas.get(lst.tabela, [])
            ]
    return por_tabela


def _conectar_mysql():
    import pymysql
    from config_manager import config_manager

    return pymysql.connect(
        host=config_manager.get("db_host"),
        port=int(config_manager.get("db_port") or 3306),
        user=config_manager.get("db_user"),
        password=config_manager.get("db_password") or "",
        database=config_manager.get("db_name"),
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=15,
        autocommit=False,
    )


def _ler_catalogo(cur) -> List[Dict[str, Any]]:
    cur.execute("SHOW COLUMNS FROM tabSystemCatalog LIKE 'EstadoAccess'")
    tem_estado = bool(cur.fetchall())
    campos = "ID, Categoria, Rotulo, Ativo, Origem" + (", EstadoAccess" if tem_estado else "")
    cur.execute(f"SELECT {campos} FROM tabSystemCatalog ORDER BY Categoria, Rotulo")
    return list(cur.fetchall())


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mdb-dir", help="pasta com cópias 'Sagra Base - *.mdb' (não copia de produção)")
    ap.add_argument("--origem-dir", default=rel.ORIGEM_PADRAO, help="pasta das MDBs de produção (só leitura)")
    ap.add_argument("--aplicar", action="store_true", help="grava Ativo = 0 no MySQL")
    ap.add_argument("--saida", help="arquivo JSON do registro (padrão: analise-clients-access/)")
    args = ap.parse_args(argv)

    temp: Optional[Path] = None
    try:
        if args.mdb_dir:
            bases = rel.localizar_copias(Path(args.mdb_dir))
        else:
            temp = Path(tempfile.mkdtemp(prefix="sagra_inativa_"))
            print("Copiando as MDBs (só leitura na origem)…", flush=True)
            bases = rel.copiar_mdbs(temp, Path(args.origem_dir))
        faltando = [b for b, _ in rel.BASES if b not in bases]
        if faltando:
            print(f"ERRO: faltam bases {faltando} — nada foi feito.")
            return 2
        nomes = _ler_nomes(bases)
    finally:
        if temp is not None:
            shutil.rmtree(temp, ignore_errors=True)

    conn = _conectar_mysql()
    try:
        cur = conn.cursor()
        conn.begin()
        catalogo = _ler_catalogo(cur)
        alvo = escolher_inativacoes(catalogo, nomes)
        print(f"\n{len(alvo)} item(ns) ativos do catálogo não existem em nenhuma MDB:")
        for a in alvo:
            print(f"  [{a['categoria']}] {a['rotulo']!r} (ID {a['id']}, origem {a['origem']}, estado {a['estado_access']})")
        aplicados = 0
        if args.aplicar and alvo:
            ids = [a["id"] for a in alvo]
            marcas = ", ".join(["%s"] * len(ids))
            aplicados = cur.execute(
                f"UPDATE tabSystemCatalog SET Ativo = 0, AtualizadoPorPonto = %s "
                f"WHERE Ativo = 1 AND ID IN ({marcas})",
                [PONTO, *ids],
            )
            conn.commit()
            print(f"\nInativados: {aplicados}. Nada foi excluído; no Access nada mudou.")
        else:
            conn.rollback()
            if alvo:
                print("\nSimulação: nada gravado. Use --aplicar para inativar.")
    finally:
        conn.close()

    saida = Path(args.saida) if args.saida else ROOT / "analise-clients-access" / (
        f"inativacao_catalogo_{datetime.now():%Y%m%d_%H%M%S}.json")
    saida.parent.mkdir(parents=True, exist_ok=True)
    saida.write_text(json.dumps({"aplicado": bool(args.aplicar), "inativados": aplicados, "itens": alvo},
                                ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"Registro: {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
