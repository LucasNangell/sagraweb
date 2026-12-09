"""
Detecção e execução segura de exclusão de OS (MDB → MySQL).

MDB é a única autoridade de exclusão de OS: o protocolo nunca é apagado no Access.
Única escrita no Access: a remoção de andamentos órfãos (tabAndamento sem
tabProtocolos) de uma OS que o próprio sync já confirmou como excluída no Access
(tombstone em deleted_os) — ver OsDeleteManager.cleanup_orphan_andamentos.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from sync_policy import (
    OS_DELETE_AUDIT_GRACE_SECONDS,
    OS_DELETE_AUTO_LIMIT,
    OS_DELETE_DWELL_SECONDS,
    OS_DELETE_MIN_CONFIRM,
    OS_DELETE_VOLUME_DROP_PCT,
    OS_MIN_YEAR,
    OS_ORPHAN_CLEANUP_ENABLED,
    OS_ORPHAN_MAX_ANDAMENTOS_PER_OS,
    OS_ORPHAN_OS_PER_RUN,
    OS_ORPHAN_SAFETY_MAX_OS,
    OS_ORPHAN_SCAN_INTERVAL_SECONDS,
    effective_os_delete_policy,
)

ORPHAN_MOTIVO = "Andamento orfao de OS excluida no Access"
ORPHAN_BACKUP_ORIGEM = "ORPHAN_CLEANUP"

logger = logging.getLogger(__name__)

OsKey = Tuple[int, int]


class OsDeletePhaseResult:
    def __init__(self) -> None:
        self.aborted = False
        self.abort_reason: Optional[str] = None
        self.candidates = 0
        self.pending = 0
        self.quarantined = 0
        self.executed = 0
        self.skipped_grace = 0
        self.skipped_present = 0
        self.released = 0
        self.volume_alert = False
        self.orphans_mysql = 0
        self.orphans_mdb = 0

    def as_dict(self) -> Dict[str, Any]:
        return {
            "aborted": self.aborted,
            "abort_reason": self.abort_reason,
            "candidates": self.candidates,
            "pending": self.pending,
            "quarantined": self.quarantined,
            "executed": self.executed,
            "skipped_grace": self.skipped_grace,
            "skipped_present": self.skipped_present,
            "released": self.released,
            "volume_alert": self.volume_alert,
            "orphans_mysql": self.orphans_mysql,
            "orphans_mdb": self.orphans_mdb,
        }


def _os_content_hash(protocolo: Optional[Dict], detalhes: Optional[Dict]) -> str:
    parts = []
    for label, row in (("P", protocolo or {}), ("D", detalhes or {})):
        for k in sorted(row.keys()):
            if k.lower() in ("id", "datasincronizacao", "origemmdb", "hashregistro"):
                continue
            if str(k).startswith("email_pt_"):
                continue
            parts.append(f"{label}.{k}={row.get(k)}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def _andamento_content_hash(andamento: Dict) -> str:
    content_fields = [
        str(andamento.get("SituacaoLink", "")),
        str(andamento.get("SetorLink", "")),
        str(andamento.get("Data", "")),
        str(andamento.get("UltimoStatus", "")),
        str(andamento.get("Observaçao", "")),
        str(andamento.get("Ponto", "")),
    ]
    return hashlib.sha256("|".join(content_fields).encode("utf-8")).hexdigest()


class OsDeleteManager:
    """
    Fase de exclusão de OS no ciclo do sync.

    sync: objeto com conn_mgr, logger (SyncLogger), e opcionalmente _svc_log.
    """

    def __init__(self, sync: Any) -> None:
        self.sync = sync
        self.log = getattr(sync, "_svc_log", None) or logger

    def _mysql(self):
        mgr = self.sync.conn_mgr
        try:
            conn = mgr.get_mysql()
            # Detecta conexão corrompida por uso concorrente (BG_SYNC vs ciclo)
            if hasattr(conn, "ping"):
                conn.ping(reconnect=True, attempts=1, delay=0)
            elif hasattr(conn, "is_connected") and not conn.is_connected():
                raise RuntimeError("mysql disconnected")
            return conn
        except Exception:
            invalidate = getattr(mgr, "invalidate_mysql", None)
            if callable(invalidate):
                invalidate()
            return mgr.get_mysql()

    def _log_info(self, msg: str, *args) -> None:
        try:
            self.log.info(msg, *args)
        except TypeError:
            self.log.info(msg % args if args else msg)

    def _log_warning(self, msg: str, *args) -> None:
        try:
            self.log.warning(msg, *args)
        except TypeError:
            self.log.warning(msg % args if args else msg)

    def _log_error(self, msg: str, *args) -> None:
        try:
            self.log.error(msg, *args)
        except TypeError:
            self.log.error(msg % args if args else msg)

    # ------------------------------------------------------------------
    # Leitura MDB
    # ------------------------------------------------------------------

    def read_mdb_os_keys(self) -> Optional[Dict[OsKey, str]]:
        """
        Lê (nro, ano) → origem dos dois MDBs (ano >= OS_MIN_YEAR).
        Retorna None em qualquer falha ODBC (fail-closed).
        """
        result: Dict[OsKey, str] = {}
        sources = (
            ("OS_Atual", self.sync.conn_mgr.get_mdb_os, True),
            ("Papelaria", self.sync.conn_mgr.get_mdb_pap, False),
        )
        for origem, getter, is_os in sources:
            try:
                conn = getter()
                cur = conn.cursor()
                if is_os:
                    cur.execute(
                        f"SELECT NroProtocolo, AnoProtocolo FROM tabProtocolos "
                        f"WHERE AnoProtocolo >= {OS_MIN_YEAR} AND NroProtocolo < 5000"
                    )
                else:
                    cur.execute(
                        f"SELECT NroProtocolo, AnoProtocolo FROM tabProtocolos "
                        f"WHERE AnoProtocolo >= {OS_MIN_YEAR} AND NroProtocolo >= 5000"
                    )
                for row in cur.fetchall():
                    nro, ano = int(row[0]), int(row[1])
                    result[(nro, ano)] = origem
                cur.close()
            except Exception as e:
                self._log_error("[OS_DEL] falha lendo MDB %s: %s", origem, e)
                return None
        return result

    def verify_os_absent_both_mdbs(self, nro: int, ano: int) -> Optional[bool]:
        """
        True = ausente nos dois MDBs.
        False = presente em algum.
        None = erro de leitura (fail-closed: não apagar).
        """
        for label, getter in (
            ("OS_Atual", self.sync.conn_mgr.get_mdb_os),
            ("Papelaria", self.sync.conn_mgr.get_mdb_pap),
        ):
            try:
                conn = getter()
                cur = conn.cursor()
                cur.execute(
                    "SELECT COUNT(*) FROM tabProtocolos "
                    "WHERE NroProtocolo = ? AND AnoProtocolo = ?",
                    (nro, ano),
                )
                row = cur.fetchone()
                count = int(row[0]) if row else 0
                cur.close()
                if count > 0:
                    return False
            except Exception as e:
                self._log_error(
                    "[OS_DEL] falha verify OS %s/%s em %s: %s", nro, ano, label, e
                )
                return None
        return True

    # ------------------------------------------------------------------
    # Cache incremental
    # ------------------------------------------------------------------

    _CACHE_BATCH = 500

    def upsert_cache(
        self, present: Dict[OsKey, str], known: Optional[Dict[OsKey, str]] = None
    ) -> None:
        """
        Grava no cache só OS novas ou com origem alterada. Antes regravava todas as OS
        presentes a cada ciclo (~3 bilhões de upserts medidos em produção);
        last_seen_at não é lido por nenhum código.
        """
        if not present:
            return
        if known is None:
            pending = list(present.items())
        else:
            pending = [(k, v) for k, v in present.items() if known.get(k) != v]
        if not pending:
            return
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            batch = self._CACHE_BATCH
            for i in range(0, len(pending), batch):
                chunk = pending[i : i + batch]
                params: List[Any] = []
                for (nro, ano), origem in chunk:
                    params.extend((nro, ano, origem))
                cur.execute(
                    "INSERT INTO cache_os_mdb (nro, ano, origem, last_seen_at) VALUES "
                    + ",".join(["(%s, %s, %s, NOW())"] * len(chunk))
                    + " ON DUPLICATE KEY UPDATE origem = VALUES(origem), last_seen_at = NOW()",
                    params,
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

    def load_cache(self) -> Dict[OsKey, str]:
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            cur.execute(
                f"SELECT nro, ano, origem FROM cache_os_mdb WHERE ano >= {OS_MIN_YEAR}"
            )
            rows = cur.fetchall()
            return {(int(r[0]), int(r[1])): r[2] for r in rows}
        finally:
            cur.close()

    def recent_web_write(self, nro: int, ano: int) -> bool:
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            cur.execute(
                """
                SELECT COUNT(*) FROM tab_os_audit_log
                WHERE nro_protocolo = %s AND ano_protocolo = %s
                  AND evento_em >= (NOW() - INTERVAL %s SECOND)
                """,
                (nro, ano, OS_DELETE_AUDIT_GRACE_SECONDS),
            )
            row = cur.fetchone()
            return bool(row and row[0] > 0)
        except Exception:
            # Tabela pode não existir — fail-open para grace (não apaga por segurança?
            # Fail closed for delete: if we can't check, treat as recent write)
            return True
        finally:
            cur.close()

    # ------------------------------------------------------------------
    # Fila / dwell
    # ------------------------------------------------------------------

    def _get_pending(self, nro: int, ano: int) -> Optional[Dict[str, Any]]:
        conn = self._mysql()
        cur = conn.cursor(dictionary=True, buffered=True)
        try:
            cur.execute(
                "SELECT * FROM sync_os_pending_delete WHERE nro = %s AND ano = %s",
                (nro, ano),
            )
            return cur.fetchone()
        finally:
            cur.close()

    def _upsert_pending(
        self,
        nro: int,
        ano: int,
        origem: str,
        *,
        status: str = "pending",
        andamentos_count: int = 0,
        payload_hash: Optional[str] = None,
        motivo: Optional[str] = None,
        bump_confirm: bool = True,
    ) -> Dict[str, Any]:
        # Lê pending ANTES de abrir o cursor de escrita (evita 2 cursors na mesma conn)
        existing = self._get_pending(nro, ano)
        conn = self._mysql()
        cur = conn.cursor(dictionary=True, buffered=True)
        if existing and existing.get("status") in ("rejected", "executed"):
            # reinicia se voltou a sumir após rejeição
            if existing.get("status") == "executed":
                cur.close()
                return existing
        try:
            if existing and existing.get("status") in ("pending", "blocked", "approved"):
                confirm = int(existing.get("confirm_count") or 1)
                if bump_confirm and existing.get("status") == "pending":
                    confirm += 1
                cur.execute(
                    """
                    UPDATE sync_os_pending_delete
                    SET confirm_count = %s,
                        last_check_at = NOW(),
                        origem = %s,
                        andamentos_count = %s,
                        payload_hash = COALESCE(%s, payload_hash),
                        motivo = COALESCE(%s, motivo),
                        status = %s
                    WHERE nro = %s AND ano = %s
                    """,
                    (
                        confirm,
                        origem,
                        andamentos_count,
                        payload_hash,
                        motivo,
                        status if status != "pending" else existing["status"],
                        nro,
                        ano,
                    ),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO sync_os_pending_delete
                    (nro, ano, origem, first_missing_at, confirm_count, last_check_at,
                     status, payload_hash, andamentos_count, motivo)
                    VALUES (%s, %s, %s, NOW(), 1, NOW(), %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        last_check_at = NOW(),
                        confirm_count = IF(status IN ('pending','blocked'),
                                           confirm_count + 1, confirm_count),
                        origem = VALUES(origem),
                        andamentos_count = VALUES(andamentos_count),
                        payload_hash = COALESCE(VALUES(payload_hash), payload_hash),
                        motivo = COALESCE(VALUES(motivo), motivo),
                        status = IF(status = 'rejected', 'pending', status),
                        first_missing_at = IF(status = 'rejected', NOW(), first_missing_at)
                    """,
                    (
                        nro,
                        ano,
                        origem,
                        status,
                        payload_hash,
                        andamentos_count,
                        motivo,
                    ),
                )
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()
        return self._get_pending(nro, ano) or {}

    def _clear_pending_if_present(self, nro: int, ano: int) -> None:
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            cur.execute(
                """
                DELETE FROM sync_os_pending_delete
                WHERE nro = %s AND ano = %s AND status IN ('pending', 'blocked')
                """,
                (nro, ano),
            )
            conn.commit()
        except Exception:
            conn.rollback()
        finally:
            cur.close()

    def _count_andamentos(self, nro: int, ano: int) -> int:
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            cur.execute(
                """
                SELECT COUNT(*) FROM tabandamento
                WHERE NroProtocoloLink = %s AND AnoProtocoloLink = %s
                """,
                (nro, ano),
            )
            row = cur.fetchone()
            return int(row[0]) if row else 0
        finally:
            cur.close()

    def _dwell_ready(self, pending: Dict[str, Any]) -> bool:
        if not pending:
            return False
        if pending.get("status") == "approved":
            return True
        if int(pending.get("confirm_count") or 0) < OS_DELETE_MIN_CONFIRM:
            return False
        first = pending.get("first_missing_at")
        if not first:
            return False
        if isinstance(first, str):
            try:
                first = datetime.fromisoformat(first)
            except ValueError:
                return False
        age = (datetime.now() - first).total_seconds()
        return age >= OS_DELETE_DWELL_SECONDS

    # ------------------------------------------------------------------
    # Executor
    # ------------------------------------------------------------------

    def execute_delete(
        self,
        nro: int,
        ano: int,
        *,
        origem: str = "MDB",
        motivo: str = "Exclusao confirmada no MDB",
        decided_by: Optional[str] = None,
    ) -> bool:
        """
        Transação atômica: backup → tombstones → DELETE andamentos/detalhes/protocolo.
        """
        # Reverificação imediata antes de apagar
        absent = self.verify_os_absent_both_mdbs(nro, ano)
        if absent is not True:
            self._log_warning(
                "[OS_DEL] abort execute %s/%s: ainda presente ou erro verify", nro, ano
            )
            return False

        conn = self._mysql()
        cur = conn.cursor(dictionary=True, buffered=True)
        try:
            cur.execute(
                "SELECT * FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
                (nro, ano),
            )
            protocolo = cur.fetchone()
            cur.execute(
                "SELECT * FROM tabDetalhesServico "
                "WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s",
                (nro, ano),
            )
            detalhes = cur.fetchone()
            cur.execute(
                "SELECT * FROM tabandamento "
                "WHERE NroProtocoloLink = %s AND AnoProtocoloLink = %s",
                (nro, ano),
            )
            andamentos = list(cur.fetchall() or [])

            if not protocolo and not detalhes and not andamentos:
                # Já limpo no MySQL — só marca tombstone/executed
                content_hash = _os_content_hash(None, None)
            else:
                content_hash = _os_content_hash(protocolo, detalhes)

            snapshot = {
                "protocolo": protocolo,
                "detalhes": detalhes,
                "andamentos": andamentos,
            }
            cur.execute(
                """
                INSERT INTO backup_os (nro, ano, origem, dados_json)
                VALUES (%s, %s, %s, %s)
                """,
                (nro, ano, origem, json.dumps(snapshot, ensure_ascii=False, default=str)),
            )

            cur.execute(
                """
                INSERT INTO deleted_os (nro, ano, content_hash, motivo, origem)
                VALUES (%s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    content_hash = VALUES(content_hash),
                    deleted_at = CURRENT_TIMESTAMP,
                    motivo = VALUES(motivo),
                    origem = VALUES(origem)
                """,
                (nro, ano, content_hash, motivo, origem),
            )

            for and_ in andamentos:
                cod = and_.get("CodStatus")
                if not cod:
                    continue
                ahash = _andamento_content_hash(and_)
                cur.execute(
                    """
                    INSERT INTO deleted_andamentos
                    (codstatus, nro, ano, origem, content_hash, motivo)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        content_hash = VALUES(content_hash),
                        deleted_at = CURRENT_TIMESTAMP,
                        motivo = VALUES(motivo)
                    """,
                    (
                        cod,
                        nro,
                        ano,
                        origem,
                        ahash,
                        f"OS {nro}/{ano} excluida no MDB",
                    ),
                )

            cur.execute(
                "DELETE FROM tabandamento "
                "WHERE NroProtocoloLink = %s AND AnoProtocoloLink = %s",
                (nro, ano),
            )
            cur.execute(
                "DELETE FROM tabDetalhesServico "
                "WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s",
                (nro, ano),
            )
            cur.execute(
                "DELETE FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
                (nro, ano),
            )
            cur.execute(
                "DELETE FROM cache_os_mdb WHERE nro = %s AND ano = %s", (nro, ano)
            )
            for and_ in andamentos:
                cod = and_.get("CodStatus")
                if cod:
                    try:
                        cur.execute(
                            "DELETE FROM sync_andamento_baseline WHERE CodStatus = %s",
                            (cod,),
                        )
                    except Exception:
                        pass

            cur.execute(
                "DELETE FROM sync_os_baseline WHERE nro = %s AND ano = %s",
                (nro, ano),
            )
            cur.execute(
                """
                UPDATE sync_os_pending_delete
                SET status = 'executed',
                    decided_at = NOW(),
                    decided_by = COALESCE(%s, decided_by),
                    last_check_at = NOW(),
                    motivo = COALESCE(%s, motivo)
                WHERE nro = %s AND ano = %s
                """,
                (decided_by, motivo, nro, ano),
            )
            # Se não havia pending, cria executed
            if cur.rowcount == 0:
                cur.execute(
                    """
                    INSERT INTO sync_os_pending_delete
                    (nro, ano, origem, first_missing_at, confirm_count, last_check_at,
                     status, andamentos_count, motivo, decided_by, decided_at)
                    VALUES (%s, %s, %s, NOW(), %s, NOW(), 'executed', %s, %s, %s, NOW())
                    ON DUPLICATE KEY UPDATE status = 'executed', decided_at = NOW()
                    """,
                    (
                        nro,
                        ano,
                        origem,
                        OS_DELETE_MIN_CONFIRM,
                        len(andamentos),
                        motivo,
                        decided_by,
                    ),
                )

            conn.commit()

            try:
                self.sync.logger.log(
                    "DELETE_OS",
                    "MDB",
                    "MySQL",
                    f"OS:{nro}/{ano}",
                    nro,
                    ano,
                    f"OS excluida; {len(andamentos)} andamentos; tombstone duravel",
                )
            except Exception:
                pass

            self._log_info(
                "[OS_DEL] executed OS %s/%s andamentos=%s by=%s",
                nro,
                ano,
                len(andamentos),
                decided_by or "auto",
            )
            return True
        except Exception as e:
            conn.rollback()
            self._log_error("[OS_DEL] execute falhou OS %s/%s: %s", nro, ano, e)
            return False
        finally:
            cur.close()

    # ------------------------------------------------------------------
    # Número reaproveitado pelo Access
    # ------------------------------------------------------------------

    def release_reused_tombstones(self, present: Dict[OsKey, str]) -> int:
        """Libera o tombstone da OS cujo número voltou a existir no Access.

        O Access numera a OS nova como o maior número + 1: excluídas a 2039 e a 2040 (as
        últimas), as duas OS criadas em seguida também são 2039 e 2040. Como execute_delete
        só grava deleted_os depois de conferir a ausência nos dois MDBs, o protocolo de volta
        ao MDB é uma OS nova (ou restaurada) — o tombstone antigo bloquearia a OS inteira
        para sempre (andamentos, protocolo e detalhes nunca chegariam ao MySQL).

        Limpa o estado da OS excluída como a exclusão pela web (os_exclusao_service):
        deleted_os, deleted_andamentos e a linha 'executed' de sync_os_pending_delete (que
        impediria detectar uma nova exclusão do número). backup_os fica como histórico.
        Erro: nada muda (o tombstone continua) e tenta de novo no próximo ciclo.
        """
        if not present:
            return 0
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            cur.execute("SELECT nro, ano FROM deleted_os")
            reaparecidas = []
            for row in cur.fetchall() or []:
                key = (int(row[0]), int(row[1]))
                if key in present:
                    reaparecidas.append(key)
            if not reaparecidas:
                return 0
            for nro, ano in reaparecidas:
                cur.execute(
                    "DELETE FROM deleted_andamentos WHERE nro = %s AND ano = %s", (nro, ano)
                )
                cur.execute(
                    "DELETE FROM sync_os_pending_delete "
                    "WHERE nro = %s AND ano = %s AND status = 'executed'",
                    (nro, ano),
                )
                cur.execute("DELETE FROM deleted_os WHERE nro = %s AND ano = %s", (nro, ano))
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            self._log_error("[OS_DEL] falha liberando tombstones de OS recriadas: %s", e)
            return 0
        finally:
            cur.close()
        for nro, ano in reaparecidas:
            self._log_warning(
                "[OS_DEL] OS %s/%s voltou a existir no MDB %s (número reaproveitado): "
                "tombstone liberado",
                nro,
                ano,
                present.get((nro, ano)),
            )
        return len(reaparecidas)

    # ------------------------------------------------------------------
    # Andamentos órfãos de OS excluída no Access
    # ------------------------------------------------------------------
    #
    # Caso real (OS 2079/2026, 09/12/2026): a OS foi excluída no Access, o protocolo saiu,
    # mas um andamento ficou na tabAndamento do MDB. O sync excluiu a OS no MySQL e gravou
    # o tombstone; o andamento órfão do MDB passou a ser bloqueado a cada ciclo
    # ("[BLOQUEADO] ... em deleted_os") e o monitor acusou divergência travada.
    #
    # Travas (todas precisam passar para apagar qualquer linha):
    #  1. Política de exclusão de OS = on (dryrun só registra; off não faz nada) e
    #     kill-switch SYNC_OS_ORPHAN_CLEANUP ligado. MDB só com SYNC_ALLOW_MDB_DELETE
    #     ligado e MYSQL_ONLY desligado.
    #  2. A OS tem tombstone em deleted_os (o sync já confirmou a exclusão no Access, com
    #     dwell, nos dois MDBs) há pelo menos OS_DELETE_DWELL_SECONDS, e o protocolo não
    #     está na leitura do MDB deste ciclo.
    #  3. Falha em qualquer leitura (MySQL ou MDB) = nada é apagado (fail-closed).
    #  4. Mais de OS_ORPHAN_SAFETY_MAX_OS OS com órfãos = anomalia, nada é apagado.
    #  5. A mesma OS precisa aparecer órfã em OS_DELETE_MIN_CONFIRM varreduras e por
    #     OS_DELETE_DWELL_SECONDS (exclusão ainda em andamento no Access se resolve sozinha).
    #  6. Imediatamente antes de apagar: protocolo ausente nos dois MDBs (verify).
    #  7. Backup (backup_os + backup_andamentos) e tombstone por CodStatus gravados antes.
    #  8. DELETE no MySQL só enquanto existir o tombstone da OS (EXISTS na mesma instrução).
    #  9. DELETE no MDB por CodStatus + OS e só se o protocolo continuar ausente no próprio
    #     MDB (NOT EXISTS na mesma instrução: o Access pode ter recriado a OS).
    # 10. No máximo OS_ORPHAN_OS_PER_RUN OS por varredura.

    @staticmethod
    def _env_true(name: str, default: bool) -> bool:
        raw = os.getenv(name)
        if raw is None or not raw.strip():
            return default
        return raw.strip().lower() in ("1", "true", "yes", "on", "sim")

    def _mdb_orphan_delete_allowed(self) -> bool:
        """Mesmo kill-switch da exclusão MySQL→MDB do sync; nunca com MYSQL_ONLY."""
        if self._env_true("MYSQL_ONLY", False):
            return False
        return self._env_true("SYNC_ALLOW_MDB_DELETE", True)

    def _load_os_tombstones(self) -> Optional[Dict[OsKey, Any]]:
        """(nro, ano) → deleted_at das OS com tombstone. None = falha de leitura."""
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            cur.execute(
                f"SELECT nro, ano, deleted_at FROM deleted_os WHERE ano >= {OS_MIN_YEAR}"
            )
            return {(int(r[0]), int(r[1])): r[2] for r in (cur.fetchall() or [])}
        except Exception as e:
            self._log_error("[OS_ORPHAN] falha lendo deleted_os: %s", e)
            return None
        finally:
            cur.close()

    @staticmethod
    def _tombstone_old_enough(deleted_at: Any, agora: datetime) -> bool:
        if isinstance(deleted_at, str):
            try:
                deleted_at = datetime.fromisoformat(deleted_at)
            except ValueError:
                return False
        if not isinstance(deleted_at, datetime):
            return False
        if deleted_at.tzinfo is not None:
            deleted_at = deleted_at.replace(tzinfo=None)
        return (agora - deleted_at).total_seconds() >= OS_DELETE_DWELL_SECONDS

    @staticmethod
    def _row_key(row: Dict[str, Any]) -> Optional[OsKey]:
        try:
            return int(row.get("NroProtocoloLink")), int(row.get("AnoProtocoloLink"))
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _row_cod(row: Dict[str, Any]) -> str:
        return str(row.get("CodStatus") or "").strip()

    def _read_mdb_orphan_andamentos(self) -> Optional[List[Tuple[str, Dict[str, Any]]]]:
        """(origem, linha) de tabAndamento sem tabProtocolos no mesmo MDB.

        None em qualquer falha ODBC (fail-closed: nada é apagado).
        """
        rows: List[Tuple[str, Dict[str, Any]]] = []
        for origem, getter in (
            ("OS_Atual", self.sync.conn_mgr.get_mdb_os),
            ("Papelaria", self.sync.conn_mgr.get_mdb_pap),
        ):
            try:
                conn = getter()
                cur = conn.cursor()
                try:
                    cur.execute(
                        "SELECT a.* FROM tabAndamento AS a LEFT JOIN tabProtocolos AS p "
                        "ON (a.NroProtocoloLink = p.NroProtocolo) "
                        "AND (a.AnoProtocoloLink = p.AnoProtocolo) "
                        f"WHERE p.NroProtocolo IS NULL AND a.AnoProtocoloLink >= {OS_MIN_YEAR}"
                    )
                    cols = [str(d[0]).split(".")[-1] for d in (cur.description or [])]
                    for r in cur.fetchall() or []:
                        rows.append((origem, dict(zip(cols, r))))
                finally:
                    cur.close()
                try:
                    # autocommit=False: não deixa transação de leitura aberta no Access.
                    conn.commit()
                except Exception:
                    pass
            except Exception as e:
                self._log_error("[OS_ORPHAN] falha lendo órfãos no MDB %s: %s", origem, e)
                return None
        return rows

    def _read_mysql_andamentos(
        self, keys: Set[OsKey]
    ) -> Optional[Dict[OsKey, List[Dict[str, Any]]]]:
        """Andamentos do MySQL das OS informadas. None = falha de leitura."""
        out: Dict[OsKey, List[Dict[str, Any]]] = {}
        ordered = sorted(keys)
        if not ordered:
            return out
        conn = self._mysql()
        cur = conn.cursor(dictionary=True, buffered=True)
        try:
            for i in range(0, len(ordered), 200):
                chunk = ordered[i:i + 200]
                marks = ", ".join(["(%s, %s)"] * len(chunk))
                params: List[int] = []
                for nro, ano in chunk:
                    params.extend((nro, ano))
                cur.execute(
                    "SELECT * FROM tabandamento "
                    f"WHERE (NroProtocoloLink, AnoProtocoloLink) IN ({marks})",
                    tuple(params),
                )
                for row in cur.fetchall() or []:
                    key = self._row_key(row)
                    if key in keys:
                        out.setdefault(key, []).append(row)
            return out
        except Exception as e:
            self._log_error("[OS_ORPHAN] falha lendo andamentos no MySQL: %s", e)
            return None
        finally:
            cur.close()

    def cleanup_orphan_andamentos(
        self, present: Dict[OsKey, str], delete_policy: str
    ) -> Tuple[int, int]:
        """Remove andamentos que sobraram de OS excluída no Access. Retorna (MySQL, MDB)."""
        if not OS_ORPHAN_CLEANUP_ENABLED or delete_policy == "off":
            return 0, 0

        now_mono = time.monotonic()
        last = getattr(self.sync, "_os_orphan_last_scan", None)
        if isinstance(last, (int, float)) and now_mono - last < OS_ORPHAN_SCAN_INTERVAL_SECONDS:
            return 0, 0
        self.sync._os_orphan_last_scan = now_mono

        tombstones = self._load_os_tombstones()
        if tombstones is None:
            return 0, 0
        agora = datetime.now()
        elegiveis: Set[OsKey] = {
            key
            for key, deleted_at in tombstones.items()
            if key not in present and self._tombstone_old_enough(deleted_at, agora)
        }
        if not elegiveis:
            self.sync._os_orphan_seen = {}
            return 0, 0

        mdb_rows = self._read_mdb_orphan_andamentos()
        if mdb_rows is None:
            return 0, 0
        mysql_rows = self._read_mysql_andamentos(elegiveis)
        if mysql_rows is None:
            return 0, 0

        por_os: Dict[OsKey, Dict[str, List[Any]]] = {}
        for origem, row in mdb_rows:
            key = self._row_key(row)
            if key in elegiveis and self._row_cod(row):
                por_os.setdefault(key, {"mdb": [], "mysql": []})["mdb"].append((origem, row))
        for key, rows in mysql_rows.items():
            rows = [r for r in rows if self._row_cod(r)]
            if rows:
                por_os.setdefault(key, {"mdb": [], "mysql": []})["mysql"].extend(rows)

        # Confirmação em varreduras seguidas (a OS precisa continuar órfã).
        seen_prev = getattr(self.sync, "_os_orphan_seen", None)
        if not isinstance(seen_prev, dict):
            seen_prev = {}
        seen: Dict[OsKey, Tuple[datetime, int]] = {}
        for key in por_os:
            first, count = seen_prev.get(key, (agora, 0))
            seen[key] = (first, count + 1)
        self.sync._os_orphan_seen = seen

        if not por_os:
            return 0, 0
        if len(por_os) > OS_ORPHAN_SAFETY_MAX_OS:
            self._log_error(
                "[OS_ORPHAN] SAFETY %s OS com andamentos órfãos (limite %s) — nada apagado",
                len(por_os),
                OS_ORPHAN_SAFETY_MAX_OS,
            )
            return 0, 0

        prontas = sorted(
            key
            for key, (first, count) in seen.items()
            if count >= OS_DELETE_MIN_CONFIRM
            and (agora - first).total_seconds() >= OS_DELETE_DWELL_SECONDS
        )
        if not prontas:
            return 0, 0

        if delete_policy != "on":
            for nro, ano in prontas:
                grupo = por_os[(nro, ano)]
                self._log_info(
                    "[OS_ORPHAN] dryrun OS %s/%s: apagaria MySQL=%s MDB=%s",
                    nro,
                    ano,
                    [self._row_cod(r) for r in grupo["mysql"]],
                    [self._row_cod(r) for _, r in grupo["mdb"]],
                )
            return 0, 0

        mdb_ok = self._mdb_orphan_delete_allowed()
        total_y = total_m = 0
        for key in prontas[:OS_ORPHAN_OS_PER_RUN]:
            y, m = self._limpar_orfaos_da_os(key, por_os[key], mdb_ok)
            total_y += y
            total_m += m
        return total_y, total_m

    def _limpar_orfaos_da_os(
        self, key: OsKey, grupo: Dict[str, List[Any]], mdb_ok: bool
    ) -> Tuple[int, int]:
        nro, ano = key
        mdb_list: List[Tuple[str, Dict[str, Any]]] = list(grupo.get("mdb") or [])
        mysql_list: List[Dict[str, Any]] = list(grupo.get("mysql") or [])
        if mdb_list and not mdb_ok:
            self._log_warning(
                "[OS_ORPHAN] OS %s/%s: %s andamento(s) órfão(s) no MDB mantidos "
                "(SYNC_ALLOW_MDB_DELETE=false ou MYSQL_ONLY=true)",
                nro,
                ano,
                len(mdb_list),
            )
            mdb_list = []
        if not mdb_list and not mysql_list:
            return 0, 0
        total = len(mdb_list) + len(mysql_list)
        if total > OS_ORPHAN_MAX_ANDAMENTOS_PER_OS:
            self._log_error(
                "[OS_ORPHAN] SAFETY OS %s/%s com %s andamentos órfãos (limite %s) — nada apagado",
                nro,
                ano,
                total,
                OS_ORPHAN_MAX_ANDAMENTOS_PER_OS,
            )
            return 0, 0

        # Reverificação imediata nos dois MDBs (fail-closed).
        if self.verify_os_absent_both_mdbs(nro, ano) is not True:
            self._log_warning(
                "[OS_ORPHAN] OS %s/%s: protocolo presente ou leitura falhou — nada apagado",
                nro,
                ano,
            )
            return 0, 0

        # --- MySQL: backup + tombstones + DELETE condicionado ao tombstone da OS ---
        removidos_y = 0
        conn = self._mysql()
        cur = conn.cursor(buffered=True)
        try:
            cur.execute(
                "SELECT COUNT(*) FROM deleted_os WHERE nro = %s AND ano = %s", (nro, ano)
            )
            row = cur.fetchone()
            if not row or not row[0]:
                conn.rollback()
                self._log_warning(
                    "[OS_ORPHAN] OS %s/%s: tombstone sumiu — nada apagado", nro, ano
                )
                return 0, 0
            cur.execute(
                "SELECT COUNT(*) FROM tabProtocolos WHERE NroProtocolo = %s AND AnoProtocolo = %s",
                (nro, ano),
            )
            row = cur.fetchone()
            if row and row[0]:
                conn.rollback()
                self._log_warning(
                    "[OS_ORPHAN] OS %s/%s existe no MySQL (tabProtocolos) — nada apagado",
                    nro,
                    ano,
                )
                return 0, 0

            snapshot = {
                "motivo": ORPHAN_MOTIVO,
                "mdb": [{"origem": o, "andamento": r} for o, r in mdb_list],
                "mysql": mysql_list,
            }
            cur.execute(
                "INSERT INTO backup_os (nro, ano, origem, dados_json) VALUES (%s, %s, %s, %s)",
                (
                    nro,
                    ano,
                    ORPHAN_BACKUP_ORIGEM,
                    json.dumps(snapshot, ensure_ascii=False, default=str),
                ),
            )
            linhas = [(o, r) for o, r in mdb_list] + [("MySQL", r) for r in mysql_list]
            for origem, r in linhas:
                cod = self._row_cod(r)
                cur.execute(
                    """
                    INSERT INTO backup_andamentos (origem, codstatus, nro, ano, dados_json)
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        f"{ORPHAN_BACKUP_ORIGEM}:{origem}",
                        cod,
                        nro,
                        ano,
                        json.dumps(r, ensure_ascii=False, default=str),
                    ),
                )
                # Tombstone do sync (não da API): impede a cópia MDB→MySQL e é limpo
                # pelo release_reused_tombstones se o número voltar a existir.
                cur.execute(
                    """
                    INSERT INTO deleted_andamentos
                    (codstatus, nro, ano, origem, content_hash, motivo)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                        deleted_at = CURRENT_TIMESTAMP,
                        motivo = VALUES(motivo)
                    """,
                    (
                        cod,
                        nro,
                        ano,
                        "MDB" if origem == "MySQL" else origem,
                        _andamento_content_hash(r),
                        ORPHAN_MOTIVO,
                    ),
                )
            for r in mysql_list:
                cur.execute(
                    """
                    DELETE FROM tabandamento
                    WHERE CodStatus = %s AND NroProtocoloLink = %s AND AnoProtocoloLink = %s
                      AND EXISTS (SELECT 1 FROM deleted_os WHERE nro = %s AND ano = %s)
                      AND NOT EXISTS (
                          SELECT 1 FROM tabProtocolos
                          WHERE NroProtocolo = %s AND AnoProtocolo = %s
                      )
                    """,
                    (self._row_cod(r), nro, ano, nro, ano, nro, ano),
                )
                removidos_y += max(int(cur.rowcount or 0), 0)
            for _, r in linhas:
                try:
                    cur.execute(
                        "DELETE FROM sync_andamento_baseline WHERE CodStatus = %s",
                        (self._row_cod(r),),
                    )
                except Exception:
                    pass
            conn.commit()
        except Exception as e:
            try:
                conn.rollback()
            except Exception:
                pass
            self._log_error(
                "[OS_ORPHAN] OS %s/%s: falha no MySQL (backup/tombstone) — nada apagado: %s",
                nro,
                ano,
                e,
            )
            return 0, 0
        finally:
            cur.close()

        forget = getattr(self.sync, "_forget_baseline", None)
        if callable(forget):
            for _, r in [(o, r) for o, r in mdb_list] + [("MySQL", r) for r in mysql_list]:
                try:
                    forget(self._row_cod(r))
                except Exception:
                    pass

        # --- MDB: DELETE por CodStatus + OS, só com o protocolo ausente no próprio MDB ---
        removidos_m = 0
        apagados_mdb: List[str] = []
        por_origem: Dict[str, List[Dict[str, Any]]] = {}
        for origem, r in mdb_list:
            por_origem.setdefault(origem, []).append(r)
        for origem, rows in por_origem.items():
            getter = (
                self.sync.conn_mgr.get_mdb_os
                if origem == "OS_Atual"
                else self.sync.conn_mgr.get_mdb_pap
            )
            mconn = None
            try:
                mconn = getter()
                mcur = mconn.cursor()
                try:
                    apagados: List[str] = []
                    for r in rows:
                        cod = self._row_cod(r)
                        mcur.execute(
                            "DELETE FROM tabAndamento "
                            "WHERE CodStatus = ? AND NroProtocoloLink = ? "
                            "AND AnoProtocoloLink = ? "
                            "AND NOT EXISTS (SELECT NroProtocolo FROM tabProtocolos "
                            "WHERE NroProtocolo = ? AND AnoProtocolo = ?)",
                            (cod, nro, ano, nro, ano),
                        )
                        rc = mcur.rowcount
                        if rc is not None and rc > 1:
                            raise RuntimeError(
                                f"DELETE de {cod} afetaria {rc} linhas — revertido"
                            )
                        if rc and rc > 0:
                            apagados.append(cod)
                finally:
                    mcur.close()
                mconn.commit()
                apagados_mdb.extend(apagados)
                removidos_m += len(apagados)
            except Exception as e:
                if mconn is not None:
                    try:
                        mconn.rollback()
                    except Exception:
                        pass
                self._log_error(
                    "[OS_ORPHAN] OS %s/%s: falha apagando no MDB %s (backup/tombstone "
                    "mantidos; tenta de novo na próxima varredura): %s",
                    nro,
                    ano,
                    origem,
                    e,
                )

        self._log_warning(
            "[OS_ORPHAN] OS %s/%s excluída no Access: andamentos órfãos removidos "
            "MySQL=%s MDB=%s %s",
            nro,
            ano,
            removidos_y,
            removidos_m,
            apagados_mdb,
        )
        try:
            self.sync.logger.log(
                "DELETE_ORPHAN",
                "MDB",
                "MySQL+MDB",
                f"OS:{nro}/{ano}",
                nro,
                ano,
                f"{ORPHAN_MOTIVO}; MySQL={removidos_y} MDB={removidos_m} {apagados_mdb}",
            )
        except Exception:
            pass
        return removidos_y, removidos_m

    # ------------------------------------------------------------------
    # Fase principal
    # ------------------------------------------------------------------

    def run_phase(self, policies: Dict[str, Dict[str, Any]]) -> OsDeletePhaseResult:
        result = OsDeletePhaseResult()
        delete_policy = effective_os_delete_policy(policies)
        if delete_policy == "off":
            self._log_info("[OS_DEL] policy=off — fase ignorada")
            return result

        present = self.read_mdb_os_keys()
        if present is None:
            result.aborted = True
            result.abort_reason = "mdb_read_failed"
            return result

        result.released = self.release_reused_tombstones(present)

        cache = self.load_cache()
        if cache:
            drop_pct = (
                (len(cache) - len(present)) / max(len(cache), 1)
            ) * 100.0
            if drop_pct > OS_DELETE_VOLUME_DROP_PCT and (len(cache) - len(present)) > 5:
                result.aborted = True
                result.abort_reason = f"volume_drop_{drop_pct:.1f}pct"
                result.volume_alert = True
                self._log_error(
                    "[OS_DEL] SAFETY volume drop %.1f%% (cache=%s present=%s) — abort",
                    drop_pct,
                    len(cache),
                    len(present),
                )
                return result

        # Atualiza cache com o que está presente (incremental)
        self.upsert_cache(present, cache)

        # Andamentos que sobraram de OS já excluídas no Access (MySQL e MDB).
        # Depois do release (número reaproveitado volta a valer) e das travas de leitura.
        try:
            result.orphans_mysql, result.orphans_mdb = self.cleanup_orphan_andamentos(
                present, delete_policy
            )
        except Exception as e:
            self._log_error("[OS_ORPHAN] fase falhou: %s", e)

        missing: List[Tuple[OsKey, str]] = []
        for key, origem in cache.items():
            if key not in present:
                missing.append((key, origem))

        result.candidates = len(missing)
        ready_to_exec: List[Tuple[int, int, str, Dict[str, Any]]] = []

        for (nro, ano), origem in missing:
            absent = self.verify_os_absent_both_mdbs(nro, ano)
            if absent is None:
                result.skipped_present += 1
                continue
            if absent is False:
                self._clear_pending_if_present(nro, ano)
                result.skipped_present += 1
                continue
            if self.recent_web_write(nro, ano):
                result.skipped_grace += 1
                self._log_info(
                    "[OS_DEL] skip OS %s/%s motivo=audit_grace", nro, ano
                )
                continue

            count_and = self._count_andamentos(nro, ano)
            pending = self._upsert_pending(
                nro,
                ano,
                origem,
                andamentos_count=count_and,
                motivo="Ausente no MDB (confirmado)",
            )
            result.pending += 1

            if pending.get("status") == "approved" or self._dwell_ready(pending):
                ready_to_exec.append((nro, ano, origem, pending))

        # Também processa aprovados que talvez não estejam em missing deste ciclo
        # (já confirmados antes)
        conn = self._mysql()
        cur = conn.cursor(dictionary=True, buffered=True)
        try:
            cur.execute(
                "SELECT * FROM sync_os_pending_delete WHERE status = 'approved'"
            )
            for row in cur.fetchall() or []:
                key = (int(row["nro"]), int(row["ano"]))
                if any(k == key for k, _, _, _ in ready_to_exec):
                    continue
                ready_to_exec.append(
                    (key[0], key[1], row.get("origem") or "MDB", row)
                )
        finally:
            cur.close()

        if delete_policy == "dryrun":
            # Aprovação do administrador vale também em dryrun ("aguardando policy=on OU
            # aprovacao"): executa (execute_delete reconfere a ausência nos dois MDBs).
            # Antes, a OS aprovada voltava para 'blocked' e a aprovação nunca executava.
            aprovadas = [x for x in ready_to_exec if x[3].get("status") == "approved"]
            for nro, ano, origem, pending in aprovadas:
                if self.execute_delete(nro, ano, origem=origem or "MDB", decided_by="admin"):
                    result.executed += 1
            ready_to_exec = [x for x in ready_to_exec if x[3].get("status") != "approved"]
            for nro, ano, origem, pending in ready_to_exec:
                self._upsert_pending(
                    nro,
                    ano,
                    origem,
                    status="blocked",
                    andamentos_count=int(pending.get("andamentos_count") or 0),
                    motivo="dryrun: aguardando policy=on ou aprovacao",
                    bump_confirm=False,
                )
                result.quarantined += 1
            self._log_info(
                "[OS_DEL] dryrun ready=%s quarantined=%s",
                len(ready_to_exec),
                result.quarantined,
            )
            return result

        # policy=on — híbrido
        auto_batch = [
            x for x in ready_to_exec if x[3].get("status") == "approved"
        ]
        auto_candidates = [
            x for x in ready_to_exec if x[3].get("status") != "approved"
        ]

        if len(auto_candidates) > OS_DELETE_AUTO_LIMIT:
            for nro, ano, origem, pending in auto_candidates:
                self._upsert_pending(
                    nro,
                    ano,
                    origem,
                    status="blocked",
                    andamentos_count=int(pending.get("andamentos_count") or 0),
                    motivo=f"lote>{OS_DELETE_AUTO_LIMIT}: quarentena",
                    bump_confirm=False,
                )
                result.quarantined += 1
            self._log_warning(
                "[OS_DEL] lote=%s > limite=%s — quarentena",
                len(auto_candidates),
                OS_DELETE_AUTO_LIMIT,
            )
            auto_candidates = []

        for nro, ano, origem, pending in auto_batch + auto_candidates:
            ok = self.execute_delete(
                nro,
                ano,
                origem=origem or "MDB",
                decided_by="admin" if pending.get("status") == "approved" else "auto",
            )
            if ok:
                result.executed += 1

        return result


def _resolve_mysql(conn_or_mgr: Any):
    """Aceita ConnectionManager (.get_mysql) ou conexão mysql.connector direta."""
    if conn_or_mgr is None:
        raise ValueError("conexao MySQL ausente")
    getter = getattr(conn_or_mgr, "get_mysql", None)
    if callable(getter):
        return getter()
    return conn_or_mgr


def is_os_deleted(conn_or_mgr: Any, nro: int, ano: int) -> bool:
    try:
        conn = _resolve_mysql(conn_or_mgr)
        cur = conn.cursor(buffered=True)
        try:
            cur.execute(
                "SELECT COUNT(*) FROM deleted_os WHERE nro = %s AND ano = %s",
                (nro, ano),
            )
            row = cur.fetchone()
            return bool(row and row[0] > 0)
        finally:
            cur.close()
    except Exception:
        return False


def os_keys_pending_or_deleted(conn_or_mgr: Any) -> Set[OsKey]:
    """Conjunto (nro, ano) em deleted_os ou pending/blocked/approved — para safety lock."""
    keys: Set[OsKey] = set()
    try:
        conn = _resolve_mysql(conn_or_mgr)
        cur = conn.cursor(buffered=True)
        try:
            cur.execute("SELECT nro, ano FROM deleted_os")
            for r in cur.fetchall() or []:
                keys.add((int(r[0]), int(r[1])))
            cur.execute(
                """
                SELECT nro, ano FROM sync_os_pending_delete
                WHERE status IN ('pending', 'blocked', 'approved')
                """
            )
            for r in cur.fetchall() or []:
                keys.add((int(r[0]), int(r[1])))
        finally:
            cur.close()
    except Exception:
        pass
    return keys
