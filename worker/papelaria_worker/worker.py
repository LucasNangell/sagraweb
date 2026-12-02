"""
Worker Windows — processa fila de jobs Papelaria via CorelDRAW COM.
Uso: python worker.py --config config.yaml
"""
from __future__ import annotations

import argparse
import logging
import os
import shutil
import signal
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

from api_client import PapelariaWorkerApiClient, PapelariaWorkerApiError
from config import WorkerConfig, load_config
from runtime import (
    application_dir,
    config_embutida_no_exe,
    default_config_path,
    is_frozen,
)
from corel_generator import (
    CorelGenerationError,
    CorelTomadoPeloUsuarioError,
    GenerationResult,
    configurar_keep_warm,
    finalizar_trabalho_corel,
    verificar_corel_ocioso,
    aguardar_corel_disponivel,
    montar_carimbo_prova_email,
    resolve_prova_numero,
    cleanup_temp_dir,
    corel_em_uso_externamente,
    encerrar_corel_forcadamente,
    exportar_prova_de_cdr_existente,
    gerar_arquivo_corel,
    humanizar_erro_corel,
    inspecionar_cdr,
    reset_corel_session,
    validar_acesso_export_cdr,
    validar_acesso_job,
)
from pdf_blank_pages import copy_pdf_without_blank_pages, summarize_kept_pages
from pdf_para_cdr import gerar_cdr_de_pdf, validar_pdf_fonte
from prova_email_a4 import compose_prova_email_a4
from credenciais_depol_generator import gerar_credenciais_depol
from timbrado_a4_digital_generator import (
    gerar_timbrado_a4_digital_de_imagens,
    resolve_timbrado_a4_digital_templates_dir,
)
from auto_update import try_auto_update
from power import allow_sleep, prevent_sleep
from system_load import collect_system_load, is_local_load_acceptable

_instance_lock_fh = None


def acquire_single_instance_lock(temp_dir: str):
    """Impede dois workers Corel no mesmo PC (COM single-instance)."""
    global _instance_lock_fh
    os.makedirs(temp_dir, exist_ok=True)
    path = os.path.join(temp_dir, "papelaria-worker.lock")
    fh = open(path, "a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        return None
    fh.seek(0)
    fh.truncate()
    fh.write(str(os.getpid()))
    fh.flush()
    _instance_lock_fh = fh
    return fh


_shutdown = False
_corel_wait_logged = False
_load_wait_logged = False
_processing_job = False
_last_auto_update_check = 0.0

TIPO_JOB_CREATE = "create"
TIPO_JOB_EXPORT_EXISTING_CDR = "export_existing_cdr"
TIPO_JOB_CREDENCIAIS_DEPOL = "credenciais_depol"
TIPO_JOB_TIMBRADO_A4_DIGITAL = "timbrado_a4_digital"
TIPO_JOB_IMPOSICAO = "imposicao"
KNOWN_WORKER_TIPOS = frozenset(
    {
        TIPO_JOB_CREATE,
        TIPO_JOB_EXPORT_EXISTING_CDR,
        TIPO_JOB_CREDENCIAIS_DEPOL,
        TIPO_JOB_TIMBRADO_A4_DIGITAL,
        TIPO_JOB_IMPOSICAO,
    }
)


def resolve_worker_tipo_job(job: dict) -> str:
    """Resolve o tipo efetivo; imposicao tem prioridade sobre input_cdr_path."""
    tipo = str(job.get("tipo_job") or "").strip()
    if tipo == TIPO_JOB_IMPOSICAO:
        return TIPO_JOB_IMPOSICAO
    input_cdr = str(job.get("input_cdr_path") or "").strip()
    if input_cdr or tipo == TIPO_JOB_EXPORT_EXISTING_CDR:
        return TIPO_JOB_EXPORT_EXISTING_CDR
    if not tipo:
        return TIPO_JOB_CREATE
    return tipo


def _should_stop() -> bool:
    return _shutdown


def _log_corel_aguardando() -> None:
    global _corel_wait_logged
    if not _corel_wait_logged:
        logging.info(
            "CorelDRAW em uso nesta máquina — worker aguardando fechamento "
            "(outras máquinas da frota podem processar jobs)."
        )
        _corel_wait_logged = True


def _reset_corel_wait_log() -> None:
    global _corel_wait_logged
    _corel_wait_logged = False


def _heartbeat_meta(cfg: WorkerConfig, **extra: object) -> dict:
    meta = dict(extra)
    if cfg.load_balance_enabled:
        meta["system_load"] = collect_system_load()
    return meta


def _log_load_aguardando(reason: str) -> None:
    global _load_wait_logged
    if not _load_wait_logged:
        logging.info(
            "Máquina ocupada (%s) — aguardando recursos (outras máquinas podem processar).",
            reason,
        )
        _load_wait_logged = True


def _reset_load_wait_log() -> None:
    global _load_wait_logged
    _load_wait_logged = False


def _maybe_auto_update(cfg: WorkerConfig) -> None:
    global _last_auto_update_check
    if not cfg.auto_update_enabled or not is_frozen():
        return
    if _processing_job or _shutdown:
        return
    now = time.time()
    if now - _last_auto_update_check < cfg.auto_update_check_sec:
        return
    _last_auto_update_check = now
    try:
        try_auto_update(
            Path(sys.executable).resolve(),
            cfg.auto_update_source,
            [],
        )
    except Exception:
        logging.exception("Falha ao verificar auto-atualização do worker")


def _ativar_protecao_suspensao(cfg: WorkerConfig) -> None:
    if not cfg.prevent_sleep:
        return
    if prevent_sleep():
        logging.info(
            "Proteção contra suspensão ativa — sistema não entrará em sleep/hibernate."
        )


def _liberar_protecao_suspensao(cfg: WorkerConfig) -> None:
    if not cfg.prevent_sleep:
        return
    if allow_sleep():
        logging.info("Proteção contra suspensão desativada.")


def _pode_claim_local(cfg: WorkerConfig) -> bool:
    if not cfg.load_balance_enabled:
        return True
    load = collect_system_load()
    ok, reason = is_local_load_acceptable(
        load,
        max_cpu_percent=cfg.max_cpu_percent,
        max_memory_percent=cfg.max_memory_percent,
    )
    if not ok:
        _log_load_aguardando(reason)
        return False
    return True


def _esperar_corel_livre(cfg: WorkerConfig) -> bool:
    intervalo = max(3, cfg.poll_interval_sec)
    return aguardar_corel_disponivel(
        intervalo,
        should_stop=_should_stop,
        on_waiting=_log_corel_aguardando,
    )


def _build_api_client(cfg: WorkerConfig) -> PapelariaWorkerApiClient:
    if cfg.ssl_verify is False:
        import urllib3

        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        logging.warning(
            "ssl_verify=false — certificado HTTPS do servidor não será validado."
        )
    return PapelariaWorkerApiClient(
        cfg.api_base_url,
        cfg.worker_secret,
        cfg.worker_id,
        ssl_verify=cfg.ssl_verify,
    )


def _setup_logging(logs_dir: str, *, console: bool = True) -> None:
    os.makedirs(logs_dir, exist_ok=True)
    log_file = Path(logs_dir) / f"worker_{datetime.now():%Y%m%d}.log"

    handlers: list[logging.Handler] = [
        logging.FileHandler(log_file, encoding="utf-8"),
    ]
    if console:
        handlers.insert(0, logging.StreamHandler(sys.stdout))

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=handlers,
    )


def _handle_signal(signum, _frame):
    global _shutdown
    # Não usar logging aqui — handler pode disparar durante I/O do logger (reentrant).
    _shutdown = True


def resolve_create_models_dir(cfg: WorkerConfig, job: dict) -> str:
    """Pasta dos .cdr de create — sempre modelos WEB (prova_web e prova_email)."""
    _ = job
    return cfg.models_dir


def resolve_create_arquivo(job: dict) -> str:
    """Arquivo do modelo WEB; alias CSP não é mais usado no create."""
    return str(job.get("arquivo_modelo") or "")


def base_cdr_da_os(job: dict) -> str:
    """Corel existente na pasta da OS a usar no lugar do modelo (create)."""
    return str(job.get("base_cdr_path") or "").strip()


def _caminho_modelo_produto(cfg: WorkerConfig, job: dict) -> str | None:
    """Modelo do produto (formato esperado) — None se indisponível."""
    try:
        return _resolve_model_path(
            resolve_create_models_dir(cfg, job),
            resolve_create_arquivo(job),
        )
    except FileNotFoundError:
        return None


def pdf_fonte_do_job(job: dict) -> str:
    """PDF final (pasta da OS) a importar no CorelDRAW — «Gerar Corel» do modo Prova PDF."""
    return str(job.get("source_pdf_path") or "").strip()


def _caminho_modelo_create(cfg: WorkerConfig, job: dict) -> str:
    base = base_cdr_da_os(job)
    if base:
        return base
    return _resolve_model_path(
        resolve_create_models_dir(cfg, job),
        resolve_create_arquivo(job),
    )


def _resolve_model_path(models_dir: str, arquivo_modelo: str) -> str:
    nome = (arquivo_modelo or "").strip()
    if not nome.lower().endswith(".cdr"):
        nome = f"{nome}.cdr"
    path = os.path.join(models_dir, nome)
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"Modelo .cdr não encontrado: {path}. "
            f"Verifique se '{nome}' existe em {models_dir}."
        )
    return path


def process_inspect(api: PapelariaWorkerApiClient, cfg: WorkerConfig, inspect: dict) -> None:
    global _processing_job
    _processing_job = True
    inspect_id = inspect["inspect_id"]
    local_cdr = os.path.join(cfg.temp_dir, "inspect", f"{inspect_id}.cdr")
    try:
        _ativar_protecao_suspensao(cfg)
        logging.info("Inspecionando .cdr %s — %s", inspect_id, inspect.get("filename"))
        if not _esperar_corel_livre(cfg):
            api.fail_inspect(inspect_id, "CorelDRAW indisponível para inspeção.")
            return
        api.download_inspect_cdr(inspect_id, local_cdr)
        modelo_inspect: str | None = None
        if str(inspect.get("modelo_arquivo") or "").strip():
            try:
                modelo_inspect = _resolve_model_path(
                    cfg.models_dir, str(inspect["modelo_arquivo"])
                )
            except FileNotFoundError:
                modelo_inspect = None
        nomes_inspect = [
            str(n) for n in (inspect.get("nomes") or []) if str(n or "").strip()
        ]
        result = inspecionar_cdr(
            local_cdr,
            corel_visible=cfg.corel_visible,
            modelo_produto_path=modelo_inspect,
            nomes=nomes_inspect or None,
            cache_dir=os.path.join(cfg.temp_dir, "_models_cache"),
        )
        api.complete_inspect(
            inspect_id,
            campos=result.get("campos") or {},
            variaveis=result.get("variaveis") or [],
            preview_layout=result.get("preview_layout"),
            ocorrencias=result.get("ocorrencias"),
        )
        logging.info(
            "Inspeção %s concluída — %s campo(s), %s variável(is).",
            inspect_id,
            len(result.get("campos") or {}),
            len(result.get("variaveis") or []),
        )
    except (CorelGenerationError, FileNotFoundError, OSError) as exc:
        msg = humanizar_erro_corel(exc)
        logging.error("Inspeção %s falhou: %s", inspect_id, msg)
        reset_corel_session()
        api.fail_inspect(inspect_id, msg)
    except PapelariaWorkerApiError as exc:
        logging.error("Inspeção %s — erro API: %s", inspect_id, exc)
        try:
            api.fail_inspect(inspect_id, str(exc))
        except PapelariaWorkerApiError:
            pass
    except Exception as exc:
        msg = humanizar_erro_corel(exc)
        logging.exception("Inspeção %s falhou (inesperado): %s", inspect_id, msg)
        reset_corel_session()
        api.fail_inspect(inspect_id, msg)
    finally:
        _processing_job = False
        finalizar_trabalho_corel()
        if os.path.isfile(local_cdr):
            try:
                os.remove(local_cdr)
            except OSError:
                pass


def _prova_source_pdf(result, base_pdf: str) -> str:
    """
    PDF de origem da prova do cliente: o completo (com contornos de referência)
    quando o PDF Base do JDF saiu sem eles; senão o próprio PDF Base.
    """
    prova_pdf = str(getattr(result, "prova_pdf_path", "") or "").strip()
    if prova_pdf and os.path.isfile(prova_pdf):
        return prova_pdf
    return base_pdf


def process_job(api: PapelariaWorkerApiClient, cfg: WorkerConfig, job: dict) -> None:
    global _processing_job
    _processing_job = True
    try:
        _process_job_body(api, cfg, job)
    finally:
        _processing_job = False


def _process_job_body(api: PapelariaWorkerApiClient, cfg: WorkerConfig, job: dict) -> None:
    job_id = int(job["job_id"])
    _ativar_protecao_suspensao(cfg)
    logging.info("Processando job #%s — OS %s/%s", job_id, job["nro"], job["ano"])

    tipo_job = resolve_worker_tipo_job(job)
    output_dir = job["output_dir"]
    cdr_name = str(job.get("output_cdr_name") or "").strip()
    pdf_name = str(job.get("output_pdf_name") or "").strip()
    output_cdr = os.path.join(output_dir, cdr_name) if cdr_name else ""
    output_pdf = os.path.join(output_dir, pdf_name)

    if tipo_job not in KNOWN_WORKER_TIPOS:
        msg = f"Tipo de job não suportado: {tipo_job}"
        logging.error("Job #%s — %s", job_id, msg)
        api.fail(job_id, msg, retryable=False)
        return

    if tipo_job == TIPO_JOB_IMPOSICAO:
        if job.get("pre_impresso_pipeline"):
            lote = job.get("juntada_lote") or []
            if not lote:
                api.fail(
                    job_id,
                    "Imposição pré-impressa sem juntada_lote.",
                    retryable=False,
                )
                return
            for item in lote:
                if item.get("pre_pdf_pronto"):
                    # Arte já gerada pelo servidor a partir do PDF base.
                    continue
                cdr = str(item.get("cdr_path") or "").strip()
                if not cdr or not os.path.isfile(cdr):
                    api.fail(
                        job_id,
                        f"CDR ausente para pré-impresso: {cdr or '(vazio)'}",
                        retryable=False,
                    )
                    return
        else:
            jdf_dir = str(job.get("jdf_output_dir") or output_dir or "").strip()
            base_pdf = str(job.get("base_pdf_path") or "").strip()
            missing_imp = []
            if not job.get("jdf_xml"):
                missing_imp.append("jdf_xml")
            if not jdf_dir:
                missing_imp.append("jdf_output_dir")
            if not base_pdf or not os.path.isfile(base_pdf):
                missing_imp.append(f"base_pdf={base_pdf or '(vazio)'}")
            if missing_imp:
                msg = "Pré-validação JDF falhou: " + "; ".join(missing_imp)
                logging.error("Job #%s — %s", job_id, msg)
                api.fail(job_id, msg, retryable=False)
                return
            try:
                os.makedirs(jdf_dir, exist_ok=True)
            except OSError as exc:
                api.fail(job_id, f"Hotfolder JDF inacessível: {exc}", retryable=False)
                return
    elif tipo_job == TIPO_JOB_EXPORT_EXISTING_CDR:
        input_cdr = (job.get("input_cdr_path") or "").strip()
        try:
            validar_acesso_export_cdr(input_cdr, output_dir)
        except CorelGenerationError as exc:
            logging.error(
                "Job #%s — pré-validação %s falhou: %s",
                job_id,
                tipo_job,
                exc,
            )
            api.fail(job_id, str(exc), retryable=False)
            return
    elif tipo_job == TIPO_JOB_CREDENCIAIS_DEPOL:
        dados_pre = job.get("dados") or {}
        jpg_dir = str(dados_pre.get("jpg_dir") or "").strip()
        svg_dir = str(dados_pre.get("svg_dir") or "").strip()
        missing = []
        if not jpg_dir or not os.path.isdir(jpg_dir):
            missing.append(f"jpg_dir={jpg_dir or '(vazio)'}")
        if not svg_dir or not os.path.isdir(svg_dir):
            missing.append(f"svg_dir={svg_dir or '(vazio)'}")
        if not os.path.isdir(output_dir):
            try:
                os.makedirs(output_dir, exist_ok=True)
            except OSError:
                missing.append(f"output_dir={output_dir}")
        if missing:
            msg = "Pré-validação DEPOL falhou: " + "; ".join(missing)
            logging.error("Job #%s — %s", job_id, msg)
            api.fail(job_id, msg, retryable=False)
            return
    elif tipo_job == TIPO_JOB_TIMBRADO_A4_DIGITAL:
        templates_dir = resolve_timbrado_a4_digital_templates_dir(
            cfg.models_dir,
            getattr(cfg, "timbrado_a4_digital_templates_dir", "") or "",
        )
        cab_img = str(job.get("cabecalho_img") or "").strip()
        rod_img = str(job.get("rodape_img") or "").strip()
        try:
            if not cab_img or not os.path.isfile(cab_img):
                raise CorelGenerationError(
                    "Imagem de cabeçalho (Prova PDF) ausente no payload do job."
                )
            if not rod_img or not os.path.isfile(rod_img):
                raise CorelGenerationError(
                    "Imagem de rodapé (Prova PDF) ausente no payload do job."
                )
            if not os.path.isdir(templates_dir):
                raise CorelGenerationError(
                    f"Pasta de templates Timbrado A4 Digital indisponível: {templates_dir}"
                )
            if not os.path.isdir(output_dir):
                try:
                    os.makedirs(output_dir, exist_ok=True)
                except OSError as exc:
                    raise CorelGenerationError(
                        f"Pasta de saída Timbrado Digital indisponível: {output_dir} ({exc})"
                    ) from exc
        except CorelGenerationError as exc:
            logging.error("Job #%s — pré-validação Timbrado Digital falhou: %s", job_id, exc)
            api.fail(job_id, str(exc), retryable=False)
            return
    else:
        models_cache_dir = os.path.join(cfg.temp_dir, "_models_cache")
        try:
            if pdf_fonte_do_job(job):
                validar_pdf_fonte(pdf_fonte_do_job(job), output_dir)
            else:
                caminho_modelo = _caminho_modelo_create(cfg, job)
                validar_acesso_job(
                    caminho_modelo,
                    output_dir,
                    models_cache_dir=models_cache_dir,
                )
        except (CorelGenerationError, FileNotFoundError) as exc:
            logging.error("Job #%s — pré-validação falhou: %s", job_id, exc)
            api.fail(job_id, str(exc), retryable=False)
            return

    stop_heartbeat = threading.Event()
    cancel_requested = threading.Event()
    cancel_reason = {"text": "Job cancelado pelo usuário."}

    def _abortar_corel_por_cancelamento() -> None:
        encerrar_corel_forcadamente(matar_processo=cfg.kill_corel_on_timeout)

    def _heartbeat_while_processing() -> None:
        while not stop_heartbeat.wait(10):
            try:
                hb = api.heartbeat(
                    _heartbeat_meta(cfg, processing_job_id=job_id)
                )
                if hb.get("cancelled_job_id") == job_id:
                    cancel_requested.set()
                    cancel_reason["text"] = str(
                        hb.get("cancelled_reason")
                        or "Job cancelado ou redirecionado para outro worker."
                    )
                    logging.info(
                        "Job #%s cancelado/redirecionado — encerrando Corel (%s).",
                        job_id,
                        cancel_reason["text"],
                    )
                    _abortar_corel_por_cancelamento()
            except PapelariaWorkerApiError as exc:
                logging.warning("Heartbeat durante job #%s falhou: %s", job_id, exc)

    heartbeat_thread = threading.Thread(
        target=_heartbeat_while_processing,
        name=f"papelaria-hb-{job_id}",
        daemon=True,
    )
    heartbeat_thread.start()

    try:
        if tipo_job == TIPO_JOB_EXPORT_EXISTING_CDR:
            input_cdr = (job.get("input_cdr_path") or "").strip()
            api.append_log(
                job_id,
                f"Iniciando exportação de prova — {os.path.basename(input_cdr)}",
                "info",
            )
            result = exportar_prova_de_cdr_existente(
                caminho_cdr=input_cdr,
                temp_dir=cfg.temp_dir,
                output_pdf_path=output_pdf,
                output_cdr_path=output_cdr or None,
                corel_visible=cfg.corel_visible,
                job_timeout_sec=cfg.job_timeout_sec,
                job_id=job_id,
            )
            # Mesmo pós-processamento de create: Prova e-mail A4 ou ProvaN web.
            prova_modo = str(job.get("prova_modo") or "").strip()
            prova_email = prova_modo == "prova_email"
            prova_web = prova_modo == "prova_web" or not prova_modo
            if prova_email and not cancel_requested.is_set():
                prova_name = str(job.get("prova_email_pdf_name") or "").strip()
                if not prova_name:
                    raise CorelGenerationError(
                        "Modo Prova e-mail sem prova_email_pdf_name no payload."
                    )
                carimbo = montar_carimbo_prova_email(
                    nro=int(job["nro"]),
                    ano=int(job["ano"]),
                    prova_numero=resolve_prova_numero(job),
                    produto_nome=str(job.get("produto") or "").strip() or None,
                )
                prova_path = os.path.join(output_dir, prova_name)
                api.append_log(
                    job_id,
                    (
                        "Prova e-mail A4 — carimbo "
                        f"{carimbo['TipoOSint']} {carimbo['OSint']} "
                        f"prova {carimbo['ProvaNroInt']} em {carimbo['DataInt']}"
                    ),
                    "info",
                )
                template_pdf = str(job.get("prova_email_template_pdf") or "").strip()
                if template_pdf:
                    api.append_log(
                        job_id,
                        f"Prova e-mail — usando PDF padrão: {os.path.basename(template_pdf)}",
                        "info",
                    )
                a4_logs = compose_prova_email_a4(
                    base_pdf_path=_prova_source_pdf(result, output_pdf),
                    output_pdf_path=prova_path,
                    carimbo=carimbo,
                    template_pdf_path=template_pdf or None,
                )
                result.logs.extend(a4_logs)
                pdf_name = prova_name
                result.pdf_path = prova_path
            elif prova_web and not cancel_requested.is_set():
                prova_web_name = str(job.get("prova_web_pdf_name") or "").strip()
                # DFS pode atrasar a visibilidade do BaseSefoc.pdf recém-gravado.
                base_pdf_ok = os.path.isfile(output_pdf)
                if not base_pdf_ok:
                    for _ in range(5):
                        time.sleep(0.4)
                        if os.path.isfile(output_pdf):
                            base_pdf_ok = True
                            break
                if prova_web_name and base_pdf_ok:
                    prova_web_path = os.path.join(output_dir, prova_web_name)
                    try:
                        archive = copy_pdf_without_blank_pages(
                            _prova_source_pdf(result, output_pdf),
                            prova_web_path,
                        )
                        kept = summarize_kept_pages(
                            archive.get("kept_pages") or []
                        )
                        src_pages = int(archive.get("source_pages") or 0)
                        kept_count = int(archive.get("kept_count") or 0)
                        msg = (
                            f"Prova web arquivada: {prova_web_name} "
                            f"({kept_count}/{src_pages} págs.; manteve {kept}; "
                            "BaseSefoc com brancos intacto)"
                        )
                    except Exception as archive_exc:
                        if os.path.isfile(prova_web_path):
                            os.remove(prova_web_path)
                        shutil.copy2(
                            _prova_source_pdf(result, output_pdf), prova_web_path
                        )
                        msg = (
                            f"Prova web arquivada (cópia integral — falha ao "
                            f"filtrar brancos: {archive_exc}): {prova_web_name}"
                        )
                    result.logs.append(msg)
                    api.append_log(job_id, msg, "info")
                    if os.path.isfile(prova_web_path):
                        pdf_name = prova_web_name
                        result.pdf_path = prova_web_path
                elif prova_web_name and not base_pdf_ok:
                    msg = (
                        f"Prova web não arquivada: BaseSefoc.pdf ausente em "
                        f"{output_dir} (esperado {os.path.basename(output_pdf)})."
                    )
                    result.logs.append(msg)
                    api.append_log(job_id, msg, "warning")
        elif tipo_job == TIPO_JOB_IMPOSICAO:
            if job.get("pre_impresso_pipeline"):
                from corel_generator import exportar_pdf_pre_impresso
                import fitz

                lote = list(job.get("juntada_lote") or [])
                pre_logs: list[str] = []
                pre_pdfs: list[str] = []
                for item in lote:
                    cdr = str(item.get("cdr_path") or "")
                    pre_path = str(item.get("pre_pdf_path") or "")
                    if item.get("pre_pdf_pronto") and os.path.isfile(pre_path):
                        # PDF base sem Brasão já gerado pelo servidor (sem .cdr).
                        api.append_log(
                            job_id,
                            f"Pré-impresso do servidor: {os.path.basename(pre_path)}",
                            "info",
                        )
                        pre_pdfs.append(pre_path)
                        continue
                    api.append_log(
                        job_id,
                        f"Pré-impresso — exportando sem Brasao: "
                        f"{os.path.basename(pre_path)}",
                        "info",
                    )
                    item_logs = exportar_pdf_pre_impresso(
                        cdr,
                        pre_path,
                        temp_dir=cfg.temp_dir,
                        corel_visible=cfg.corel_visible,
                    )
                    pre_logs.extend(item_logs)
                    if not os.path.isfile(pre_path):
                        raise CorelGenerationError(
                            f"PDF pré-impresso não gerado: {pre_path}"
                        )
                    pre_pdfs.append(pre_path)

                gang_path = str(job.get("gang_pdf_path") or "").strip()
                if not gang_path:
                    raise CorelGenerationError("gang_pdf_path ausente no job.")
                os.makedirs(os.path.dirname(gang_path) or ".", exist_ok=True)
                # Expande por slot (Pasta=2 pastas; Timbrado=4).
                # Com juntada_slot_map, a ordem das páginas segue a grade da folha.
                # Sem mapa: 1 OS na Pasta → 2 slots → arte duplicada em bloco.
                art_by_slot: list[str] = []
                slot_map = list(job.get("juntada_slot_map") or [])
                if slot_map:
                    by_key = {
                        (int(item["ano"]), int(item["nro"])): src
                        for item, src in zip(lote, pre_pdfs)
                    }
                    for entry in sorted(slot_map, key=lambda e: int(e.get("slot") or 0)):
                        key = (int(entry["ano"]), int(entry["nro"]))
                        src = by_key.get(key)
                        if not src:
                            raise CorelGenerationError(
                                f"Slot {entry.get('slot')}: OS {key[1]:05d}/{key[0]} "
                                "sem PDF pré-impresso no lote."
                            )
                        art_by_slot.append(src)
                else:
                    for item, src in zip(lote, pre_pdfs):
                        copies = max(1, int(item.get("slots") or 1))
                        art_by_slot.extend([src] * copies)

                # Pasta/Timbrado: PDF multipágina com uma arte por slot.
                # Posição na folha e marcas ficam no JDF Layout (API).
                out = fitz.open()
                try:
                    for src in art_by_slot:
                        with fitz.open(src) as doc:
                            if doc.page_count < 1:
                                raise CorelGenerationError(
                                    f"PDF pré-impresso sem páginas: {src}"
                                )
                            out.insert_pdf(doc, from_page=0, to_page=0)
                    out.save(gang_path)
                finally:
                    out.close()
                msg = (
                    f"PDF ganged pré-impresso: {os.path.basename(gang_path)} "
                    f"({len(art_by_slot)} página(s), duplicadas por slot)."
                )
                pre_logs.append(msg)
                api.append_log(job_id, msg, "info")
                result = GenerationResult(
                    cdr_path="",
                    pdf_path=gang_path,
                    logs=pre_logs,
                )
                pdf_name = os.path.basename(gang_path)
                output_pdf = gang_path
            else:
                jdf_xml = str(job.get("jdf_xml") or "")
                jdf_dir = str(
                    job.get("jdf_output_dir") or job.get("output_dir") or ""
                ).strip()
                jdf_name = str(job.get("jdf_filename") or pdf_name or "").strip()
                if not jdf_xml or not jdf_dir or not jdf_name:
                    raise CorelGenerationError(
                        "Job de imposição incompleto "
                        "(jdf_xml / jdf_output_dir / jdf_filename)."
                    )
                api.append_log(
                    job_id,
                    f"Gravando JDF Apogee — {jdf_name}",
                    "info",
                )
                os.makedirs(jdf_dir, exist_ok=True)
                jdf_path = os.path.normpath(os.path.join(jdf_dir, jdf_name))
                with open(jdf_path, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(jdf_xml)
                if not os.path.isfile(jdf_path):
                    raise CorelGenerationError(f"Falha ao gravar JDF: {jdf_name}")
                result = GenerationResult(
                    cdr_path="",
                    pdf_path=jdf_path,
                    logs=[f"JDF enviado ao Apogee: {jdf_name}"],
                )
                pdf_name = jdf_name
                output_pdf = jdf_path
        elif tipo_job == TIPO_JOB_CREDENCIAIS_DEPOL:
            dados = job.get("dados") or {}
            n_itens = len(dados.get("itens") or [])
            api.append_log(
                job_id,
                f"Iniciando Credenciais DEPOL — {n_itens} página(s)",
                "info",
            )
            result = gerar_credenciais_depol(
                dados=dados,
                temp_dir=cfg.temp_dir,
                output_cdr_path=output_cdr,
                output_pdf_path=output_pdf,
                corel_visible=cfg.corel_visible,
                job_timeout_sec=cfg.job_timeout_sec,
                job_id=job_id,
            )
        elif tipo_job == TIPO_JOB_TIMBRADO_A4_DIGITAL:
            templates_dir = resolve_timbrado_a4_digital_templates_dir(
                cfg.models_dir,
                getattr(cfg, "timbrado_a4_digital_templates_dir", "") or "",
            )
            api.append_log(
                job_id,
                "Iniciando Timbrado A4 Digital (PDF → DOCX Cor/PB)",
                "info",
            )
            result = gerar_timbrado_a4_digital_de_imagens(
                cabecalho_img=str(job.get("cabecalho_img") or ""),
                rodape_img=str(job.get("rodape_img") or ""),
                templates_dir=templates_dir,
                temp_dir=cfg.temp_dir,
                output_dir=output_dir,
                output_docx_cor=str(job.get("output_docx_cor") or ""),
                output_docx_pb=str(job.get("output_docx_pb") or ""),
                job_timeout_sec=cfg.job_timeout_sec,
                job_id=job_id,
            )
        elif tipo_job == TIPO_JOB_CREATE:
            modelo = {
                "produto": job.get("produto"),
                "cores": job.get("cores"),
                "campos": job.get("campos") or {},
            }
            dados = job.get("dados") or {}
            pdf_fonte = pdf_fonte_do_job(job)
            caminho_modelo = pdf_fonte or _caminho_modelo_create(cfg, job)
            usa_corel_da_os = bool(base_cdr_da_os(job)) and not pdf_fonte
            prova_modo = str(job.get("prova_modo") or "").strip()
            prova_email = prova_modo == "prova_email"
            prova_web = prova_modo == "prova_web" or not prova_modo
            if pdf_fonte:
                api.append_log(
                    job_id,
                    f"Gerar Corel a partir do PDF final — {os.path.basename(pdf_fonte)} "
                    "(texto editável, sem o modelo .cdr)",
                    "info",
                )
                result = gerar_cdr_de_pdf(
                    pdf_path=pdf_fonte,
                    temp_dir=cfg.temp_dir,
                    output_cdr_path=output_cdr,
                    output_pdf_path=output_pdf,
                    corel_visible=cfg.corel_visible,
                    job_timeout_sec=cfg.job_timeout_sec,
                    job_id=job_id,
                )
            else:
                api.append_log(
                    job_id,
                    (
                        "Iniciando geração WEB — Corel da pasta da OS "
                        f"{os.path.basename(caminho_modelo)} (campos aplicados sobre ele)"
                        if usa_corel_da_os
                        else f"Iniciando geração WEB — modelo {os.path.basename(caminho_modelo)}"
                    ),
                    "info",
                )
                result = gerar_arquivo_corel(
                    modelo=modelo,
                    dados=dados,
                    caminho_modelo=caminho_modelo,
                    temp_dir=cfg.temp_dir,
                    output_cdr_path=output_cdr,
                    output_pdf_path=output_pdf,
                    corel_visible=cfg.corel_visible,
                    job_timeout_sec=cfg.job_timeout_sec,
                    job_id=job_id,
                    preview_config=job.get("preview_config"),
                    campos_dinamicos_layout=job.get("campos_dinamicos_layout"),
                    exclusoes=job.get("exclusoes") or [],
                    carimbo=None,
                    pdf_somente_primeira_pagina=False,
                    base_cdr_da_os=usa_corel_da_os,
                    modelo_produto_path=(
                        _caminho_modelo_produto(cfg, job) if usa_corel_da_os else None
                    ),
                    aplicar_campos=not (
                        usa_corel_da_os and bool(job.get("manter_dados_corel"))
                    ),
                    objetos_produto=job.get("campos_produto_objetos") or None,
                )
            if prova_email and not cancel_requested.is_set():
                prova_name = str(job.get("prova_email_pdf_name") or "").strip()
                if not prova_name:
                    raise CorelGenerationError(
                        "Modo Prova e-mail sem prova_email_pdf_name no payload."
                    )
                carimbo = montar_carimbo_prova_email(
                    nro=int(job["nro"]),
                    ano=int(job["ano"]),
                    prova_numero=resolve_prova_numero(job),
                    produto_nome=str(job.get("produto") or "").strip() or None,
                )
                prova_path = os.path.join(output_dir, prova_name)
                api.append_log(
                    job_id,
                    (
                        "Prova e-mail A4 — carimbo "
                        f"{carimbo['TipoOSint']} {carimbo['OSint']} "
                        f"prova {carimbo['ProvaNroInt']} em {carimbo['DataInt']}"
                    ),
                    "info",
                )
                template_pdf = str(job.get("prova_email_template_pdf") or "").strip()
                if template_pdf:
                    api.append_log(
                        job_id,
                        f"Prova e-mail — usando PDF padrão: {os.path.basename(template_pdf)}",
                        "info",
                    )
                a4_logs = compose_prova_email_a4(
                    base_pdf_path=_prova_source_pdf(result, output_pdf),
                    output_pdf_path=prova_path,
                    carimbo=carimbo,
                    template_pdf_path=template_pdf or None,
                )
                result.logs.extend(a4_logs)
                # UI / e-mail / portal usam o A4 carimbado; BaseSefoc.pdf permanece no disco.
                pdf_name = prova_name
                result.pdf_path = prova_path
            elif prova_web and not cancel_requested.is_set():
                # Arquiva ProvaN sem brancos; BaseSefoc permanece no disco.
                # A visualização / ArquivoPdfGerado passa a apontar para ProvaN.
                prova_web_name = str(job.get("prova_web_pdf_name") or "").strip()
                base_pdf_ok = os.path.isfile(output_pdf)
                if not base_pdf_ok:
                    for _ in range(5):
                        time.sleep(0.4)
                        if os.path.isfile(output_pdf):
                            base_pdf_ok = True
                            break
                if prova_web_name and base_pdf_ok:
                    prova_web_path = os.path.join(output_dir, prova_web_name)
                    try:
                        archive = copy_pdf_without_blank_pages(
                            _prova_source_pdf(result, output_pdf),
                            prova_web_path,
                        )
                        kept = summarize_kept_pages(
                            archive.get("kept_pages") or []
                        )
                        src_pages = int(archive.get("source_pages") or 0)
                        kept_count = int(archive.get("kept_count") or 0)
                        msg = (
                            f"Prova web arquivada: {prova_web_name} "
                            f"({kept_count}/{src_pages} págs.; manteve {kept}; "
                            "BaseSefoc com brancos intacto)"
                        )
                    except Exception as archive_exc:
                        if os.path.isfile(prova_web_path):
                            os.remove(prova_web_path)
                        shutil.copy2(
                            _prova_source_pdf(result, output_pdf), prova_web_path
                        )
                        msg = (
                            f"Prova web arquivada (cópia integral — falha ao "
                            f"filtrar brancos: {archive_exc}): {prova_web_name}"
                        )
                    result.logs.append(msg)
                    api.append_log(job_id, msg, "info")
                    if os.path.isfile(prova_web_path):
                        pdf_name = prova_web_name
                        result.pdf_path = prova_web_path
                elif prova_web_name and not base_pdf_ok:
                    msg = (
                        f"Prova web não arquivada: BaseSefoc.pdf ausente em "
                        f"{output_dir} (esperado {os.path.basename(output_pdf)})."
                    )
                    result.logs.append(msg)
                    api.append_log(job_id, msg, "warning")
        else:
            raise CorelGenerationError(f"Tipo de job não suportado: {tipo_job}")
        if cancel_requested.is_set():
            api.append_log(
                job_id,
                f"{cancel_reason['text']} — arquivos descartados.",
                "warning",
            )
            logging.info(
                "Job #%s cancelado — resultado descartado (%s / %s).",
                job_id,
                cdr_name,
                pdf_name,
            )
            return

        log_resumo = "; ".join(result.logs[-5:]) if result.logs else "OK"
        cdr_for_complete = cdr_name
        artefatos_complete = None
        if tipo_job == TIPO_JOB_IMPOSICAO:
            cdr_for_complete = ""
            if job.get("pre_impresso_pipeline"):
                pdf_name = os.path.basename(
                    str(job.get("gang_pdf_path") or pdf_name or "")
                )
            else:
                pdf_name = str(job.get("jdf_filename") or pdf_name or "")
        elif tipo_job == TIPO_JOB_EXPORT_EXISTING_CDR:
            # Preferir BaseSefoc.cdr gerado na conversão BordaF; senão o CDR de origem.
            result_cdr = str(getattr(result, "cdr_path", "") or "").strip()
            if result_cdr and os.path.isfile(result_cdr):
                cdr_for_complete = os.path.basename(result_cdr)
            else:
                input_cdr = (job.get("input_cdr_path") or "").strip()
                cdr_for_complete = (
                    os.path.basename(input_cdr) if input_cdr else cdr_name
                )
        elif tipo_job == TIPO_JOB_TIMBRADO_A4_DIGITAL:
            cdr_for_complete = ""
            pdf_name = ""
            artefatos_complete = list(getattr(result, "artefatos", []) or [])
        try:
            api.complete(
                job_id,
                cdr_for_complete,
                pdf_name,
                log_resumo=log_resumo,
                artefatos=artefatos_complete,
            )
        except PapelariaWorkerApiError as exc:
            if exc.status_code == 400 and "cancelado" in str(exc).lower():
                logging.info("Job #%s já cancelado na API — resultado descartado.", job_id)
                return
            raise
        logging.info(
            "Job #%s concluído — %s / %s (pasta: %s)",
            job_id,
            cdr_for_complete or (artefatos_complete or ["artefatos"])[0],
            pdf_name or "",
            output_dir,
        )
    except CorelTomadoPeloUsuarioError as exc:
        # Nunca encerrar o Corel aqui: agora ele é do designer.
        logging.warning("Job #%s: %s", job_id, exc)
        api.fail(job_id, str(exc), retryable=True)
    except (CorelGenerationError, FileNotFoundError, OSError) as exc:
        tb = traceback.format_exc()
        msg_usuario = humanizar_erro_corel(exc)
        logging.error("Job #%s falhou: %s", job_id, msg_usuario)
        # Garante que CorelDRW não fique aberto travando a fila do worker
        encerrar_corel_forcadamente(matar_processo=True)
        msg_lower = msg_usuario.lower()
        retryable = isinstance(exc, CorelGenerationError) and (
            "timeout" in msg_lower
            or "desconectado" in msg_lower
            or "não respondeu" in msg_lower
        )
        api.fail(job_id, msg_usuario, log_resumo=tb[-3000:], retryable=retryable)
    except Exception as exc:
        tb = traceback.format_exc()
        msg_usuario = humanizar_erro_corel(exc)
        logging.error("Job #%s falhou (inesperado): %s", job_id, msg_usuario)
        encerrar_corel_forcadamente(matar_processo=True)
        api.fail(job_id, msg_usuario, log_resumo=tb[-3000:], retryable=False)
    finally:
        stop_heartbeat.set()
        heartbeat_thread.join(timeout=3)
        cleanup_temp_dir(cfg.temp_dir, job_id)
        finalizar_trabalho_corel()


def run_loop(cfg: WorkerConfig) -> int:
    global _last_auto_update_check
    api = _build_api_client(cfg)
    os.makedirs(cfg.temp_dir, exist_ok=True)
    os.makedirs(cfg.logs_dir, exist_ok=True)
    _ativar_protecao_suspensao(cfg)

    if cfg.auto_update_enabled and is_frozen():
        _last_auto_update_check = 0.0
        _maybe_auto_update(cfg)

    try:
        return _run_loop_inner(api, cfg)
    finally:
        _liberar_protecao_suspensao(cfg)


def _verificar_corel_ocioso_no_loop() -> None:
    estado = verificar_corel_ocioso()
    if estado == "tomado":
        logging.info(
            "CorelDRAW mantido aberto passou a ser usado nesta máquina — "
            "worker soltou a instância (sem fechar)."
        )
    elif estado == "fechado":
        logging.info("CorelDRAW ocioso encerrado (fim do keep-warm).")


def _run_loop_inner(api: PapelariaWorkerApiClient, cfg: WorkerConfig) -> int:
    logging.info(
        "Worker %s iniciado — API %s",
        cfg.worker_id,
        cfg.api_base_url,
    )
    configurar_keep_warm(cfg.corel_keep_warm_sec)
    if cfg.corel_keep_warm_sec:
        logging.info(
            "CorelDRAW fica aberto por até %s s após cada trabalho (keep-warm).",
            cfg.corel_keep_warm_sec,
        )

    logging.info("Verificando se o CorelDRAW está livre nesta máquina...")
    if not _esperar_corel_livre(cfg):
        logging.info("Worker encerrado antes de iniciar (Corel ainda em uso).")
        return 0

    try:
        hb = api.heartbeat(_heartbeat_meta(cfg, event="startup", version="1.0"))
        requeued = hb.get("requeued_jobs") or []
        if requeued:
            logging.info(
                "Jobs reenfileirados após reinício do worker: %s",
                requeued,
            )
        logging.info("Heartbeat OK: %s", hb.get("heartbeat_em"))
    except PapelariaWorkerApiError as exc:
        logging.error("Falha no heartbeat inicial: %s", exc)
        return 1

    while not _shutdown:
        try:
            api.heartbeat(_heartbeat_meta(cfg))
            _verificar_corel_ocioso_no_loop()
            if corel_em_uso_externamente():
                _log_corel_aguardando()
                time.sleep(max(3, cfg.poll_interval_sec))
                continue
            _reset_corel_wait_log()
            if not _pode_claim_local(cfg):
                time.sleep(max(3, cfg.poll_interval_sec))
                continue
            _reset_load_wait_log()
            # Leitura de .cdr é interativa (usuário esperando o modal) e curta:
            # vem antes das gerações da fila.
            inspect = api.claim_inspect()
            if inspect:
                process_inspect(api, cfg, inspect)
                continue
            job = api.claim()
            if job:
                process_job(api, cfg, job)
                continue
            _maybe_auto_update(cfg)
            time.sleep(max(2, cfg.poll_interval_sec))
        except PapelariaWorkerApiError as exc:
            logging.error("Erro API: %s", exc)
            time.sleep(max(5, cfg.poll_interval_sec))
        except Exception:
            logging.exception("Erro inesperado no loop do worker")
            time.sleep(max(5, cfg.poll_interval_sec))

    reset_corel_session()
    logging.info("Worker encerrado.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if is_frozen():
        os.chdir(application_dir())

    parser = argparse.ArgumentParser(description="SAGRA Papelaria CorelDRAW Worker")
    parser.add_argument(
        "--config",
        default=str(default_config_path()),
        help="Caminho do arquivo YAML de configuração",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="Perfil de API: dev|prod (default: prod no .exe, dev no python)",
    )
    parser.add_argument(
        "--test-connection",
        action="store_true",
        help="Testa conexão com API e encerra",
    )
    args = parser.parse_args(argv)

    if is_frozen() and config_embutida_no_exe():
        args.config = str(default_config_path())

    cfg = load_config(args.config, profile=args.profile)
    _setup_logging(cfg.logs_dir, console=not is_frozen())

    if not acquire_single_instance_lock(cfg.temp_dir):
        logging.error(
            "Outro worker Papelaria já está em execução neste PC. "
            "Corel COM não permite dois processos; use outro computador."
        )
        return 2

    profile_label = cfg.api_profile or "(plano)"
    logging.info("Perfil: %s — API %s", profile_label, cfg.api_base_url)
    if config_embutida_no_exe():
        logging.info("Configuração embutida no executável")

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    if args.test_connection:
        api = _build_api_client(cfg)
        try:
            result = api.test_connection()
            if is_frozen():
                logging.info("Conexão OK: %s", result)
            else:
                print("Conexão OK:", result)
            return 0
        except PapelariaWorkerApiError as exc:
            if is_frozen():
                logging.error("Falha na conexão: %s", exc)
            else:
                print("Falha:", exc)
            return 1

    return run_loop(cfg)


if __name__ == "__main__":
    raise SystemExit(main())
