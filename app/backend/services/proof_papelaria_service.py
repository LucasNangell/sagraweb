"""Contexto Papelaria para provas do portal do cliente (token)."""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from database import db
from services.papelaria_jobs_service import STATUS_COMPLETED, list_jobs_for_os
from services.proof_files_service import resolve_proof_pdf_for_token_row


def _os_produto_e_cores(ano: int, os_id: int) -> tuple[str, str]:
    rows = db.execute_query(
        """
        SELECT d.TipoPublicacaoLink AS produto,
               d.Cores AS cores,
               d.CoresDescricao AS cores_descricao
        FROM tabProtocolos p
        LEFT JOIN tabDetalhesServico d
          ON p.NroProtocolo = d.NroProtocoloLinkDet
         AND p.AnoProtocolo = d.AnoProtocoloLinkDet
        WHERE p.NroProtocolo = %(nro)s AND p.AnoProtocolo = %(ano)s
        LIMIT 1
        """,
        {"nro": os_id, "ano": ano},
    )
    if not rows:
        return "", ""
    row = rows[0]
    produto = (row.get("produto") or "").strip()
    cores = (row.get("cores_descricao") or row.get("cores") or "").strip()
    return produto, cores


def _latest_completed_job(ano: int, os_id: int) -> Optional[dict[str, Any]]:
    jobs = list_jobs_for_os(ano, os_id, limit=20)
    for job in jobs:
        if job.get("status") == STATUS_COMPLETED and job.get("tem_arquivo_pdf"):
            return job
    return None


def resolve_papelaria_proof_context(
    proof_row: dict[str, Any],
    ano: int,
    os_id: int,
) -> Optional[dict[str, Any]]:
    """
    Identifica prova de Papelaria para mockup 3D no portal.

    Regra: OS >= 5000 (faixa Papelaria) e PDF de prova disponível.
    Metadados do mockup vêm do job concluído mais recente, quando existir.
    """
    if os_id < 5000:
        return None

    pdf_path, _display = resolve_proof_pdf_for_token_row(proof_row, ano, os_id)
    if not pdf_path:
        return None

    proof_id = int(proof_row["ID"])
    job = _latest_completed_job(ano, os_id)

    produto = ""
    arquivo_modelo = ""
    frente_verso = ""
    cores = ""
    mockup_config_json: Optional[str] = None
    job_id: Optional[int] = None

    mockup_produto: Optional[dict[str, Any]] = None
    mockup_config_json_modelo: Optional[str] = None

    if job:
        job_id = int(job["id"])
        produto = (job.get("produto") or "").strip()
        arquivo_modelo = (job.get("arquivo_modelo") or "").strip()
        dados = job.get("dados") or {}
        if isinstance(dados, dict):
            frente_verso = (
                str(dados.get("frente_verso") or dados.get("fv") or "")
            ).strip()
        modelo_id = job.get("modelo_id")
        if modelo_id:
            from services.papelaria_models_service import get_modelo_by_id

            modelo = get_modelo_by_id(int(modelo_id))
            if modelo:
                # Variações do produto (frente / frente_verso) — a página do
                # preview escolhe pela quantidade de páginas do PDF.
                mockup_produto = modelo.get("mockup_produto")
                mockup_config_json_modelo = modelo.get("mockup_config_json_modelo")
                mockup_config_json = modelo.get("mockup_config_json")
                if not frente_verso:
                    frente_verso = (modelo.get("frente_verso") or "").strip()
                if not produto:
                    produto = (modelo.get("produto") or "").strip()
                if not arquivo_modelo:
                    arquivo_modelo = (modelo.get("arquivo_modelo") or "").strip()
                cores = (modelo.get("cores") or "").strip()
        if not cores:
            cores = (job.get("cores") or "").strip()
    else:
        produto, cores = _os_produto_e_cores(ano, os_id)

    if not cores:
        _, cores_os = _os_produto_e_cores(ano, os_id)
        cores = cores_os

    return {
        "proof_id": proof_id,
        "job_id": job_id,
        "pdf_path": pdf_path,
        "produto": produto,
        "arquivo_modelo": arquivo_modelo,
        "frente_verso": frente_verso,
        "cores": cores,
        "mockup_config_json": mockup_config_json,
        "mockup_produto": mockup_produto,
        "mockup_config_json_modelo": mockup_config_json_modelo,
    }


def mockup_json_efetivo_para_paginas(
    mockup_meta: dict[str, Any],
    page_count: int,
) -> Optional[str]:
    """
    Mesma regra da Papelaria: 2+ páginas → mockup «frente_verso» do produto;
    1 página → «frente». Sem variação, cai no JSON do modelo / do aplicar_no_modelo.
    """
    produto = mockup_meta.get("mockup_produto")
    if isinstance(produto, dict):
        chave = "frente_verso" if int(page_count or 0) >= 2 else "frente"
        variante = produto.get(chave)
        if isinstance(variante, str) and variante.strip():
            return variante.strip()
        reserva = mockup_meta.get("mockup_config_json_modelo")
        if isinstance(reserva, str) and reserva.strip():
            return reserva.strip()
        return None
    atual = mockup_meta.get("mockup_config_json")
    if isinstance(atual, str) and atual.strip():
        return atual.strip()
    return None


def _os_observ(ano: int, os_id: int) -> str:
    rows = db.execute_query(
        """
        SELECT d.Observ AS observ
        FROM tabDetalhesServico d
        WHERE d.NroProtocoloLinkDet = %(nro)s AND d.AnoProtocoloLinkDet = %(ano)s
        LIMIT 1
        """,
        {"nro": os_id, "ano": ano},
    )
    if not rows:
        return ""
    return str(rows[0].get("observ") or "").strip()


def build_portal_papelaria_edit_payload(
    proof_row: dict,
    ano: int,
    os_id: int,
) -> dict[str, Any] | None:
    """Dados para edição de campos e prévia ao vivo no portal de prova."""
    ctx = resolve_papelaria_proof_context(proof_row, ano, os_id)
    if not ctx or not ctx.get("job_id"):
        return None

    from services.papelaria_jobs_service import get_job
    from services.papelaria_models_service import get_modelo_with_preview

    job = get_job(int(ctx["job_id"]))
    if not job:
        return None

    from services.papelaria_campos_produto import (
        campos_formulario_com_produto,
        carregar_de_dados,
        preview_config_com_produto,
    )

    modelo_id = job.get("modelo_id")
    modelo = get_modelo_with_preview(int(modelo_id)) if modelo_id else None
    job_dados_raw = job.get("dados") if isinstance(job.get("dados"), dict) else {}
    # Corel real da pasta: mesmos campos do produto que o SEFOC vê/editou.
    produto = carregar_de_dados(job_dados_raw)
    campos_formulario = campos_formulario_com_produto(
        (modelo or {}).get("campos_formulario") or [],
        (modelo or {}).get("campos") or {},
        produto,
    )
    preview_json = preview_config_com_produto(
        (modelo or {}).get("preview_config_json"), produto
    )
    # Metadados do job (não são campos do formulário / prévia).
    _META_JOB = frozenset(
        {
            "prova_numero",
            "prova_pdf_ms",
            "prova_web_pdf_name",
            "gerado_por",
            "gerado_por_corel_do_pdf",
        }
    )
    job_dados = {
        k: ("" if v is None else str(v))
        for k, v in job_dados_raw.items()
        if not str(k).startswith("__") and k not in _META_JOB
    }

    from services.papelaria_faces_service import composicao_do_job
    from services.papelaria_prova_pdf_service import tem_modelo_pdf

    composicao = composicao_do_job(job)
    tem_pdf = bool(modelo_id) and (
        tem_modelo_pdf(int(modelo_id))
        or (
            composicao is not None
            and tem_modelo_pdf(int(composicao["frente"]["modelo_id"]))
            and tem_modelo_pdf(int(composicao["verso"]["modelo_id"]))
        )
    )
    # Chaves internas usadas na prévia PDF ao vivo (redes / textos editados).
    extras_previa: dict[str, str] = {}
    for chave in ("__redes", "__redes_estilo", "__textos"):
        val = job_dados_raw.get(chave)
        if val is not None and str(val).strip() != "":
            extras_previa[chave] = val if isinstance(val, str) else str(val)

    return {
        "proof_id": ctx["proof_id"],
        "job_id": ctx["job_id"],
        "modelo_id": modelo_id,
        "job_dados": job_dados,
        "campos_formulario": campos_formulario,
        "preview_config_json": preview_json,
        "tem_preview_config": bool(preview_json),
        "tem_prova_pdf": tem_pdf,
        "composicao": composicao,
        "previa_extras": extras_previa,
        "produto": ctx.get("produto") or (modelo or {}).get("produto") or "",
        "arquivo_modelo": ctx.get("arquivo_modelo") or "",
        "frente_verso": ctx.get("frente_verso") or "",
        "cores": ctx.get("cores") or (modelo or {}).get("cores") or "",
        "os_observ": _os_observ(ano, os_id),
    }


_PROVA_JOB_TIPOS = frozenset(
    {
        "create",
        "manual_corel",
        "export_existing_cdr",
        "credenciais_depol",
    }
)


def _as_positive_int(value: Any) -> int:
    try:
        n = int(str(value or "").strip() or 0)
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def _rodada_de_token(row: dict[str, Any]) -> dict[str, Any] | None:
    """Pedido de alteração de um token recusado (campos JSON e/ou texto livre)."""
    base = {
        "versao": str(row.get("Versao") or "").strip(),
        "token_id": row.get("ID"),
        "data_resposta": row.get("DataResposta"),
    }
    raw = row.get("AlteracoesJson")
    if raw is None:
        # Pedido só com texto livre: sem campos, mas com a observação do cliente.
        observacao = str(row.get("Observacao") or "").strip()
        if not observacao:
            return None
        return {
            **base,
            "campos": {},
            "observacao_cliente": observacao,
            "modelo_id": None,
            "job_id": row.get("JobIdPapelaria"),
        }
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return None
    elif isinstance(raw, dict):
        parsed = raw
    else:
        return None
    if not isinstance(parsed, dict):
        return None
    campos = parsed.get("campos")
    if not isinstance(campos, dict):
        campos = {}
    return {
        **base,
        "campos": {str(k): str(v) for k, v in campos.items()},
        "observacao_cliente": str(parsed.get("observacao_cliente") or "").strip(),
        "versao": str(parsed.get("versao") or row.get("Versao") or "").strip(),
        "modelo_id": parsed.get("modelo_id"),
        "job_id": parsed.get("job_id") or row.get("JobIdPapelaria"),
    }


def load_cliente_alteracoes_ciclo(ano: int, os_id: int) -> list[dict[str, Any]]:
    """
    Pedidos de alteração do cliente desde a última aprovação, do mais antigo
    para o mais novo. O trabalho só termina quando uma prova é aprovada: até
    lá, as alterações de todas as rodadas valem juntas.
    """
    if os_id < 5000:
        return []
    rows = db.execute_query(
        """
        SELECT ID, Aprovado, AlteracoesJson, Versao, Observacao, JobIdPapelaria,
               COALESCE(DataResposta, DataEnvio) AS DataResposta
        FROM tabProofTokens
        WHERE NroProtocolo = %(nro)s AND AnoProtocolo = %(ano)s
          AND (
            Aprovado = 1
            OR (Aprovado = 0
                AND (AlteracoesJson IS NOT NULL OR COALESCE(TRIM(Observacao), '') <> ''))
          )
        ORDER BY ID ASC
        """,
        {"nro": os_id, "ano": ano},
    )
    rodadas: list[dict[str, Any]] = []
    for row in rows or []:
        if _as_positive_int(row.get("Aprovado")):
            rodadas = []  # a aprovação encerra o trabalho anterior
            continue
        rodada = _rodada_de_token(row)
        if rodada:
            rodadas.append(rodada)
    return rodadas


def load_cliente_alteracao_prova(ano: int, os_id: int) -> dict[str, Any] | None:
    """
    Pedido de alteração em aberto: dados da última rodada (observação, versão,
    job), campos de todas as rodadas desde a última aprovação somados (a mais
    nova vence) e a lista ``rodadas`` para o histórico.
    """
    rodadas = load_cliente_alteracoes_ciclo(ano, os_id)
    if not rodadas:
        return None
    campos: dict[str, str] = {}
    for rodada in rodadas:
        campos.update(rodada.get("campos") or {})
    return {**rodadas[-1], "campos": campos, "rodadas": rodadas}


def cliente_alteracao_ainda_pendente(
    ano: int, os_id: int, alt: dict[str, Any] | None
) -> bool:
    """True enquanto não houver prova completed gerada após o pedido do cliente."""
    if not alt:
        return False
    alt_ver = _as_positive_int(alt.get("versao"))
    alt_job_id = _as_positive_int(alt.get("job_id"))
    jobs = list_jobs_for_os(ano, os_id, limit=50)
    for job in jobs:
        if job.get("status") != STATUS_COMPLETED:
            continue
        if (job.get("prova_revisao") or "").strip() == "discarded":
            continue
        tipo = (job.get("tipo_job") or "create").strip()
        if tipo not in _PROVA_JOB_TIPOS:
            continue
        job_ver = _as_positive_int(job.get("versao"))
        job_id = _as_positive_int(job.get("id"))
        if alt_ver and job_ver > alt_ver:
            return False
        if alt_job_id and job_id > alt_job_id:
            return False
        # Última prova completed ainda é a rejeitada (ou mesma versão).
        return True
    return True


_OBS_ANDAMENTO_MAX = 3800
_NEGRITO_RE = re.compile(r"\*\*(.*?)\*\*", re.DOTALL)


def _valor_obs(texto: Any) -> str:
    """Valor de campo para a observação: sem marcação de negrito, numa linha só."""
    plano = _NEGRITO_RE.sub(r"\1", str(texto or "")).replace("\r\n", "\n").strip()
    plano = " / ".join(linha.strip() for linha in plano.split("\n") if linha.strip())
    return f'"{plano}"' if plano else "(vazio)"


_ROTULOS_PADRAO = {
    "uf": "UF",
    "email": "E-mail",
    "nome_deputado": "Nome",
    "nome_assessor": "Nome do assessor",
    "genero": "Gênero",
}


def _rotulo_padrao(chave: str) -> str:
    """Rótulo legível quando o modelo não informa (ex.: ``telefone_gab`` → «Telefone gab»)."""
    if chave in _ROTULOS_PADRAO:
        return _ROTULOS_PADRAO[chave]
    texto = chave.replace("_", " ").strip()
    return texto[:1].upper() + texto[1:] if texto else chave


def _rotulos_dos_campos(modelo_id: Any) -> dict[str, str]:
    try:
        mid = int(modelo_id or 0)
    except (TypeError, ValueError):
        return {}
    if mid <= 0:
        return {}
    try:
        from services.papelaria_models_service import get_modelo_by_id

        modelo = get_modelo_by_id(mid) or {}
        return {
            str(c.get("key")): str(c.get("label") or c.get("key"))
            for c in modelo.get("campos_formulario") or []
            if c.get("key")
        }
    except Exception:  # noqa: BLE001 — sem rótulo, usa a chave
        return {}


def descrever_alteracao_cliente(
    *,
    versao: str,
    resumo: dict[str, list[dict[str, str]]],
    observacao: str = "",
    rotulos: Optional[dict[str, str]] = None,
) -> str:
    """
    Observação do andamento «Alterar Prova N» com o que o cliente pediu: o
    texto correto de cada campo, inclusive o que ele editou direto na prévia.
    """
    rotulos = rotulos or {}
    ver = str(versao or "1").strip() or "1"
    linhas = [f"Alterar Prova {ver}"]
    campos = resumo.get("campos") or []
    if campos:
        linhas.append("Campos alterados pelo cliente:")
        for c in campos:
            nome = rotulos.get(c["key"]) or _rotulo_padrao(c["key"])
            linhas.append(f"- {nome}: de {_valor_obs(c.get('antes'))} para {_valor_obs(c.get('depois'))}")
    textos = resumo.get("textos") or []
    if textos:
        linhas.append("Textos alterados na prévia:")
        for t in textos:
            antes = t.get("antes") or ""
            depois = t.get("depois") or ""
            if not depois:
                linhas.append(f"- {t.get('marcador')}: remover {_valor_obs(antes)}")
            else:
                linhas.append(f"- {t.get('marcador')}: de {_valor_obs(antes)} para {_valor_obs(depois)}")
    redes = resumo.get("redes") or []
    if redes:
        linhas.append("Redes sociais:")
        for r in redes:
            nome = r.get("rede") or r.get("chave")
            if not r.get("antes"):
                linhas.append(f"- {nome}: incluir {_valor_obs(r.get('depois'))}")
            elif not r.get("depois"):
                linhas.append(f"- {nome}: retirar {_valor_obs(r.get('antes'))}")
            else:
                linhas.append(f"- {nome}: de {_valor_obs(r.get('antes'))} para {_valor_obs(r.get('depois'))}")
    obs = (observacao or "").strip()
    if obs:
        linhas.append(f"Observação do cliente: {obs}")
    texto = "\n".join(linhas)
    if len(texto) > _OBS_ANDAMENTO_MAX:
        texto = texto[: _OBS_ANDAMENTO_MAX - 60].rstrip() + "\n… (lista completa na página Papelaria)"
    return texto


def texto_andamento_alteracao(
    *,
    versao: str,
    alteracoes_campos: dict[str, Any],
    job_id: Any,
    modelo_id: Any,
    observacao: str = "",
) -> str:
    """Compara o pedido com a prova recusada e descreve para o andamento."""
    from services.papelaria_models_service import _dados_do_job, resumir_rodada_cliente

    job = _dados_do_job(job_id)
    dados = job.get("dados") if job and isinstance(job.get("dados"), dict) else {}
    job_dados = {str(k): str(v) for k, v in (dados or {}).items()}
    resumo = resumir_rodada_cliente(alteracoes_campos or {}, job_dados, modelo_id)
    return descrever_alteracao_cliente(
        versao=versao,
        resumo=resumo,
        observacao=observacao,
        rotulos=_rotulos_dos_campos(modelo_id),
    )
