"""Geração de imposição pelo perfil v2 (genérico, sem regras por produto).

Um produto × variante só usa este caminho quando o perfil está aprovado
(``AtivoV2``). Enquanto isso o fluxo antigo de ``papelaria_jobs_service``
continua intacto. O perfil é compilado para o mesmo formato de configuração
que o gerador de JDF já usa, então reenvio, nomes de arquivo, polling do
Apogee e finalização seguem o mesmo código.
"""
from __future__ import annotations

import copy
import json
import logging
import os
import re
from typing import Any, Optional

from services import papelaria_imposicao_perfil_service as perfil_svc
from services import papelaria_imposicao_perfil_store as store

logger = logging.getLogger(__name__)


def _jobs():
    from services import papelaria_jobs_service as jobs_svc

    return jobs_svc


# ---------------------------------------------------------------------------
# Candidatas à juntada
# ---------------------------------------------------------------------------


def _produtos_compativeis(perfil: dict[str, Any], produto_ancora: str) -> set[str]:
    nomes = {str(produto_ancora or "").strip().lower()}
    for item in (perfil.get("juntada") or {}).get("produtos_compativeis") or []:
        nomes.add(str(item).strip().lower())
    nomes.discard("")
    return nomes


def _tem_base_sefoc(ano: int, nro: int) -> bool:
    jobs = _jobs()
    try:
        sefoc = jobs.resolve_os_papelaria_dir(ano, nro, create=False)
    except Exception:
        return False
    if not os.path.isdir(sefoc):
        return False
    try:
        names = os.listdir(sefoc)
    except OSError:
        return False
    for name in names:
        low = name.lower()
        if low.endswith("basesefoc.pdf") or low.endswith("basesefoc.cdr"):
            return True
    # Prova no padrão antigo (A4) feita fora do sistema: a base é montada dela
    # na hora da imposição (mesmo processamento da réplica de SP).
    from services import papelaria_repeticao_service as rep_svc

    return rep_svc.prova_antiga_posterior(ano, nro, None) is not None


def listar_candidatas(
    *,
    ano: int,
    nro: int,
    produto: str,
    perfil: dict[str, Any],
) -> dict[str, Any]:
    """OSs que podem entrar na mesma folha, segundo as regras do perfil."""
    from database import db
    from services.papelaria_imposicao_juntada_service import _os_tiragem, _ultima_situacao

    jobs = _jobs()
    junt = perfil.get("juntada") or {}
    capacidade = perfil_svc.capacidade_juntada(perfil)
    situacao_os = _ultima_situacao(ano, nro)
    situacao = junt.get("situacao_candidatas") or situacao_os
    base = {
        "ancora": {"ano": ano, "nro": nro, "produto": produto},
        "situacao": situacao or "",
        "situacao_os": situacao_os or "",
        "max_slots": len(perfil["slots"]["frente"]),
        "max_os": capacidade,
        "regra": junt.get("regra_tiragem"),
        "layout": perfil_svc.layout_grade_juntada(perfil),
        "candidatas": [],
        "sugestao": [],
        "slots_sugeridos": [],
    }
    if not junt.get("ativo"):
        return base

    try:
        base["ancora"]["tiragem"] = jobs._load_os_tiragem(ano, nro)
    except Exception:
        return base
    try:
        base["ancora"]["label"] = jobs.get_os_folder_basename(ano, nro)
    except Exception:
        base["ancora"]["label"] = f"{int(nro):05d}"
    if not situacao:
        return base

    rows = db.execute_query(
        """
        SELECT p.NroProtocolo AS nro, p.AnoProtocolo AS ano,
               d.TipoPublicacaoLink AS produto,
               d.Tiragem AS tiragem,
               d.TiragemSolicitada AS tiragem_solicitada
        FROM tabAndamento a
        INNER JOIN tabProtocolos p
          ON p.NroProtocolo = a.NroProtocoloLink
         AND p.AnoProtocolo = a.AnoProtocoloLink
        LEFT JOIN tabDetalhesServico d
          ON p.NroProtocolo = d.NroProtocoloLinkDet
         AND p.AnoProtocolo = d.AnoProtocoloLinkDet
        WHERE a.UltimoStatus = 1
          AND a.SituacaoLink = %(situacao)s
          AND NOT (p.NroProtocolo = %(nro)s AND p.AnoProtocolo = %(ano)s)
        ORDER BY p.AnoProtocolo DESC, p.NroProtocolo DESC
        LIMIT 200
        """,
        {"situacao": situacao, "nro": int(nro), "ano": int(ano)},
    )
    aceitos = _produtos_compativeis(perfil, produto)
    for row in rows or []:
        cand_produto = str(row.get("produto") or "").strip()
        if cand_produto.lower() not in aceitos:
            continue
        cand_ano, cand_nro = int(row["ano"]), int(row["nro"])
        try:
            cand_tiragem = _os_tiragem(row)
        except ValueError:
            continue
        if not _tem_base_sefoc(cand_ano, cand_nro):
            continue
        try:
            alloc = perfil_svc.alocar_slots(perfil, [base["ancora"]["tiragem"], cand_tiragem])
        except ValueError:
            continue
        try:
            label = jobs.get_os_folder_basename(cand_ano, cand_nro)
        except Exception:
            label = f"{cand_nro:05d}"
        base["candidatas"].append(
            {
                "ano": cand_ano,
                "nro": cand_nro,
                "produto": cand_produto,
                "tiragem": cand_tiragem,
                "label": label,
                "slots_com_ancora": alloc["slots"],
                "total_slots_com_ancora": alloc["total_slots"],
            }
        )
    lote = perfil_svc.sugerir_lote(perfil, base["ancora"]["tiragem"], base["candidatas"])
    base["sugestao"] = lote["sugestao"]
    base["slots_sugeridos"] = lote["slots_sugeridos"]
    return base


# ---------------------------------------------------------------------------
# Preparação do JDF a partir do perfil
# ---------------------------------------------------------------------------


def _slots_ll(perfil: dict[str, Any], slots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Slots com x/y absolutos no sistema do PDF (canto inferior esquerdo)."""
    temp = copy.deepcopy(perfil)
    temp["slots"] = {"frente": slots, "verso": []}
    resolved = perfil_svc.slots_topo_esquerda(temp, face="frente")
    by_id = {s["id"]: s for s in resolved}
    folha = perfil_svc.folha_mm(perfil)
    if folha is None:
        raise ValueError("Perfil sem tamanho de folha.")
    out = []
    for slot in slots:
        pos = by_id.get(slot["id"])
        if pos is None:
            raise ValueError(f"Slot {slot['id']} sem posição resolvida.")
        out.append(
            {
                **slot,
                "x_ll": pos["x_mm"],
                "y_ll": perfil_svc.topo_para_pdf_ll(pos["y_mm"], pos["altura_mm"], folha[1]),
                "largura_mm": pos["largura_mm"],
                "altura_mm": pos["altura_mm"],
            }
        )
    return out


def preparar_config_pipeline(
    *,
    perfil: dict[str, Any],
    dados: dict[str, Any],
    ano: int,
    nro: int,
    sefoc_dir: str,
    gang_pdf_path: str,
    arte_dir: Optional[str] = None,
) -> tuple[dict[str, Any], str]:
    """
    Pipeline de arte pré-impressa: um slot por página do PDF combinado.

    Retorna (config_para_jdf, caminho_pdf_base). Com ``arte.rotacao = no_pdf``
    as páginas são giradas no PDF e o JDF só translada; com ``no_jdf`` a
    rotação vai no CTM de cada ContentObject.
    """
    from services import papelaria_jdf_service as jdf_svc

    jobs = _jobs()
    perfil = perfil_svc.normalize_perfil(perfil)
    slots_info = dados.get("juntada_slots") if isinstance(dados, dict) else None
    n_slots = 0
    if isinstance(slots_info, dict):
        try:
            n_slots = int(slots_info.get("total_slots") or 0)
        except (TypeError, ValueError):
            n_slots = 0
    if n_slots < 1:
        n_slots = len(perfil["slots"]["frente"])
    lote_slots = perfil_svc.slots_para_lote(perfil, n_slots)
    posicionados = _slots_ll(perfil, lote_slots)
    page = perfil_svc.pagina_mm(perfil)
    if page is None:
        raise ValueError("Arte pré-impressa exige tamanho de página fixo no perfil.")

    gang_src = os.path.normpath((gang_pdf_path or "").strip())
    if not gang_src or not os.path.isfile(gang_src):
        # Apagado (limpeza após o Apogee) ou nunca gerado: refaz a partir dos PDFs base.
        from services import papelaria_imposicao_arte_pdf as arte_pdf_svc

        if not (gang_pdf_path or "").strip():
            raise FileNotFoundError("PDF combinado (pré-impresso) ausente: (vazio)")
        arte_pdf_svc.garantir_pdfs_pre_impresso(dados if isinstance(dados, dict) else {}, gang_src)

    base_cfg = perfil_svc.compilar_config_jdf(perfil, slots_frente=lote_slots)
    cols = int(base_cfg["grid"]["colunas"])
    rows = int(base_cfg["grid"]["linhas"])
    if perfil["posicionamento"] == "grade":
        cells = [(int(s["col"]), int(s["row"])) for s in lote_slots]
    else:
        cells = perfil_svc.celulas_manual(perfil, lote_slots)[2]

    base_pdf = gang_src
    if perfil["arte"]["rotacao"] == "no_pdf":
        rotations = [int(s.get("rotacao") or 0) for s in lote_slots]
        while len(rotations) < jdf_svc.read_pdf_page_count(gang_src):
            rotations.append(0)
        prefix = jobs.get_os_folder_basename(ano, nro)
        baked = os.path.normpath(os.path.join(arte_dir or sefoc_dir, f"{prefix}-ImposicaoGang-Rotated.pdf"))
        base_pdf = jdf_svc.bake_page_rotations_into_pdf(
            source_pdf_path=gang_src,
            output_pdf_path=baked,
            rotations=rotations,
        )
        fw, fh = perfil_svc.footprint_mm(page[0], page[1], rotations[0] if rotations else 0)
        pagina_cfg = {"origem": "fixixa", "largura_mm": fw, "altura_mm": fh}
        ocupadas = [
            {"col": c, "row": r, "pagina": s["pagina"], "x_mm": round(s["x_ll"], 4), "y_mm": round(s["y_ll"], 4)}
            for s, (c, r) in zip(posicionados, cells)
        ]
    else:
        pagina_cfg = {"origem": "fixixa", "largura_mm": page[0], "altura_mm": page[1]}
        ocupadas = []
        for s, (c, r) in zip(posicionados, cells):
            entry: dict[str, Any] = {
                "col": c,
                "row": r,
                "pagina": s["pagina"],
                "x_mm": round(s["x_ll"], 4),
                "y_mm": round(s["y_ll"], 4),
            }
            if int(s.get("rotacao") or 0):
                entry["rotacao"] = int(s["rotacao"])
            ocupadas.append(entry)

    cfg = dict(base_cfg)
    cfg["pagina"] = pagina_cfg
    cfg["grid"] = {"colunas": cols, "linhas": rows, "ocupadas": ocupadas}
    if not dados.get("imposicao_interna"):
        cfg = _aplicar_marcas_op(
            cfg,
            perfil=perfil,
            nros=jobs._lote_nros_from_dados(dados, ano=ano, nro=nro),
            sefoc_dir=sefoc_dir,
            ano=ano,
            nro=nro,
        )
    return cfg, base_pdf


def _aplicar_marcas_op(
    cfg: dict[str, Any],
    *,
    perfil: dict[str, Any],
    nros: list[int],
    sefoc_dir: str,
    ano: int,
    nro: int,
) -> dict[str, Any]:
    """
    Prepara o PDF de marcas na pasta da OS (rede), onde o Apogee lê:
    - carimbar OP → cópia com os números das OPs;
    - PDF guardado no servidor → cópia simples;
    - caminho de rede informado → usado como está.
    """
    marcas = perfil.get("marcas") or {}
    if not marcas.get("ativo"):
        return {**cfg, "marcas_corte": False, "marcas_pdf_path": None}
    from services import papelaria_imposicao_marcas_service as marcas_svc
    from services import papelaria_jdf_service as jdf_svc

    jobs = _jobs()
    prefix = jobs.get_os_folder_basename(ano, nro)
    if marcas.get("carimbar_op"):
        src = perfil_svc.marcas_pdf(perfil) or ""
        if not src:
            raise ValueError("Perfil com carimbo de OP sem PDF de marcas.")
        out = os.path.normpath(os.path.join(sefoc_dir, f"{prefix}-Marcas-OP.pdf"))
        ready = jdf_svc.prepare_marcas_pdf_with_ops(
            source_pdf_path=src,
            output_pdf_path=out,
            nros=nros,
        )
        return {**cfg, "marcas_corte": True, "marcas_pdf_path": ready}
    if marcas.get("arquivo"):
        dest = marcas_svc.copiar_para_pasta(
            marcas["arquivo"], sefoc_dir, f"{prefix}-Marcas.pdf"
        )
        return {**cfg, "marcas_corte": True, "marcas_pdf_path": dest}
    return cfg


# ---------------------------------------------------------------------------
# Criação do job
# ---------------------------------------------------------------------------


def create_imposicao_job_v2(
    *,
    ano: int,
    nro: int,
    solicitado_por: str,
    modelo: dict[str, Any],
    produto: str,
    variante: str,
    registro: dict[str, Any],
    juntada_os: Optional[list[dict[str, Any]]] = None,
    slot_os: Optional[list[dict[str, Any]]] = None,
) -> dict[str, Any]:
    """Gera a imposição ou enfileira a preparação da arte pré-impressa."""
    from database import db
    from services import papelaria_produto_imposicao_service as produto_svc

    jobs = _jobs()
    perfil = perfil_svc.normalize_perfil(registro["perfil"])
    validacao = perfil_svc.validar_perfil(perfil)
    if not validacao["completo"]:
        msgs = "; ".join(e["mensagem"] for e in validacao["erros"][:3])
        raise ValueError(f"Perfil de imposição {variante} com erros: {msgs}")
    perfil = validacao["perfil"] or perfil

    slot_map_validado: Optional[dict[str, Any]] = None
    if slot_os:
        keys = {(int(ano), int(nro))}
        for item in slot_os:
            keys.add((int(item.get("ano")), int(item.get("nro"))))
        tiragens_map: dict[tuple[int, int], int] = {}
        for ka, kn in keys:
            jobs._validate_os_exists(ka, kn)
            tiragens_map[(ka, kn)] = jobs._load_os_tiragem(ka, kn)
        slot_map_validado = perfil_svc.validar_slot_os(
            perfil,
            ancora_ano=ano,
            ancora_nro=nro,
            slot_os=slot_os,
            tiragens_por_os=tiragens_map,
        )
        lote_unique = slot_map_validado["lote"]
        membros = [x for x in lote_unique if (x["ano"], x["nro"]) != (int(ano), int(nro))]
        if membros and not perfil["juntada"]["ativo"]:
            raise ValueError("A juntada não está ativa no perfil de imposição deste produto.")
    else:
        membros = []
        seen: set[tuple[int, int]] = {(int(ano), int(nro))}
        for item in juntada_os or []:
            key = (int(item.get("ano")), int(item.get("nro")))
            if key in seen:
                continue
            seen.add(key)
            jobs._validate_os_exists(key[0], key[1])
            membros.append({"ano": key[0], "nro": key[1]})
        if membros and not perfil["juntada"]["ativo"]:
            raise ValueError("A juntada não está ativa no perfil de imposição deste produto.")

    v2_meta = {
        "produto": produto,
        "variante": variante,
        "perfil": perfil,
        "perfil_id": registro.get("id"),
        "aprovado_em": registro.get("aprovado_em"),
    }
    destino = perfil["saida"]["destino_pdf"]
    relevo_seco = jobs._modelo_usa_relevo_seco(modelo)
    interna = (
        variante == "digital" and destino == "digital" and produto_svc.usa_imposicao_interna(produto)
    )
    sefoc_dir = jobs.resolve_os_papelaria_dir(ano, nro, create=False)
    ordem = jobs.next_queue_position()

    if perfil_svc.pipeline_para(perfil) == "worker":
        if slot_map_validado:
            lote = list(slot_map_validado["lote"])
            tiragens = list(slot_map_validado["tiragens"])
            slots_info = slot_map_validado["slots_info"]
        else:
            lote = [{"ano": int(ano), "nro": int(nro)}, *membros]
            tiragens = [jobs._load_os_tiragem(int(x["ano"]), int(x["nro"])) for x in lote]
            slots_info = perfil_svc.alocar_slots(perfil, tiragens)
        lote_slots = perfil_svc.slots_para_lote(perfil, slots_info["total_slots"])
        config_base = perfil_svc.compilar_config_jdf(perfil, slots_frente=lote_slots)

        membros_meta = []
        for m in membros:
            try:
                label = jobs.get_os_folder_basename(m["ano"], m["nro"])
            except Exception:
                label = f"{int(m['nro']):05d}"
            membros_meta.append(
                {
                    "ano": m["ano"],
                    "nro": m["nro"],
                    "label": label,
                    "tiragem": jobs._load_os_tiragem(m["ano"], m["nro"]),
                }
            )
        lote_payload = []
        for idx, item in enumerate(lote):
            ia, ir = int(item["ano"]), int(item["nro"])
            sefoc_m = jobs.resolve_os_papelaria_dir(ia, ir, create=True)
            pre_name = jobs.build_pre_impresso_pdf_name(ia, ir)
            lote_payload.append(
                {
                    "ano": ia,
                    "nro": ir,
                    "tiragem": tiragens[idx],
                    "slots": int(slots_info["slots"][idx]),
                    "pre_pdf_name": pre_name,
                    "pre_pdf_path": os.path.normpath(os.path.join(sefoc_m, pre_name)),
                    "label": jobs.get_os_folder_basename(ia, ir),
                }
            )
        # Arte do .cdr (worker) ou do PDF base (prova sem Corel / sem .cdr).
        from services import papelaria_imposicao_arte_pdf as arte_pdf_svc

        imposicao_no_servidor = arte_pdf_svc.aplicar_arte_no_lote(lote_payload)
        from services.papelaria_imposicao_juntada_service import format_juntada_descricao

        ancora_label = jobs.get_os_folder_basename(ano, nro)
        gang_name = jobs.build_imposicao_gang_pdf_name(ano, nro)
        dados_clean = {
            "imposicao_v2": v2_meta,
            "imposicao_config": config_base,
            "imposicao_config_base": config_base,
            "imposicao_variante": variante,
            "relevo_seco": relevo_seco,
            "usar_pre_impresso": True,
            "imposicao_destino": destino,
            "aguardando_apogee": False,
            "pre_impresso_pipeline": True,
            "ancora": {"ano": ano, "nro": nro, "label": ancora_label},
            "juntada_membros": membros_meta,
            "juntada_lote": lote_payload,
            "juntada_slots": slots_info,
            "juntada_slot_map": (slot_map_validado or {}).get("slot_map") or [],
            "gang_pdf_name": gang_name,
            "gang_pdf_path": os.path.normpath(os.path.join(sefoc_dir, gang_name)),
            "jdf_comment": format_juntada_descricao(
                {"ano": ano, "nro": nro, "label": ancora_label}, membros_meta
            ),
            "jdf_import_root": perfil["saida"]["jdf_hotfolder"],
            "imposicao_pasta_saida": perfil["saida"].get("pasta_pdf"),
            "compose_com_template": False,
            "jdf_sem_imposicao": False,
            "pasta_art_blank_pages": False,
        }
        if interna:
            dados_clean["imposicao_interna"] = True
        insert_params = {
            "nro": nro,
            "ano": ano,
            "tipo": jobs.TIPO_JOB_IMPOSICAO,
            "produto": produto,
            "modelo_id": int(modelo["id"]),
            "arquivo": (modelo.get("arquivo_modelo") or "").strip(),
            "dados": json.dumps(dados_clean, ensure_ascii=False),
            "status": jobs.STATUS_PROCESSING if imposicao_no_servidor else jobs.STATUS_PENDING,
            "ordem": ordem,
            "ponto": solicitado_por,
            "prova_revisao": jobs.PROVA_REVISAO_NA,
        }

        def _insert_pending(cursor) -> int:
            cursor.execute(
                """
                INSERT INTO tabPapelariaJobs (
                    NroProtocolo, AnoProtocolo, TipoJob, Produto, ModeloID, ArquivoModelo,
                    DadosJson, Status, Prioridade, OrdemFila, SolicitadoPor, Versao, JobPaiID,
                    ArquivoPdfGerado, ProvaRevisao, ConcluidoEm
                ) VALUES (
                    %(nro)s, %(ano)s, %(tipo)s, %(produto)s, %(modelo_id)s, %(arquivo)s,
                    %(dados)s, %(status)s, 0, %(ordem)s, %(ponto)s, 1, NULL,
                    NULL, %(prova_revisao)s, NULL
                )
                """,
                insert_params,
            )
            novo_id = int(cursor.lastrowid)
            if imposicao_no_servidor:
                arte_pdf_svc.reservar_para_servidor(cursor, novo_id)
            return novo_id

        job_id = int(db.execute_transaction([_insert_pending])[0])
        job = jobs.get_job(job_id)
        if not job:
            raise RuntimeError("Falha ao recuperar job criado.")
        if imposicao_no_servidor:
            return arte_pdf_svc.processar_no_servidor(job_id)
        jobs.append_job_log(
            job_id,
            (
                f"Imposição {variante} (perfil) enfileirada — âncora {int(nro):05d}"
                + (f" + {len(membros_meta)} OS juntada(s)" if membros_meta else "")
                + f"; slots={slots_info['slots']}."
            ),
            "info",
        )
        jobs.broadcast_job_update(job)
        return job

    # --- Síncrono: BaseSefoc.pdf da OS ---
    base_pdf_path = jobs._arte_imposicao_sem_guias(
        jobs.resolve_base_sefoc_pdf_path(ano, nro), relevo_seco
    )
    config_base = perfil_svc.compilar_config_jdf(perfil)
    if not interna:
        config_base = _aplicar_marcas_op(
            config_base, perfil=perfil, nros=[int(nro)], sefoc_dir=sefoc_dir, ano=ano, nro=nro
        )
    config, paginas_info = adaptar_ao_pdf(
        config_base, perfil=perfil, base_pdf_path=base_pdf_path
    )
    dados_clean = {
        "imposicao_v2": v2_meta,
        "base_pdf": os.path.basename(base_pdf_path),
        "imposicao_config": config,
        "imposicao_config_base": config_base,
        "imposicao_variante": variante,
        "relevo_seco": relevo_seco,
        "usar_pre_impresso": False,
        "imposicao_destino": destino,
        "imposicao_pasta_saida": perfil["saida"].get("pasta_pdf"),
    }
    if paginas_info is not None:
        dados_clean["imposicao_paginas"] = paginas_info
    if interna:
        return jobs.create_internal_imposicao_job(
            ano=ano, nro=nro, produto=produto, modelo=modelo, solicitado_por=solicitado_por,
            ordem=ordem, sefoc_dir=sefoc_dir, base_pdf_path=base_pdf_path, dados=dados_clean,
        )
    removed_digital: list[str] = []

    def clear_before_publish() -> None:
        if destino == "digital":
            removed_digital.extend(jobs.clear_digital_imposicao_pdfs(sefoc_dir))

    guarded = jobs.proof_integrity.enforcing_pipeline("direta")
    if not guarded:
        clear_before_publish()
    artifacts = jobs._build_imposicao_jdf_artifacts(
        ano=ano, nro=nro, produto=produto, config=config, base_pdf_path=base_pdf_path,
        relevo_seco=relevo_seco, before_publish=clear_before_publish if guarded else None,
    )
    jobs.registrar_pdf_digital_anterior(ano, nro, dados_clean)
    dados_clean.update(artifacts, aguardando_apogee=True)
    if removed_digital:
        dados_clean["imposicao_pdfs_removidos"] = removed_digital
    job_id = jobs._insert_imposicao_concluida(
        ano=ano, nro=nro, produto=produto, modelo=modelo, solicitado_por=solicitado_por,
        ordem=ordem, dados=dados_clean,
    )
    job = jobs.get_job(job_id)
    if not job:
        raise RuntimeError("Falha ao recuperar job criado.")
    extra = (
        f" PDF(s) Digital anterior(es) removido(s): {', '.join(removed_digital)}."
        if removed_digital
        else ""
    )
    adaptacao = perfil_svc.descrever_adaptacao(paginas_info or {})
    jobs.append_job_log(
        job_id,
        (
            f"JDF {variante} (perfil) enviado ao Apogee: {artifacts['jdf_name']} "
            f"({artifacts['jdf_dir']}) a partir de {os.path.basename(base_pdf_path)}.{extra}"
            + (f" {adaptacao}" if adaptacao else "")
        ),
        "info",
    )
    jobs.broadcast_job_update(job)
    return job


# ---------------------------------------------------------------------------
# Páginas do PDF × páginas do perfil
# ---------------------------------------------------------------------------


def _contar_paginas(pdf_path: str) -> Optional[int]:
    from services import papelaria_jdf_service as jdf_svc

    try:
        return int(jdf_svc.read_pdf_page_count(pdf_path))
    except Exception as exc:
        logger.warning("Não foi possível contar as páginas de %s: %s", pdf_path, exc)
        return None


def adaptar_ao_pdf(
    config: dict[str, Any],
    *,
    perfil: dict[str, Any],
    base_pdf_path: str,
) -> tuple[dict[str, Any], Optional[dict[str, Any]]]:
    """
    Ajusta a configuração ao número de páginas do PDF da OS, conforme
    ``perfil.paginas_faltantes``. Sem conseguir ler o PDF, segue como antes.
    """
    n = _contar_paginas(base_pdf_path)
    if n is None:
        return config, None
    modo = str(perfil.get("paginas_faltantes") or "adaptar")
    return perfil_svc.adaptar_config_a_paginas(config, n, modo=modo)


def config_para_reenvio(
    dados: dict[str, Any],
    *,
    base_pdf_path: str,
) -> Optional[dict[str, Any]]:
    """
    Reenvio de JDF de job do perfil: refaz o ajuste às páginas com o PDF
    atual (o BaseSefoc pode ter sido refeito com mais ou menos páginas).
    ``None`` = usar a configuração gravada no job.
    """
    meta = dados.get("imposicao_v2")
    base = dados.get("imposicao_config_base")
    if not isinstance(meta, dict) or not isinstance(base, dict):
        return None
    if dados.get("usar_pre_impresso") or dados.get("pre_impresso_pipeline"):
        return None
    if "imposicao_paginas" not in dados:
        return None
    from services import papelaria_imposicao_config_service as cfg_svc

    perfil = meta.get("perfil") if isinstance(meta.get("perfil"), dict) else {}
    config = cfg_svc.validate_imposicao_config_payload(base, require_marcas_pdf=True)
    novo, info = adaptar_ao_pdf(config, perfil=perfil, base_pdf_path=base_pdf_path)
    if info is not None:
        dados["imposicao_paginas"] = info
    return novo


def aviso_paginas_os(
    *, ano: int, nro: int, perfil: dict[str, Any]
) -> Optional[str]:
    """
    Aviso para o diálogo quando o BaseSefoc da OS tem menos páginas do que
    o perfil usa (ex.: só frente). ``None`` quando está tudo certo ou não
    dá para ler o PDF.
    """
    if perfil_svc.pipeline_para(perfil) != "sincrono":
        return None
    if perfil_svc.max_pagina_perfil(perfil) <= 1:
        return None
    from services import papelaria_jobs_service as jobs

    try:
        pdf = jobs.resolve_base_sefoc_pdf_path(ano, nro)
    except Exception:
        return None
    n = _contar_paginas(pdf)
    if n is None:
        return None
    try:
        cfg = perfil_svc.compilar_config_jdf(perfil)
        _cfg, info = perfil_svc.adaptar_config_a_paginas(
            cfg, n, modo=str(perfil.get("paginas_faltantes") or "adaptar")
        )
    except ValueError as exc:
        return str(exc)
    except Exception:
        return None
    if not info.get("ajustado"):
        return None
    plural = "s" if n != 1 else ""
    if info.get("so_frente"):
        return f"O PDF da OS tem {n} página{plural}: será gerado só frente."
    return f"O PDF da OS tem {n} página{plural}: slots sem página ficarão vazios."


# ---------------------------------------------------------------------------
# Opções para o diálogo Offset/Digital
# ---------------------------------------------------------------------------


def _resumo_config_antiga(cfg: Optional[dict[str, Any]]) -> Optional[str]:
    if not isinstance(cfg, dict):
        return None
    try:
        from services import papelaria_imposicao_config_service as cfg_svc

        folha = cfg.get("folha_mm") or {}
        n = len(cfg_svc.resolve_grid_ocupadas(cfg.get("grid") or {}))
        parts = [f"{float(folha.get('largura')):g}×{float(folha.get('altura')):g} mm", f"{n} slot" + ("" if n == 1 else "s")]
        if cfg.get("marcas_corte"):
            parts.append("marcas ✓")
        if cfg.get("usar_pre_impresso"):
            parts.append("pré-impresso")
        return " · ".join(parts)
    except Exception:
        return None


MAQUINAS_OFFSET = ("komori", "sm74", "pm52")


def variante_por_maquina(maquina: Optional[str]) -> Optional[str]:
    """
    Máquina com "Digital" no nome → digital; Komori/SM74/PM52 (inclusive
    combinações como "Komori/SM74") → offset. Outras (Plotter, Acabamento,
    Ignorada…) não indicam tipo de imposição → None.
    """
    nome = str(maquina or "").strip().casefold()
    if not nome:
        return None
    if "digital" in nome:
        return "digital"
    if any(m in nome for m in MAQUINAS_OFFSET):
        return "offset"
    return None


def _maquina_os(ano: int, nro: int) -> Optional[str]:
    """MaquinaLink da OS (tabDetalhesServico); None se vazia ou indisponível."""
    from database import db

    try:
        rows = db.execute_query(
            "SELECT MaquinaLink FROM tabDetalhesServico "
            "WHERE NroProtocoloLinkDet = %s AND AnoProtocoloLinkDet = %s",
            (nro, ano),
        )
    except Exception as exc:
        logger.warning("Máquina da OS %s/%s indisponível: %s", nro, ano, exc)
        return None
    nome = str((rows[0] if rows else {}).get("MaquinaLink") or "").strip()
    return nome or None


def opcoes_os(*, ano: int, nro: int, modelo: dict[str, Any]) -> dict[str, Any]:
    """
    Estado de cada variante para o diálogo da página Papelaria.

    ``fonte`` = "perfil" (v2 aprovado) | "configuracao_antiga" | None.
    ``maquina`` / ``variante_maquina``: máquina definida na OS e o tipo de
    imposição que ela pede (pré-seleção e aviso ao trocar).
    """
    from services import papelaria_imposicao_juntada_service as juntada_svc
    from services import papelaria_produto_imposicao_service as prod_imp_svc

    produto = (modelo.get("produto") or "").strip()
    legado = prod_imp_svc.resolve_imposicao_opcoes(
        produto=produto,
        modelo_imposicao_config_json=modelo.get("imposicao_config_json"),
    )
    variantes: dict[str, Any] = {}
    juntada: dict[str, Any] = {}
    for var in perfil_svc.VARIANTES:
        reg = store.get_perfil_ativo(produto, var) if produto else None
        if reg:
            val = perfil_svc.validar_perfil(reg["perfil"], verificar_arquivos=False)
            perfil = val["perfil"] or reg["perfil"]
            layout = perfil_svc.layout_grade_juntada(perfil)
            variantes[var] = {
                "disponivel": bool(val["completo"]),
                "fonte": "perfil",
                "resumo": perfil_svc.resumo_perfil(perfil),
                "destino_pdf": perfil["saida"]["destino_pdf"],
                "pasta_pdf": perfil["saida"].get("pasta_pdf"),
                "erros": [e["mensagem"] for e in val["erros"]],
                "aviso": aviso_paginas_os(ano=ano, nro=nro, perfil=perfil) if val["completo"] else None,
                "layout": layout,
            }
            if perfil["juntada"]["ativo"]:
                try:
                    juntada[var] = listar_candidatas(ano=ano, nro=nro, produto=produto, perfil=perfil)
                except Exception as exc:
                    logger.warning("Candidatas juntada v2 %s/%s: %s", nro, ano, exc)
                    juntada[var] = {
                        "candidatas": [],
                        "max_os": perfil_svc.capacidade_juntada(perfil),
                        "layout": layout,
                    }
            else:
                # Grade de 1+ slots só com a âncora (sem companheiras).
                juntada[var] = {
                    "ancora": {"ano": ano, "nro": nro, "produto": produto},
                    "candidatas": [],
                    "sugestao": [],
                    "slots_sugeridos": [layout["capacidade"]],
                    "max_os": 1,
                    "max_slots": layout["capacidade"],
                    "layout": layout,
                }
            continue
        cfg = legado.get(var)
        if isinstance(cfg, dict):
            variantes[var] = {
                "disponivel": True,
                "fonte": "configuracao_antiga",
                "resumo": _resumo_config_antiga(cfg),
                "destino_pdf": "offset" if cfg.get("usar_pre_impresso") else "digital",
                "pasta_pdf": None,
                "erros": [],
            }
            # Fluxo antigo: juntada só com pré-impresso nos produtos que ele conhece.
            if cfg.get("usar_pre_impresso") and juntada_svc.is_pre_impresso_produto(produto):
                try:
                    juntada[var] = juntada_svc.list_imposicao_candidatas(ano=ano, nro=nro, produto=produto)
                except Exception as exc:
                    logger.warning("Candidatas juntada legado %s/%s: %s", nro, ano, exc)
        else:
            variantes[var] = {
                "disponivel": False,
                "fonte": None,
                "resumo": None,
                "destino_pdf": None,
                "pasta_pdf": None,
                "erros": ["Variante não configurada para este produto."],
            }
    maquina = _maquina_os(ano, nro)
    return {
        "produto": produto,
        "variantes": variantes,
        "juntada": juntada,
        "variantes_disponiveis": [v for v in perfil_svc.VARIANTES if variantes[v]["disponivel"]],
        "maquina": maquina,
        "variante_maquina": variante_por_maquina(maquina),
    }


def previa_juntada(
    *,
    produto: str,
    variante: str,
    tiragens: list[int],
    modelo: dict[str, Any],
    slot_os: Optional[list[dict[str, Any]]] = None,
    ancora_ano: Optional[int] = None,
    ancora_nro: Optional[int] = None,
    tiragens_por_os: Optional[dict[tuple[int, int], int]] = None,
) -> dict[str, Any]:
    """Distribuição de slots para a seleção atual do diálogo."""
    reg = store.get_perfil_ativo(produto, variante)
    if reg and slot_os is not None:
        if ancora_ano is None or ancora_nro is None or tiragens_por_os is None:
            raise ValueError("Prévia com slot_os exige âncora e tiragens.")
        out = perfil_svc.validar_slot_os(
            reg["perfil"],
            ancora_ano=ancora_ano,
            ancora_nro=ancora_nro,
            slot_os=slot_os,
            tiragens_por_os=tiragens_por_os,
        )
        return {**out["slots_info"], "slot_map": out["slot_map"]}
    if reg:
        return perfil_svc.alocar_slots(reg["perfil"], tiragens)
    from services import papelaria_imposicao_juntada_service as juntada_svc

    _ = modelo
    return juntada_svc.alocar_slots(tiragens, produto=produto)


def refazer_imposicao(
    *,
    ano: int,
    nro: int,
    solicitado_por: str,
) -> dict[str, Any]:
    """
    Desfaz a imposição pronta: OSs do lote voltam a Aguard. Juntada e o PDF
    deixa de contar como ready.
    """
    import shutil
    import time

    from database import db
    from services.andamento_operacional import insert_andamento_as_ultimo, next_cod_status_for_os
    from services.papelaria_imposicao_juntada_service import SITUACAO_AGUARD_JUNTADA

    jobs = _jobs()
    job = _localizar_job_imposicao_pronta(ano, nro)
    if not job:
        raise LookupError("Nenhuma imposição pronta encontrada para esta OS.")
    job_id = int(job["id"])
    dados = dict(job.get("dados") or {})
    lote_raw = list(dados.get("juntada_lote") or [])
    if not lote_raw:
        lote_raw = [{"ano": int(job["ano_protocolo"]), "nro": int(job["nro_protocolo"])}]
    afetadas: list[dict[str, Any]] = []
    seen: set[tuple[int, int]] = set()
    for item in lote_raw:
        try:
            oa, on = int(item["ano"]), int(item["nro"])
        except (TypeError, ValueError, KeyError):
            continue
        if (oa, on) in seen:
            continue
        seen.add((oa, on))
        afetadas.append({"ano": oa, "nro": on})

    obs = "Imposição refeita — lote desfeito; OS voltou a Aguard. Juntada."
    ponto = (solicitado_por or "").strip() or "SISTEMA"
    codigos: list[dict[str, Any]] = []

    def _tx(cursor):
        out = []
        for item in afetadas:
            cod = next_cod_status_for_os(cursor, item["nro"], item["ano"])
            insert_andamento_as_ultimo(
                cursor,
                cod_status=cod,
                nro=item["nro"],
                ano=item["ano"],
                situacao=SITUACAO_AGUARD_JUNTADA,
                setor="SEFOC",
                obs=obs,
                ponto=ponto,
            )
            out.append({**item, "cod_status": cod})
        return out

    codigos = db.execute_transaction([_tx])[0]

    from routers.mdb_writer import push_andamento_to_mdb_after_mysql

    for item in codigos:
        try:
            push_andamento_to_mdb_after_mysql(
                item["cod_status"],
                item["nro"],
                item["ano"],
                operation="insert",
                task_name="papelaria_refazer_imposicao",
            )
        except Exception as exc:
            logger.warning(
                "MDB andamento refazer imposicao %s/%s: %s",
                item["nro"],
                item["ano"],
                exc,
            )

    # Invalidar PDF do job e cópias Offset do lote.
    stamp = time.strftime("%Y%m%d-%H%M%S")
    pdf_rel = str(job.get("arquivo_pdf") or "").strip()
    for item in afetadas:
        try:
            sefoc = jobs.resolve_os_papelaria_dir(item["ano"], item["nro"], create=False)
        except Exception:
            continue
        offset_dir = os.path.join(sefoc, "Offset")
        if os.path.isdir(offset_dir):
            for name in os.listdir(offset_dir):
                low = name.lower()
                if not low.endswith(".pdf"):
                    continue
                # Só arquivos de imposição (nome gerado {OS}_Offset_{N}Up_…, Imposicao ou
                # gang). Espelho de chapa e demais PDFs da pasta Offset ficam intactos.
                if not (
                    "imposicao" in low
                    or "imposição" in low
                    or "gang" in low
                    or re.search(r"_offset_\d+up_", low)
                ):
                    continue
                src = os.path.join(offset_dir, name)
                if not os.path.isfile(src):
                    continue
                dest = os.path.join(offset_dir, f"_refazer_{stamp}_{name}")
                try:
                    if os.path.isfile(dest):
                        os.remove(dest)
                    shutil.move(src, dest)
                except OSError as exc:
                    logger.warning("Falha ao arquivar PDF Offset %s: %s", src, exc)
        if pdf_rel and (item["ano"], item["nro"]) == (
            int(job["ano_protocolo"]),
            int(job["nro_protocolo"]),
        ):
            try:
                if dados.get("imposicao_interna"):
                    abs_pdf, _ = jobs.resolve_job_file_path(job_id, "pdf")
                else:
                    abs_pdf = os.path.normpath(os.path.join(sefoc, pdf_rel.replace("/", os.sep)))
                if os.path.isfile(abs_pdf):
                    shutil.move(abs_pdf, abs_pdf + f".refazer-{stamp}")
            except OSError:
                pass

    dados["aguardando_apogee"] = False
    dados["refazer_em"] = stamp
    dados["refazer_por"] = ponto
    dados["refazer_lote"] = afetadas
    db.execute_query(
        """
        UPDATE tabPapelariaJobs
        SET ArquivoPdfGerado = NULL,
            DadosJson = %(dados)s
        WHERE ID = %(id)s
        """,
        {"dados": json.dumps(dados, ensure_ascii=False), "id": job_id},
    )
    jobs.append_job_log(
        job_id,
        f"Imposição refeita por {ponto}: {len(afetadas)} OS(s) → Aguard. Juntada.",
        "info",
    )
    updated = jobs.get_job(job_id)
    if updated:
        jobs.broadcast_job_update(updated)
    return {"job": updated, "afetadas": afetadas, "situacao": SITUACAO_AGUARD_JUNTADA}


def listar_os_juntadas_imposicao_pronta(ano: int, nro: int) -> list[tuple[int, int]]:
    """(ano, nro) de todas as OSs da juntada pronta que inclui a OS; a própria OS vem primeiro."""
    out: list[tuple[int, int]] = [(int(ano), int(nro))]
    job = _localizar_job_imposicao_pronta(ano, nro)
    dados = (job or {}).get("dados") or {}
    itens = list(dados.get("juntada_lote") or []) + list(dados.get("juntada_membros") or [])
    itens.append(dados.get("ancora") or {})
    for item in itens:
        try:
            par = (int(item["ano"]), int(item["nro"]))
        except (TypeError, ValueError, KeyError):
            continue
        if par not in out:
            out.append(par)
    return out


def _localizar_job_imposicao_pronta(ano: int, nro: int) -> Optional[dict[str, Any]]:
    jobs = _jobs()
    for job in jobs.list_jobs_for_os(ano, nro, limit=40):
        if job.get("tipo_job") != jobs.TIPO_JOB_IMPOSICAO:
            continue
        if job.get("status") != jobs.STATUS_COMPLETED:
            continue
        pdf = str(job.get("arquivo_pdf") or "").strip()
        if pdf and not pdf.lower().endswith(".jdf"):
            return job
        dados = job.get("dados") or {}
        if dados.get("refazer_em") and not pdf:
            continue
    # OS pode ser membro: busca jobs recentes de imposição cujo lote a inclui.
    from database import db

    rows = db.execute_query(
        """
        SELECT ID FROM tabPapelariaJobs
        WHERE TipoJob = 'imposicao'
          AND Status = 'completed'
          AND ArquivoPdfGerado IS NOT NULL
          AND ArquivoPdfGerado != ''
          AND ArquivoPdfGerado NOT LIKE '%%.jdf'
        ORDER BY ID DESC
        LIMIT 80
        """
    )
    for row in rows or []:
        job = jobs.get_job(int(row["ID"]))
        if not job:
            continue
        dados = job.get("dados") or {}
        lote = list(dados.get("juntada_lote") or []) + list(dados.get("juntada_membros") or [])
        ancora = dados.get("ancora") or {}
        lote.append({"ano": ancora.get("ano"), "nro": ancora.get("nro")})
        for item in lote:
            try:
                if int(item.get("ano")) == int(ano) and int(item.get("nro")) == int(nro):
                    return job
            except (TypeError, ValueError):
                continue
    return None


# ---------------------------------------------------------------------------
# Fluxo antigo: configuração efetiva (para comparar e importar)
# ---------------------------------------------------------------------------


def config_efetiva_antiga(
    *,
    produto: str,
    variante: str,
    modelo_imposicao_config_json: Any = None,
) -> Optional[dict[str, Any]]:
    """
    Configuração que o fluxo antigo realmente usa ao gerar (antes do bake),
    com a folha cheia de slots. None se a variante não existe no fluxo antigo.
    """
    from services import papelaria_imposicao_config_service as cfg_svc
    from services import papelaria_imposicao_juntada_service as juntada_svc
    from services import papelaria_produto_imposicao_service as prod_imp_svc

    opcoes = prod_imp_svc.resolve_imposicao_opcoes(
        produto=produto, modelo_imposicao_config_json=modelo_imposicao_config_json
    )
    cfg = opcoes.get(variante)
    if not isinstance(cfg, dict):
        return None
    cfg = cfg_svc.validate_imposicao_config_payload(cfg, require_marcas_pdf=False)
    if not (cfg.get("usar_pre_impresso") and juntada_svc.is_pre_impresso_produto(produto)):
        return cfg
    # Mesma sobrescrita que create_imposicao_job/_prepare fazem no fluxo antigo.
    padrao = juntada_svc.grid_padrao_pre_impresso(produto)
    n_slots = juntada_svc.max_slots(produto)
    ocupadas = juntada_svc.placements_pre_impresso(produto, n_slots=n_slots)
    if juntada_svc.is_pasta_avulso_familia(produto):
        pagina = {"origem": "fixixa", **juntada_svc.PAGINA_PASTA_MM}
    else:
        pagina = {"origem": "fixixa", **juntada_svc.PAGINA_TIMBRADO_MM}
    return {
        **cfg,
        "folha_mm": dict(juntada_svc.FOLHA_PRE_IMPRESSO_MM),
        "pagina": pagina,
        "grid": {
            "colunas": int(padrao["colunas"]),
            "linhas": int(padrao["linhas"]),
            "ocupadas": [
                {k: o[k] for k in ("col", "row", "pagina", "rotacao", "x_mm", "y_mm") if k in o}
                for o in ocupadas
            ],
        },
        "marcas_corte": True,
        "marcas_pdf_path": cfg.get("marcas_pdf_path"),
    }


def comparar_com_fluxo_antigo(
    *,
    produto: str,
    variante: str,
    perfil: Any,
    pagina_mm: Optional[tuple[float, float]] = None,
) -> dict[str, Any]:
    val = perfil_svc.validar_perfil(perfil, verificar_arquivos=False)
    if val["perfil"] is None:
        raise ValueError(val["erros"][0]["mensagem"])
    if val["erros"]:
        return {
            "disponivel": False,
            "motivo": "Corrija os erros do perfil antes de comparar.",
            "erros": val["erros"],
        }
    antigo = config_efetiva_antiga(produto=produto, variante=variante)
    if antigo is None:
        return {
            "disponivel": False,
            "motivo": f"Não há configuração {variante} no fluxo antigo para comparar.",
        }
    novo = perfil_svc.compilar_config_jdf(val["perfil"])
    try:
        resultado = perfil_svc.comparar_configs(antigo, novo, page_size=pagina_mm)
    except ValueError as exc:
        return {"disponivel": False, "motivo": str(exc)}
    return {"disponivel": True, **resultado, "referencia": perfil_from_antigo(antigo)}


def perfil_from_antigo(cfg: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Valores efetivos do fluxo antigo expressos como perfil v2 (referência)."""
    if not isinstance(cfg, dict):
        return None
    try:
        return perfil_svc.perfil_from_v1(cfg)
    except Exception as exc:
        logger.warning("Conversão da configuração antiga para referência falhou: %s", exc)
        return None


def rascunho_da_configuracao_salva(*, produto: str, variante: str) -> dict[str, Any]:
    """
    Converte só o que está SALVO na configuração antiga do produto em rascunho.
    ``completo_no_banco`` = False quando o fluxo antigo sobrescrevia valores na
    geração (pré-impresso), indicando que o usuário precisa completar.
    """
    from services import papelaria_produto_imposicao_service as prod_imp_svc

    mapa = prod_imp_svc.get_produto_imposicao_map(produto)
    cfg = mapa.get(variante)
    if not isinstance(cfg, dict):
        return {"existe": False, "perfil": None, "completo_no_banco": False}
    perfil = perfil_svc.perfil_from_v1(cfg)
    return {
        "existe": True,
        "perfil": perfil,
        "completo_no_banco": not bool(cfg.get("usar_pre_impresso")),
    }
