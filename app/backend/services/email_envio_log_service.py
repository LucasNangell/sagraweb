"""Registro de envios de e-mail (tabEmailEnvios).

Cada chamada a ``EWSService.send_email`` gera um registro com um ``EnvioUid``,
também gravado no cabeçalho ``X-Sagra-Envio-Id`` da mensagem. Com isso, a falha
síncrona do Exchange fica registrada e o aviso de não entrega (NDR) recebido
depois pode ser correlacionado com o envio original.

O registro é *best-effort*: qualquer falha de banco é apenas logada e nunca
impede nem altera o resultado do envio.
"""
from __future__ import annotations

import json
import logging
import os
import threading
from typing import Any, Iterable, Mapping, Optional

logger = logging.getLogger(__name__)

TABLE = "tabEmailEnvios"

STATUS_ENVIANDO = "enviando"
STATUS_ENVIADO = "enviado"
STATUS_FALHA_ENVIO = "falha_envio"
# Reservados para o tratamento de NDR (fase seguinte).
STATUS_NAO_ENTREGUE = "nao_entregue"
STATUS_ENTREGA_ATRASADA = "entrega_atrasada"

_schema_lock = threading.Lock()
_schema_ready = False


def is_enabled() -> bool:
    raw = os.getenv("EMAIL_ENVIO_LOG_ENABLED", "true").strip().lower()
    return raw not in ("0", "false", "no", "off")


def ensure_schema() -> None:
    global _schema_ready
    if _schema_ready:
        return
    with _schema_lock:
        if _schema_ready:
            return
        from database import db

        db.execute_query(
            f"""
            CREATE TABLE IF NOT EXISTS {TABLE} (
                Id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                EnvioUid CHAR(32) NOT NULL,
                Tipo VARCHAR(40) NULL,
                Ponto VARCHAR(16) NULL,
                NroOS INT NULL,
                AnoOS INT NULL,
                FromMailbox VARCHAR(255) NULL,
                Destinatarios TEXT NOT NULL,
                Assunto VARCHAR(500) NULL,
                InternetMessageId VARCHAR(500) NULL,
                RastreioCabecalho TINYINT(1) NOT NULL DEFAULT 0,
                Status VARCHAR(24) NOT NULL,
                CodigoErro VARCHAR(80) NULL,
                MotivoFalha VARCHAR(500) NULL,
                DestinatariosFalhos TEXT NULL,
                CriadoEm DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                EnviadoEm DATETIME NULL,
                NdrRecebidoEm DATETIME NULL,
                AtualizadoEm DATETIME NOT NULL
                    DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY uq_email_envios_uid (EnvioUid),
                INDEX idx_email_envios_os (NroOS, AnoOS),
                INDEX idx_email_envios_status (Status, CriadoEm),
                INDEX idx_email_envios_mailbox (FromMailbox, CriadoEm),
                INDEX idx_email_envios_ponto (Ponto, CriadoEm)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """
        )
        _schema_ready = True


def _clean_ponto(value: Any) -> Optional[str]:
    digits = "".join(c for c in str(value or "") if c.isdigit())
    return digits[:16] or None


def _clean_int(value: Any) -> Optional[int]:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _clean_text(value: Any, limit: int) -> Optional[str]:
    text = str(value or "").strip()
    return text[:limit] or None


def _recipients_json(to: Iterable[str]) -> str:
    return json.dumps(
        [str(addr).strip() for addr in to or [] if str(addr or "").strip()],
        ensure_ascii=False,
    )


def _execute(context: str, query: str, params: tuple) -> bool:
    if not is_enabled():
        return False
    try:
        from database import db

        ensure_schema()
        db.execute_query(query, params)
        return True
    except Exception as exc:
        logger.warning("Registro de envio de e-mail (%s) falhou: %s", context, exc)
        return False


def register_envio(
    *,
    envio_uid: str,
    from_mailbox: Optional[str],
    to: Iterable[str],
    subject: Optional[str],
    context: Optional[Mapping[str, Any]] = None,
) -> bool:
    ctx = dict(context or {})
    return _execute(
        "register",
        f"""
        INSERT INTO {TABLE}
            (EnvioUid, Tipo, Ponto, NroOS, AnoOS, FromMailbox,
             Destinatarios, Assunto, Status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            envio_uid,
            _clean_text(ctx.get("tipo"), 40),
            _clean_ponto(ctx.get("ponto")),
            _clean_int(ctx.get("nro_os")),
            _clean_int(ctx.get("ano_os")),
            _clean_text(from_mailbox, 255),
            _recipients_json(to),
            _clean_text(subject, 500),
            STATUS_ENVIANDO,
        ),
    )


def mark_enviado(envio_uid: str, *, tracking_header: bool) -> bool:
    return _execute(
        "enviado",
        f"""
        UPDATE {TABLE}
           SET Status = %s, RastreioCabecalho = %s, EnviadoEm = NOW()
         WHERE EnvioUid = %s
        """,
        (STATUS_ENVIADO, 1 if tracking_header else 0, envio_uid),
    )


def mark_falha(envio_uid: str, *, code: Optional[str], motivo: Optional[str]) -> bool:
    return _execute(
        "falha",
        f"""
        UPDATE {TABLE}
           SET Status = %s, CodigoErro = %s, MotivoFalha = %s
         WHERE EnvioUid = %s
        """,
        (
            STATUS_FALHA_ENVIO,
            _clean_text(code, 80),
            _clean_text(motivo, 500),
            envio_uid,
        ),
    )
