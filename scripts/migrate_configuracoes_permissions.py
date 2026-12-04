"""Adiciona somente as permissões de Configurações; por padrão apenas simula.

DEV: python scripts/migrate_configuracoes_permissions.py --apply
Produção (exige autorização): use --production --config-dir <config do servidor> --apply.
Reexecutável: colunas existentes e permissões atribuídas são preservadas.
Recuperação: a versão anterior ignora as colunas novas; não é necessário removê-las.
"""
from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys

import pymysql
from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app" / "backend"))
from configuracoes_permissions import CONFIG_PERMISSION_KEYS


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--production", action="store_true")
    parser.add_argument("--config-dir", type=Path)
    args = parser.parse_args()

    if args.production:
        if args.config_dir is None:
            parser.error("Produção exige --config-dir com a configuração do servidor.")
        raw = json.loads((args.config_dir / "config.json").read_text(encoding="utf-8-sig"))
        env = dotenv_values(args.config_dir / ".env")
        mapping = {"host": "db_host", "port": "db_port", "user": "db_user", "password": "db_password", "database": "db_name"}
        cfg = {}
        for key, config_key in mapping.items():
            env_key = "DB_NAME" if key == "database" else "DB_" + key.upper()
            cfg[key] = env.get(env_key) or env.get("SAGRA_" + config_key.upper()) or raw.get(config_key)
        cfg["port"] = int(cfg["port"] or 3306)
        if cfg["host"] != "10.1.1.73":
            parser.error("O destino de produção deve ser 10.1.1.73.")
    else:
        if args.config_dir is not None:
            parser.error("--config-dir requer --production.")
        logging.getLogger().setLevel(logging.ERROR)
        from config_manager import config_manager
        cfg = config_manager.get_mysql_config()
        if cfg["host"] not in ("127.0.0.1", "localhost", "::1"):
            parser.error("DEV exige banco local; para produção use --production.")

    conn = pymysql.connect(
        **{key: cfg[key] for key in ("host", "port", "user", "password", "database")},
        charset="utf8mb4", autocommit=True, connect_timeout=8, read_timeout=30,
    )
    try:
        with conn.cursor() as cursor:
            pending = {}
            for table in ("ip_permissions", "user_permissions"):
                cursor.execute(
                    "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
                    "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s", (table,),
                )
                existing = {row[0] for row in cursor.fetchall()}
                if not existing:
                    raise RuntimeError(f"Tabela {table} não encontrada; migração interrompida.")
                pending[table] = [key for key in CONFIG_PERMISSION_KEYS if key not in existing]
            for table, missing in pending.items():
                if missing and args.apply:
                    cursor.execute("ALTER TABLE " + table + " " + ", ".join(
                        f"ADD COLUMN {key} TINYINT(1) NOT NULL DEFAULT 0" for key in missing
                    ))
                print(f"{cfg['host']} / {table}: {len(missing)} colunas " + ("adicionadas" if args.apply else "pendentes (simulação)"))
                if args.apply:
                    cursor.execute(
                        "SELECT COLUMN_NAME, COLUMN_DEFAULT FROM INFORMATION_SCHEMA.COLUMNS "
                        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=%s", (table,),
                    )
                    columns = {row[0]: str(row[1]) for row in cursor.fetchall()}
                    if not all(columns.get(key) == "0" for key in CONFIG_PERMISSION_KEYS):
                        raise RuntimeError(f"Falha na conferência de {table}.")
                    print(f"{len(CONFIG_PERMISSION_KEYS)} permissões verificadas com DEFAULT 0.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
