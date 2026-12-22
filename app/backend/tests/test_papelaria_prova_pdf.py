"""Modo «Prova PDF»: prova gerada no servidor a partir do PDF do modelo."""
from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest

fitz = pytest.importorskip("fitz")

_FONTE = r"C:\Windows\Fonts\arial.ttf"


def _pdf_modelo() -> bytes:
    """Cartão 90×50 mm com fonte TrueType embutida inteira (Type0/Identity-H)."""
    if not os.path.isfile(_FONTE):
        pytest.skip("fonte Arial indisponível")
    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.insert_text((20, 40), "NOMETITULAR", fontname="F1", fontsize=11)
    page.insert_text((20, 60), "Fixo Maria José", fontname="F1", fontsize=8)
    data = doc.tobytes()
    doc.close()
    return data


def _textos(pdf: bytes) -> str:
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        return " ".join(p.get_text() for p in doc).replace(" ", " ")
    finally:
        doc.close()


def test_analisar_pdf_lista_textos_e_fonte():
    from services import papelaria_prova_pdf_service as svc

    analise = svc.analisar_pdf(_pdf_modelo())
    marcadores = [t["marcador"] for t in analise["textos"]]
    assert "NOMETITULAR" in marcadores
    assert "Fixo Maria José" in marcadores
    assert analise["fontes"] and analise["fontes"][0]["editavel"] is True


def test_renderizar_troca_marcador_e_mantem_fixo():
    from services import papelaria_prova_pdf_service as svc

    campos = [
        {
            "marcador": "NOMETITULAR",
            "pagina": 1,
            "template": "{nome_deputado}",
            "alinhamento": "auto",
            "ancora": "auto",
            "entrelinha": 1.2,
            "reduzir_para_caber": True,
        }
    ]
    saida = svc.renderizar(_pdf_modelo(), campos, {"nome_deputado": "José Maria"})
    texto = _textos(saida)
    assert "José Maria" in texto
    assert "NOMETITULAR" not in texto
    assert "Fixo Maria José" in texto


@pytest.mark.parametrize(
    "cor,operador,separacoes",
    [
        ((0, 0, 0, 0.8), b"0 0 0 0.8 k", (0, 0, 0, 204)),
        ((0, 0, 0, 1), b"0 0 0 1 k", (0, 0, 0, 255)),
        ((0.25,), b"0 0 0 0.75 k", (0, 0, 0, 191)),
        ((0.25, 0.25, 0.25), b"0 0 0 0.75 k", (0, 0, 0, 191)),
        ((1, 0, 0, 0), b"1 0 0 0 k", (255, 0, 0, 0)),
    ],
)
def test_campo_em_fonte_simples_mantem_separacao_na_prova(cor, operador, separacoes):
    from services import papelaria_prova_pdf_service as svc

    if not os.path.isfile(_FONTE):
        pytest.skip("fonte Arial indisponível")
    with fitz.open() as modelo:
        pagina = modelo.new_page(width=255.1, height=141.7)
        pagina.insert_font(fontname="F1", fontfile=_FONTE, set_simple=True)
        pagina.insert_text((20, 40), "MARCADOR", fontname="F1", fontsize=14, color=cor)
        campos = [{"marcador": "MARCADOR", "pagina": 1, "template": "TESTE"}]
        pdf = svc.renderizar(modelo.tobytes(), campos, {})
    with fitz.open(stream=pdf, filetype="pdf") as prova:
        assert prova[0].get_text().strip() == "TESTE"
        assert operador in prova[0].read_contents()
        pix = prova[0].get_pixmap(colorspace=fitz.csCMYK)
        assert tuple(max(pix.samples[i::4]) for i in range(4)) == separacoes


@pytest.mark.parametrize("traco", [True, False])
def test_fio_em_formulario_reposicionado_mantem_k(traco):
    from services import papelaria_prova_pdf_service as svc

    with fitz.open() as origem, fitz.open() as doc:
        orig = origem.new_page(width=150, height=100)
        if traco:
            orig.draw_line((20, 40), (110, 40), color=(0, 0, 0, 0.6), width=1)
        else:
            orig.draw_rect(fitz.Rect(20, 39.5, 110, 40.5), color=None, fill=(0, 0, 0, 0.6))
        page = doc.new_page(width=150, height=100)
        page.show_pdf_page(page.rect, origem, 0)
        linhas = svc._linhas_horizontais(page, svc.CoresPagina(page, incluir_fios=True))
        medidas = [{"bbox": fitz.Rect(20, 49, 110, 55), "topo_original": 49, "topo_novo": 59}]
        ops = svc._mover_linhas_acima(doc, page, linhas, medidas)
        assert ops and ops[0].startswith("q 0 0 0 0.6 " + ("K" if traco else "k"))


@pytest.mark.parametrize(
    "template,dados,esperado",
    [
        ("{nome_deputado}", {}, ""),
        ("{partido}/{uf}", {}, ""),
        ("{partido}/{uf}", {"partido": "PSD", "uf": "SP"}, "PSD/SP"),
        ("Fone: {telefone}", {"telefone": "  "}, ""),
        ("Fone: {telefone}", {"telefone": "3215-5569"}, "Fone: 3215-5569"),
        (
            "Câmara dos Deputados\nGabinete {gabinete}\nFone: {telefone}",
            {"telefone": "1"},
            "Câmara dos Deputados\nFone: 1",
        ),
        ("Texto fixo", {}, "Texto fixo"),
    ],
)
def test_texto_do_campo_remove_linhas_sem_informacao(template, dados, esperado):
    from services import papelaria_prova_pdf_service as svc

    plain, _ranges = svc._texto_do_campo(template, dados)
    assert plain == esperado


def test_texto_do_campo_parseia_negrito_inline():
    from services import papelaria_prova_pdf_service as svc

    plain, ranges = svc._texto_do_campo(
        "Gabinete {genero_curto} **{nome_deputado}**",
        {"genero": "Deputada Federal", "nome_deputado": "Maria Silva"},
    )
    assert plain == "Gabinete Deputada Maria Silva"
    assert ranges
    assert plain[ranges[0][0] : ranges[0][1]] == "Maria Silva"


def test_segmentos_por_linha_respeita_offsets():
    from services import papelaria_prova_pdf_service as svc

    segs = svc._segmentos_por_linha(
        "Alpha\nBeta Gamma",
        [(6, 10)],  # "Beta"
    )
    assert segs[0] == [("Alpha", False)]
    assert segs[1] == [("Beta", True), (" Gamma", False)]


def test_renderizar_campo_vazio_remove_texto_do_modelo():
    from services import papelaria_prova_pdf_service as svc

    campos = [
        {"marcador": "NOMETITULAR", "pagina": 1, "template": "Dep. {nome_deputado}"},
    ]
    texto = _textos(svc.renderizar(_pdf_modelo(), campos, {"nome_deputado": ""}))
    assert "NOMETITULAR" not in texto
    assert "Dep." not in texto
    assert "Fixo Maria José" in texto


_FONTE_BOLD = r"C:\Windows\Fonts\arialbd.ttf"


def _pdf_modelo_com_bold() -> bytes:
    if not os.path.isfile(_FONTE) or not os.path.isfile(_FONTE_BOLD):
        pytest.skip("fontes Arial/Arial Bold indisponíveis")
    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.insert_font(fontname="F2", fontfile=_FONTE_BOLD)
    page.insert_text((20, 40), "NOMETITULAR", fontname="F1", fontsize=11)
    # Garante que a Bold fique nos recursos da página.
    page.insert_text((20, 120), " ", fontname="F2", fontsize=1)
    data = doc.tobytes()
    doc.close()
    return data


def test_renderizar_aplica_negrito_inline():
    from services import papelaria_prova_pdf_service as svc

    campos = [
        {
            "marcador": "NOMETITULAR",
            "pagina": 1,
            "template": "Dep. **{nome_deputado}**",
            "alinhamento": "esquerda",
            "ancora": "topo",
            "entrelinha": 1.2,
            "reduzir_para_caber": True,
        }
    ]
    saida = svc.renderizar(
        _pdf_modelo_com_bold(), campos, {"nome_deputado": "José Maria"}
    )
    texto = _textos(saida)
    assert "José Maria" in texto
    assert "**" not in texto
    assert "NOMETITULAR" not in texto


def test_renderizar_negrito_sem_fonte_bold_simula_com_aviso():
    from services import papelaria_prova_pdf_service as svc

    campos = [
        {
            "marcador": "NOMETITULAR",
            "pagina": 1,
            "template": "**{nome_deputado}**",
            "alinhamento": "auto",
            "ancora": "auto",
            "entrelinha": 1.2,
            "reduzir_para_caber": True,
        }
    ]
    avisos: list[str] = []
    saida = svc.renderizar(
        _pdf_modelo(), campos, {"nome_deputado": "Maria"}, avisos=avisos
    )
    assert "Maria" in _textos(saida)
    assert "**" not in _textos(saida)
    assert avisos and "negrito" in avisos[0].lower()


def test_salvar_campos_ignora_marcador_inexistente(tmp_path, monkeypatch):
    from services import papelaria_prova_pdf_service as svc

    monkeypatch.setattr(svc, "RAIZ_MODELOS_PDF", tmp_path)
    svc.salvar_pdf_modelo(7, filename="modelo.pdf", content=_pdf_modelo())
    assert svc.tem_modelo_pdf(7) is False  # sem campo ligado ainda
    res = svc.salvar_campos(
        7,
        [
            {"marcador": "NOMETITULAR", "pagina": 1, "template": "{nome_deputado}"},
            {"marcador": "Não existe", "pagina": 1, "template": "{x}"},
        ],
    )
    assert [c["marcador"] for c in res["campos"]] == ["NOMETITULAR"]
    assert svc.tem_modelo_pdf(7) is True
    svc.remover_modelo_pdf(7)
    assert svc.tem_modelo_pdf(7) is False


def test_salvar_campos_vazio_nao_apaga_sem_limpar(tmp_path, monkeypatch):
    from services import papelaria_prova_pdf_service as svc
    import pytest

    monkeypatch.setattr(svc, "RAIZ_MODELOS_PDF", tmp_path)
    svc.salvar_pdf_modelo(7, filename="modelo.pdf", content=_pdf_modelo())
    svc.salvar_campos(
        7,
        [{"marcador": "NOMETITULAR", "pagina": 1, "template": "{nome_deputado}"}],
    )
    with pytest.raises(svc.ProvaPdfError, match="limpeza"):
        svc.salvar_campos(7, [])
    assert [c["marcador"] for c in svc.carregar_config(7)["campos"]] == [
        "NOMETITULAR"
    ]
    res = svc.salvar_campos(7, [], limpar=True)
    assert res["campos"] == []


def test_salvar_pdf_rejeita_arquivo_invalido(tmp_path, monkeypatch):
    from services import papelaria_prova_pdf_service as svc

    monkeypatch.setattr(svc, "RAIZ_MODELOS_PDF", tmp_path)
    with pytest.raises(Exception):
        svc.salvar_pdf_modelo(7, filename="x.pdf", content=b"nao e pdf")


def test_modo_prova_pdf_persiste(tmp_path, monkeypatch):
    from services import papelaria_prova_modo as modo

    monkeypatch.setattr(modo, "_SETTINGS_PATH", tmp_path / "papelaria_settings.json")
    modo.set_modo(modo.MODO_PROVA_PDF)
    assert modo.get_modo() == "prova_pdf"


# --------------------------------------------------------------------------
# create_job: só desvia para o servidor quando o modo é prova_pdf E há PDF.
# --------------------------------------------------------------------------


def _run_create(monkeypatch, *, modo: str, tem_pdf: bool):
    from services import papelaria_jobs_service as svc

    inserted: dict = {}
    executados: list[str] = []
    logs: list[str] = []
    gerados: list[int] = []

    class _FakeCursor:
        lastrowid = 42

        def execute(self, sql, params=None):
            executados.append(sql)
            if "INSERT INTO tabPapelariaJobs" in sql:
                inserted.update(params)

    def fake_query(sql, params=None):
        if "FROM tabProtocolos" in sql:
            return [{"NroProtocolo": 5954, "AnoProtocolo": 2026, "produto": "Ct Visita"}]
        if "MAX(OrdemFila)" in sql:
            return [{"next_pos": 3}]
        if "INSERT INTO tabPapelariaJobLog" in sql:
            logs.append(params["msg"])
        return []

    monkeypatch.setattr(svc.db, "execute_query", fake_query)
    monkeypatch.setattr(
        svc.db, "execute_transaction", lambda ops: [op(_FakeCursor()) for op in ops]
    )
    monkeypatch.setattr(
        svc,
        "get_job",
        lambda job_id: {"id": job_id, "ano_protocolo": 2026, "nro_protocolo": 5954, "status": "pending", "dados": {}},
    )
    cdrs_consultados: list[int] = []

    def _cdrs(ano, nro):
        cdrs_consultados.append(nro)
        return []

    monkeypatch.setattr(svc, "list_os_usable_cdrs", _cdrs)
    monkeypatch.setattr("services.papelaria_prova_modo.get_modo", lambda: modo)
    monkeypatch.setattr(
        "services.papelaria_prova_pdf_service.tem_modelo_pdf", lambda modelo_id: tem_pdf
    )

    def _gerar(job_id):
        gerados.append(job_id)
        return {"id": job_id, "status": "completed"}

    monkeypatch.setattr("services.papelaria_prova_pdf_service.gerar_prova_do_job", _gerar)
    from tests.test_papelaria_jobs_service import MODEL_SAMPLE

    with patch.object(svc, "broadcast_job_update"), patch(
        "services.papelaria_models_service.get_modelo_by_id", return_value=MODEL_SAMPLE
    ):
        job = svc.create_job(
            ano=2026,
            nro=5954,
            modelo_id=1,
            dados={"nome_deputado": "Fulano", "email": "a@b.c"},
            solicitado_por="918713",
        )
    return {
        "job": job,
        "inserted": inserted,
        "sql": executados,
        "logs": logs,
        "gerados": gerados,
        "cdrs": cdrs_consultados,
    }


def test_create_prova_pdf_com_modelo_gera_no_servidor(monkeypatch):
    from services import papelaria_jobs_service as svc

    r = _run_create(monkeypatch, modo="prova_pdf", tem_pdf=True)
    assert r["inserted"]["status"] == svc.STATUS_PROCESSING
    assert any("WorkerID" in s for s in r["sql"])
    assert r["gerados"] == [42]
    assert r["cdrs"] == []  # não procura Corel na pasta
    assert r["job"]["status"] == "completed"


def test_create_prova_pdf_sem_modelo_vai_para_worker(monkeypatch):
    from services import papelaria_jobs_service as svc

    r = _run_create(monkeypatch, modo="prova_pdf", tem_pdf=False)
    assert r["inserted"]["status"] == svc.STATUS_PENDING
    assert r["gerados"] == []
    assert any("gerado pelo CorelDRAW" in m for m in r["logs"])


@pytest.mark.parametrize("modo", ["prova_web", "prova_email"])
def test_create_outros_modos_inalterados(monkeypatch, modo):
    from services import papelaria_jobs_service as svc

    r = _run_create(monkeypatch, modo=modo, tem_pdf=True)
    assert r["inserted"]["status"] == svc.STATUS_PENDING
    assert r["gerados"] == []
    assert not any("WorkerID" in s for s in r["sql"])
    assert not any("Prova PDF" in m for m in r["logs"])
    assert json.loads(r["inserted"]["dados"])["nome_deputado"] == "Fulano"


# --------------------------------------------------------------------------
# Linha com estilos mistos (ex.: nome em negrito no meio do cabeçalho) vira
# UM texto do PDF — antes cada troca de fonte virava um campo independente.
# --------------------------------------------------------------------------


def _pdf_linha_mista() -> bytes:
    if not os.path.isfile(_FONTE) or not os.path.isfile(_FONTE_BOLD):
        pytest.skip("fontes Arial/Arial Bold indisponíveis")
    reg, bold = fitz.Font(fontfile=_FONTE), fitz.Font(fontfile=_FONTE_BOLD)
    doc = fitz.open()
    page = doc.new_page(width=420, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.insert_font(fontname="F2", fontfile=_FONTE_BOLD)
    x, y, tam = 20.0, 40.0, 10.0
    for trecho, nome, fonte in (
        ("Gabinete do Deputado ", "F1", reg),
        ("Nome Deputado", "F2", bold),
        (", PARTIDO/UF", "F1", reg),
    ):
        page.insert_text((x, y), trecho, fontname=nome, fontsize=tam)
        x += fonte.text_length(trecho, fontsize=tam)
    page.insert_text((300, 40), "LED", fontname="F1", fontsize=tam)  # longe: texto à parte
    data = doc.tobytes()
    doc.close()
    return data


def test_analisar_pdf_junta_linha_com_estilos_mistos():
    from services import papelaria_prova_pdf_service as svc

    textos = svc.analisar_pdf(_pdf_linha_mista())["textos"]
    marcadores = [t["marcador"] for t in textos]
    assert "Gabinete do Deputado Nome Deputado, PARTIDO/UF" in marcadores
    assert "Nome Deputado" not in marcadores
    assert "LED" in marcadores
    linha = next(t for t in textos if t["marcador"].startswith("Gabinete"))
    assert len(linha["fontes"]) == 2
    assert [tr["negrito"] for tr in linha["trechos"]] == [False, True, False]


def test_renderizar_linha_mista_substitui_a_linha_inteira():
    from services import papelaria_prova_pdf_service as svc

    campos = [
        {
            "marcador": "Gabinete do Deputado Nome Deputado, PARTIDO/UF",
            "pagina": 1,
            "template": "Gabinete do {genero} **{nome_deputado}**, {partido}/{uf}",
        }
    ]
    dados = {"genero": "Deputada", "nome_deputado": "Maria Silva", "partido": "PT", "uf": "DF"}
    texto = _textos(svc.renderizar(_pdf_linha_mista(), campos, dados))
    assert "Maria Silva" in texto
    assert "PT/DF" in texto
    assert "PARTIDO/UF" not in texto
    assert "Nome Deputado" not in texto
    assert "LED" in texto


def test_renderizar_campo_legado_de_trecho_isolado_continua_funcionando():
    from services import papelaria_prova_pdf_service as svc

    campos = [{"marcador": "Nome Deputado", "pagina": 1, "template": "{nome_deputado}"}]
    texto = _textos(svc.renderizar(_pdf_linha_mista(), campos, {"nome_deputado": "Ana"}))
    assert "Ana" in texto
    assert "Gabinete do Deputado" in texto
    assert "PARTIDO/UF" in texto


def test_previa_png_aceita_modelo_e_usa_cache_de_cores(tmp_path, monkeypatch):
    """Prévia ao vivo: não consulta o banco quando recebe o modelo e reaproveita a leitura de cores."""
    from services import papelaria_prova_pdf_service as svc
    from services import papelaria_models_service as models_svc

    monkeypatch.setattr(svc, "RAIZ_MODELOS_PDF", tmp_path)
    svc.salvar_pdf_modelo(9, filename="modelo.pdf", content=_pdf_modelo())
    svc.salvar_campos(9, [{"marcador": "NOMETITULAR", "pagina": 1, "template": "{nome_deputado}"}])

    def _sem_banco(*_a, **_k):
        raise AssertionError("não deveria consultar o banco")

    monkeypatch.setattr(models_svc, "get_modelo_by_id", _sem_banco)
    chamadas: list[int] = []
    original = svc._cores_originais_por_texto
    monkeypatch.setattr(
        svc, "_cores_originais_por_texto", lambda doc, page: chamadas.append(1) or original(doc, page)
    )
    svc._CACHE_CORES.clear()
    r1 = svc.previa_png(9, {"nome_deputado": "Ana"}, dpi=50, modelo={})
    r2 = svc.previa_png(9, {"nome_deputado": "Bia"}, dpi=50, modelo={})
    assert r1["paginas"] and r2["paginas"] and r1["paginas"] != r2["paginas"]
    assert len(chamadas) == 1


# --------------------------------------------------------------------------
# «Reduzir para caber»: margem mínima fixa de 3 mm, redução mínima.
# --------------------------------------------------------------------------


def _span_do_texto(pdf: bytes, trecho: str) -> dict:
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        page = doc[0]
        largura = page.rect.width
        for b in page.get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                for s in l["spans"]:
                    if trecho in s["text"].replace(" ", " "):
                        return {**s, "largura_pagina": largura}
    finally:
        doc.close()
    raise AssertionError(f"texto {trecho!r} não encontrado")


def _campo_esquerda(reduzir: bool = True) -> list[dict]:
    return [
        {
            "marcador": "NOMETITULAR",
            "pagina": 1,
            "template": "{nome_deputado}",
            "alinhamento": "esquerda",
            "ancora": "topo",
            "reduzir_para_caber": reduzir,
        }
    ]


def _nome_com_largura(svc, alvo_pt: float) -> str:
    """Nome em Arial 11 pt com largura ≈ alvo_pt."""
    fonte = fitz.Font(fontfile=_FONTE)
    nome = "Maria"
    while fonte.text_length(nome + "a", fontsize=11) < alvo_pt:
        nome += "a"
    return nome


def test_reduzir_para_caber_nao_reduz_texto_que_respeita_3mm():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_modelo()  # NOMETITULAR em x=20 pt (~7 mm), página 90 mm
    # Termina a ~5 mm da borda: antes era reduzido (margem = texto mais perto
    # da borda, 7 mm); agora cabe dentro da margem mínima de 3 mm.
    nome = _nome_com_largura(svc, 255.1 - 20 - 14.2)
    s = _span_do_texto(svc.renderizar(pdf, _campo_esquerda(), {"nome_deputado": nome}), nome)
    assert s["size"] == pytest.approx(11, abs=0.01)
    assert s["largura_pagina"] - s["bbox"][2] >= svc.MARGEM_MINIMA_PT - 0.5


def test_reduzir_para_caber_reduz_o_minimo_ate_3mm():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_modelo()
    nome = _nome_com_largura(svc, 255.1 - 20 + 10)  # passaria da borda
    s = _span_do_texto(svc.renderizar(pdf, _campo_esquerda(), {"nome_deputado": nome}), nome)
    assert s["size"] < 11
    # Encosta na margem de 3 mm (tolerância de meio ponto pelo arredondamento do glifo).
    folga = s["largura_pagina"] - s["bbox"][2]
    assert folga == pytest.approx(svc.MARGEM_MINIMA_PT, abs=0.6)


def test_reduzir_para_caber_desmarcado_nao_reduz():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_modelo()
    nome = _nome_com_largura(svc, 255.1 - 20 + 10)
    s = _span_do_texto(
        svc.renderizar(pdf, _campo_esquerda(reduzir=False), {"nome_deputado": nome}),
        nome[:12],  # o fim sai da página e não é extraído
    )
    assert s["size"] == pytest.approx(11, abs=0.01)


def test_uppercase_grava_texto_em_maiusculas():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_modelo()
    campos = [
        {
            "marcador": "NOMETITULAR",
            "pagina": 1,
            "template": "{nome_deputado}",
            "alinhamento": "esquerda",
            "ancora": "topo",
            "reduzir_para_caber": True,
            "uppercase": True,
        }
    ]
    out = svc.renderizar(pdf, campos, {"nome_deputado": "Maria Silva"})
    s = _span_do_texto(out, "MARIA SILVA")
    assert "MARIA SILVA" in s["text"].replace("\u00a0", " ")


def test_normalizar_campo_uppercase_e_bloquear_edicao():
    from services import papelaria_prova_pdf_service as svc

    norm = svc._normalizar_campo(
        {
            "marcador": "X",
            "template": "{a}",
            "uppercase": True,
            "bloquear_edicao": True,
        },
        {"X"},
    )
    assert norm is not None
    assert norm["uppercase"] is True
    assert norm["bloquear_edicao"] is True
    norm_off = svc._normalizar_campo({"marcador": "X", "template": "{a}"}, {"X"})
    assert norm_off["uppercase"] is False
    assert norm_off["bloquear_edicao"] is False


def test_bloquear_edicao_ignora_texto_da_previa():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_modelo()
    campos = [
        {
            "marcador": "NOMETITULAR",
            "pagina": 1,
            "template": "{nome_deputado}",
            "alinhamento": "esquerda",
            "ancora": "topo",
            "reduzir_para_caber": True,
            "bloquear_edicao": True,
        }
    ]
    out = svc.renderizar(
        pdf,
        campos,
        {"nome_deputado": "Maria Silva"},
        textos={"1:NOMETITULAR": "Texto Digitado"},
    )
    _span_do_texto(out, "Maria Silva")
    with pytest.raises(AssertionError):
        _span_do_texto(out, "Texto Digitado")


# --------------------------------------------------------------------------
# Textos editados direto na prévia da página Papelaria.
# --------------------------------------------------------------------------


def test_renderizar_texto_editado_substitui_e_segue_config_do_campo():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_modelo()
    nome = _nome_com_largura(svc, 255.1 - 20 + 10)  # passaria da borda
    saida = svc.renderizar(
        pdf,
        _campo_esquerda(),
        {"nome_deputado": "Ana"},
        textos={"1:NOMETITULAR": nome},
    )
    s = _span_do_texto(saida, nome)
    assert "Ana" not in _textos(saida)
    # Mesma regra do campo: «reduzir para caber» até a margem de 3 mm.
    assert s["size"] < 11
    assert s["largura_pagina"] - s["bbox"][2] == pytest.approx(svc.MARGEM_MINIMA_PT, abs=0.6)


def test_renderizar_texto_editado_e_literal_e_vazio_apaga():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_modelo()
    saida = svc.renderizar(pdf, _campo_esquerda(), {"nome_deputado": "Ana"}, textos={"1:NOMETITULAR": "{uf} X"})
    assert "{uf} X" in _textos(saida)
    vazio = svc.renderizar(pdf, _campo_esquerda(), {"nome_deputado": "Ana"}, textos={"1:NOMETITULAR": ""})
    assert "Ana" not in _textos(vazio) and "NOMETITULAR" not in _textos(vazio)


def test_renderizar_devolve_regioes_dos_campos():
    from services import papelaria_prova_pdf_service as svc

    regioes: list[dict] = []
    campos = [{**_campo_esquerda()[0], "template": "Dep. {nome_deputado}/{uf}"}]
    svc.renderizar(_pdf_modelo(), campos, {"nome_deputado": "Ana", "uf": "SP"}, regioes=regioes)
    assert len(regioes) == 1
    r = regioes[0]
    assert r["pagina"] == 1 and r["marcador"] == "NOMETITULAR"
    assert r["texto"] == "Dep. Ana/SP"
    assert r["template"] == "Dep. {nome_deputado}/{uf}"
    assert r["valores"] == {"nome_deputado": "Ana", "uf": "SP"}
    assert r["editado"] is False
    x0, y0, x1, y1 = r["area"]
    # NOMETITULAR em (20, 40) pt numa página de 255×142 pt.
    assert 0.05 < x0 < 0.1 and x1 > x0 and 0.15 < y0 < y1 < 0.35


def test_previa_png_aplica_textos_e_devolve_chaves(tmp_path, monkeypatch):
    from services import papelaria_prova_pdf_service as svc

    monkeypatch.setattr(svc, "RAIZ_MODELOS_PDF", tmp_path)
    svc.salvar_pdf_modelo(9, filename="modelo.pdf", content=_pdf_modelo())
    svc.salvar_campos(9, [{"marcador": "NOMETITULAR", "pagina": 1, "template": "{nome_deputado}"}])
    dados = {
        "nome_deputado": "Ana",
        "__textos": json.dumps({"9:1:NOMETITULAR": "Texto livre", "8:1:NOMETITULAR": "outro modelo"}),
    }
    r = svc.previa_png(9, dados, dpi=40, modelo={})
    assert [g["chave"] for g in r["regioes"]] == ["9:1:NOMETITULAR"]
    reg = r["regioes"][0]
    assert reg["texto"] == "Texto livre" and reg["editado"] is True and reg["pagina_saida"] == 0


def test_normalizar_textos_valida_formato():
    from services import papelaria_prova_pdf_service as svc

    assert svc.normalizar_textos(None) == {}
    assert svc.normalizar_textos('{"3:1:NOME": "x"}') == {"3:1:NOME": "x"}
    for ruim in ("[]", '{"x": "y"}', '{"3:1:NOME": 5}', "{"):
        with pytest.raises(svc.ProvaPdfError):
            svc.normalizar_textos(ruim)
    assert svc.textos_do_modelo({"__textos": '{"3:1:A": "a", "4:1:B": "b"}'}, 3) == {"1:A": "a"}


def test_sanitize_dados_aceita_textos_editados():
    from services import papelaria_jobs_service as jobs_svc

    limpo = jobs_svc._sanitize_dados({"__textos": json.dumps({"3:1:NOME": "Ana"}), "nome": "x"})
    assert json.loads(limpo["__textos"]) == {"3:1:NOME": "Ana"}
    with pytest.raises(ValueError):
        jobs_svc._sanitize_dados({"__textos": '{"ruim": "x"}'})


# --------------------------------------------------------------------------
# Campo com textos juntados (rodapé de várias linhas) e fio que acompanha.
# --------------------------------------------------------------------------


def _pdf_rodape() -> bytes:
    """A5 com fio acima de um rodapé de duas linhas (como Timbrado A4 / Bloco A5)."""
    if not os.path.isfile(_FONTE):
        pytest.skip("fonte Arial indisponível")
    doc = fitz.open()
    page = doc.new_page(width=420, height=595)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.draw_line((30, 548), (390, 548), color=(0.35, 0.35, 0.35), width=0.6)
    page.insert_text((120, 562), "RODAPELINHAUM", fontname="F1", fontsize=8)
    page.insert_text((140, 572.5), "RODAPELINHADOIS", fontname="F1", fontsize=8)
    page.insert_text((40, 60), "CABECALHO", fontname="F1", fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def _fio_y(pdf: bytes) -> list[float]:
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        return [round(d["rect"].y0, 1) for d in doc[0].get_drawings() if d["rect"].width > 100]
    finally:
        doc.close()


def _topo_texto(pdf: bytes, depois_de: float = 500) -> float:
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        tops = [
            l["bbox"][1]
            for b in doc[0].get_text("dict")["blocks"]
            for l in b.get("lines", [])
            if l["bbox"][1] > depois_de and "".join(s["text"] for s in l["spans"]).strip()
        ]
        return round(min(tops), 1)
    finally:
        doc.close()


def _campo_rodape(template: str) -> dict:
    from services import papelaria_prova_pdf_service as svc

    return svc._normalizar_campo(
        {
            "marcador": "RODAPELINHAUM",
            "pagina": 1,
            "juntar": ["RODAPELINHADOIS", "INEXISTENTE", "RODAPELINHAUM"],
            "template": template,
            "ancora": "base",
            "entrelinha": 1.31,
        },
        {"RODAPELINHAUM", "RODAPELINHADOIS", "CABECALHO"},
    )


def test_normalizar_campo_juntar_so_textos_validos():
    assert _campo_rodape("x")["juntar"] == ["RODAPELINHADOIS"]


def test_rodape_juntado_vira_um_campo_e_fio_acompanha():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_rodape()
    gap_original = _topo_texto(pdf) - _fio_y(pdf)[0]

    # Duas linhas: igual ao modelo (fio não se move).
    regioes: list[dict] = []
    dois = svc.renderizar(pdf, [_campo_rodape("Linha A\nLinha B")], {}, regioes=regioes)
    texto = _textos(dois)
    assert "RODAPELINHAUM" not in texto and "RODAPELINHADOIS" not in texto
    assert "Linha A" in texto and "Linha B" in texto
    assert len(regioes) == 1 and regioes[0]["texto"] == "Linha A\nLinha B"
    assert _fio_y(dois) == _fio_y(pdf)

    # Três linhas: o bloco cresce para cima e o fio sobe junto.
    tres = svc.renderizar(pdf, [_campo_rodape("Nova\nLinha A\nLinha B")], {})
    assert _fio_y(tres)[0] < _fio_y(pdf)[0] - 8
    assert _topo_texto(tres) - _fio_y(tres)[0] == pytest.approx(gap_original, abs=0.6)

    # Uma linha: o fio desce até ficar à mesma distância do texto.
    uma = svc.renderizar(pdf, [_campo_rodape("Linha B")], {})
    assert _fio_y(uma)[0] > _fio_y(pdf)[0] + 8
    assert _topo_texto(uma) - _fio_y(uma)[0] == pytest.approx(gap_original, abs=0.6)


def test_fio_longe_do_campo_nao_se_move():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_rodape()
    campo = svc._normalizar_campo(
        {"marcador": "CABECALHO", "pagina": 1, "template": "A\nB\nC", "ancora": "base"},
        {"CABECALHO"},
    )
    assert _fio_y(svc.renderizar(pdf, [campo], {})) == _fio_y(pdf)


def test_salvar_campos_tira_campo_proprio_do_texto_juntado(tmp_path, monkeypatch):
    from services import papelaria_prova_pdf_service as svc

    monkeypatch.setattr(svc, "RAIZ_MODELOS_PDF", tmp_path)
    svc.salvar_pdf_modelo(5, filename="rodape.pdf", content=_pdf_rodape())
    r = svc.salvar_campos(
        5,
        [
            {"marcador": "RODAPELINHAUM", "pagina": 1, "juntar": ["RODAPELINHADOIS"], "template": "A\nB"},
            {"marcador": "RODAPELINHADOIS", "pagina": 1, "template": "B"},
        ],
    )
    assert [c["marcador"] for c in r["campos"]] == ["RODAPELINHAUM"]
    assert r["campos"][0]["juntar"] == ["RODAPELINHADOIS"]


def test_dpi_da_previa_adapta_ao_tamanho():
    """Prévia nítida: maior lado ~2400 px, entre 150 e 600 dpi."""
    from services import papelaria_prova_pdf_service as svc

    doc = fitz.open()
    doc.new_page(width=85 * 72 / 25.4, height=50 * 72 / 25.4)
    doc.new_page(width=595, height=842)
    doc.new_page(width=3000, height=3000)
    assert svc.dpi_da_previa(doc[0]) == svc.PREVIA_DPI_MAX
    assert svc.dpi_da_previa(doc[1]) == pytest.approx(205, abs=1)
    assert svc.dpi_da_previa(doc[2]) == svc.PREVIA_DPI_MIN
    doc.close()


# --------------------------------------------------------------------------
# Grupos de campos: empilhados, com o alinhamento do grupo.
# --------------------------------------------------------------------------


def _pdf_tres_linhas() -> bytes:
    """Três textos empilhados no meio da página (como nome / cargo / partido)."""
    if not os.path.isfile(_FONTE):
        pytest.skip("fonte Arial indisponível")
    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.insert_text((60, 55), "CAMPOUM", fontname="F1", fontsize=10)
    page.insert_text((60, 70), "CAMPODOIS", fontname="F1", fontsize=10)
    page.insert_text((60, 85), "CAMPOTRES", fontname="F1", fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def _y_das_linhas(pdf: bytes) -> dict[str, float]:
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        out = {}
        for b in doc[0].get_text("dict")["blocks"]:
            for l in b.get("lines", []):
                t = "".join(s["text"] for s in l["spans"]).strip().replace("\xa0", " ")
                out[t] = round(l["spans"][0]["origin"][1], 1)
        return out
    finally:
        doc.close()


def _campos_grupo(meio: str, ancora: str) -> list[dict]:
    from services import papelaria_prova_pdf_service as svc

    base = [("CAMPOUM", "Um"), ("CAMPODOIS", meio), ("CAMPOTRES", "Tres")]
    marc = {m for m, _ in base}
    return [
        svc._normalizar_campo(
            {"marcador": m, "pagina": 1, "template": t, "alinhamento": "esquerda", "ancora": "topo",
             "entrelinha": 1.5, "grupo": "g1", "grupo_ancora": ancora},
            marc,
        )
        for m, t in base
    ]


def test_grupo_centro_campo_do_meio_cresce_e_os_outros_se_afastam():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_tres_linhas()
    normal = _y_das_linhas(svc.renderizar(pdf, _campos_grupo("Dois", "centro"), {}))
    assert normal["Um"] == pytest.approx(55, abs=0.3)
    assert normal["Dois"] == pytest.approx(70, abs=0.3)
    assert normal["Tres"] == pytest.approx(85, abs=0.3)
    # O do meio ganha uma linha (15 pt): o de cima sobe 7,5 e o de baixo desce 7,5.
    duas = _y_das_linhas(svc.renderizar(pdf, _campos_grupo("Dois\nDois B", "centro"), {}))
    assert duas["Um"] == pytest.approx(55 - 7.5, abs=0.3)
    assert duas["Dois"] == pytest.approx(70 - 7.5, abs=0.3)
    assert duas["Dois B"] == pytest.approx(70 + 7.5, abs=0.3)
    assert duas["Tres"] == pytest.approx(85 + 7.5, abs=0.3)


def test_grupo_topo_e_base():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_tres_linhas()
    topo = _y_das_linhas(svc.renderizar(pdf, _campos_grupo("Dois\nDois B", "topo"), {}))
    assert topo["Um"] == pytest.approx(55, abs=0.3) and topo["Tres"] == pytest.approx(100, abs=0.3)
    base = _y_das_linhas(svc.renderizar(pdf, _campos_grupo("Dois\nDois B", "base"), {}))
    assert base["Um"] == pytest.approx(40, abs=0.3) and base["Tres"] == pytest.approx(85, abs=0.3)


def test_grupo_campo_vazio_fecha_o_espaco():
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_tres_linhas()
    y = _y_das_linhas(svc.renderizar(pdf, _campos_grupo("", "topo"), {}))
    assert "Dois" not in y
    assert y["Um"] == pytest.approx(55, abs=0.3) and y["Tres"] == pytest.approx(70, abs=0.3)


def test_salvar_campos_grupos_precisam_de_dois_campos(tmp_path, monkeypatch):
    from services import papelaria_prova_pdf_service as svc

    monkeypatch.setattr(svc, "RAIZ_MODELOS_PDF", tmp_path)
    svc.salvar_pdf_modelo(4, filename="g.pdf", content=_pdf_tres_linhas())
    r = svc.salvar_campos(
        4,
        [
            {"marcador": "CAMPOUM", "pagina": 1, "template": "a", "grupo": "g1"},
            {"marcador": "CAMPODOIS", "pagina": 1, "template": "b", "grupo": "g1"},
            {"marcador": "CAMPOTRES", "pagina": 1, "template": "c", "grupo": "g2"},
        ],
        grupos=[
            {"id": "g1", "nome": "Nome e cargo", "ancora": "centro", "alinhamento": "centro"},
            {"id": "g2", "ancora": "topo"},
        ],
    )
    assert r["grupos"] == [{"id": "g1", "nome": "Nome e cargo", "ancora": "centro", "alinhamento": "centro"}]
    por = {c["marcador"]: c for c in r["campos"]}
    assert por["CAMPOUM"]["grupo"] == "g1" and por["CAMPOUM"]["grupo_ancora"] == "centro"
    assert por["CAMPOUM"]["grupo_alinhamento"] == "centro"
    assert por["CAMPOTRES"]["grupo"] is None  # grupo de um campo só não vale


def _pdf_base_repeticao(y0: float = 40) -> bytes:
    if not os.path.isfile(_FONTE):
        pytest.skip("fonte Arial indisponível")
    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    for i, t in enumerate(("Gabinete 773", "Anexo III", "Telefone 3215")):
        page.insert_text((20, y0 + i * 12), t, fontname="F1", fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


def _linhas_com_y(pdf: bytes) -> list[tuple[str, float]]:
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        out = []
        for b in doc[0].get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                txt = "".join(s["text"] for s in ln["spans"]).replace("\xa0", " ").strip()
                if txt:
                    out.append((txt, round(ln["spans"][0]["origin"][1], 1)))
        return out
    finally:
        doc.close()


def test_agrupar_linhas_da_repeticao_vira_um_campo_no_mesmo_lugar():
    """Agrupar na prévia: 1º campo com o texto unido, os outros vazios (apagados)."""
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    base = _pdf_base_repeticao()
    campos, _ = campos_editaveis(base)
    textos = {
        "1:Gabinete 773": "Gabinete 773\nAnexo III\nTelefone 3215",
        "1:Anexo III": "",
        "1:Telefone 3215": "",
    }
    saida = svc.renderizar(base, campos, {}, textos=textos)
    linhas = _linhas_com_y(saida)
    assert [t for t, _ in linhas] == ["Gabinete 773", "Anexo III", "Telefone 3215"]
    # Cada texto aparece uma vez e a 1ª linha fica onde estava.
    ys = [y for _, y in linhas]
    assert abs(ys[0] - 40) < 1.5
    assert ys[0] < ys[1] < ys[2]


def test_apagar_campo_da_repeticao_com_texto_vazio():
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    base = _pdf_base_repeticao()
    campos, _ = campos_editaveis(base)
    saida = svc.renderizar(base, campos, {}, textos={"1:Anexo III": ""})
    assert [t for t, _ in _linhas_com_y(saida)] == ["Gabinete 773", "Telefone 3215"]


def test_agrupar_na_parte_de_baixo_cresce_para_baixo_com_topo():
    """Grupo no rodapé: «topo» (gravado ao agrupar) mantém a 1ª linha no lugar."""
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    base = _pdf_base_repeticao(y0=100)
    campos, _ = campos_editaveis(base)
    textos = {
        "1:Gabinete 773": "Gabinete 773\nAnexo III\nTelefone 3215",
        "1:Anexo III": "",
        "1:Telefone 3215": "",
    }
    saida = svc.renderizar(
        base, campos, {}, textos=textos, estilos={"1:Gabinete 773": {"align_v": "topo"}}
    )
    ys = [y for _, y in _linhas_com_y(saida)]
    assert abs(ys[0] - 100) < 1.5
    assert ys[0] < ys[1] < ys[2]


def test_grupo_da_previa_empilha_mantendo_a_fonte_de_cada_linha():
    """Agrupar: cada linha segue na sua fonte; a que ganha linha empurra as de baixo."""
    if not os.path.isfile(_FONTE_BOLD):
        pytest.skip("fonte Arial Bold indisponível")
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.insert_font(fontname="F2", fontfile=_FONTE_BOLD)
    page.insert_text((20, 40), "Gabinete 773", fontname="F2", fontsize=10)
    page.insert_text((20, 52), "Anexo III", fontname="F1", fontsize=8)
    page.insert_text((20, 64), "Telefone 3215", fontname="F1", fontsize=8)
    base = doc.tobytes()
    doc.close()

    campos, _ = campos_editaveis(base)
    grupo = {"grupo": "g1"}
    estilos = {"1:Gabinete 773": grupo, "1:Anexo III": grupo, "1:Telefone 3215": grupo}
    textos = {"1:Gabinete 773": "Gabinete 773", "1:Anexo III": "Anexo III\nBloco B", "1:Telefone 3215": "Telefone 3215"}
    regioes: list = []
    saida = svc.renderizar(base, campos, {}, textos=textos, estilos=estilos, regioes=regioes)

    out = fitz.open(stream=saida, filetype="pdf")
    spans = {}
    for b in out[0].get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            for sp in ln["spans"]:
                t = sp["text"].replace("\xa0", " ").strip()
                if t:
                    spans[t] = (sp["font"], round(sp["size"], 1), round(sp["origin"][1], 1))
    out.close()
    assert "Bold" in spans["Gabinete 773"][0] and spans["Gabinete 773"][1] == 10
    assert "Bold" not in spans["Anexo III"][0] and spans["Anexo III"][1] == 8
    assert abs(spans["Gabinete 773"][2] - 40) < 1 and abs(spans["Anexo III"][2] - 52) < 1
    # «Bloco B» entrou: Telefone desce uma linha (antes em 64).
    assert spans["Bloco B"][2] > spans["Anexo III"][2]
    assert spans["Telefone 3215"][2] > spans["Bloco B"][2] and spans["Telefone 3215"][2] > 66
    assert {r.get("grupo") for r in regioes} == {"g1"}


def test_estilo_aceita_grupo_e_rejeita_invalido():
    from services.papelaria_campos_estilo_service import CamposEstiloError, normalizar_campos_estilo

    assert normalizar_campos_estilo({"0:1:A": {"grupo": "g-1"}}) == {"0:1:A": {"grupo": "g-1"}}
    with pytest.raises(CamposEstiloError):
        normalizar_campos_estilo({"0:1:A": {"grupo": "../x"}})


def test_grupo_alinhado_na_base_fecha_o_espaco_das_linhas_apagadas():
    """Grupo de 3 com «base»: apagar as 2 de baixo leva a 1ª até a base do grupo."""
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    base = _pdf_base_repeticao()
    campos, _ = campos_editaveis(base)
    est = {"grupo": "g1", "align_v": "base", "align_h": "esquerda"}
    estilos = {"1:Gabinete 773": est, "1:Anexo III": est, "1:Telefone 3215": est}
    textos = {"1:Gabinete 773": "Gabinete 773", "1:Anexo III": "", "1:Telefone 3215": ""}
    regioes: list = []
    saida = svc.renderizar(base, campos, {}, textos=textos, estilos=estilos, regioes=regioes)
    linhas = _linhas_com_y(saida)
    assert [t for t, _ in linhas] == ["Gabinete 773"]
    # Base do grupo = linha do Telefone (64): a única linha vai para lá.
    assert abs(linhas[0][1] - 64) < 1.5
    assert {r["grupo_align_v"] for r in regioes} == {"base"}


def test_replica_detecta_bloco_por_fonte_tamanho_linhas_e_alinhamento():
    if not os.path.isfile(_FONTE_BOLD):
        pytest.skip("fonte Arial Bold indisponível")
    from services.papelaria_repeticao_service import campos_editaveis

    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.insert_font(fontname="F2", fontfile=_FONTE_BOLD)
    page.insert_text((20, 20), "Nome Negrito", fontname="F2", fontsize=10)  # outra fonte
    page.insert_text((20, 32), "Gabinete 773", fontname="F1", fontsize=10)
    page.insert_text((20, 44), "Anexo III", fontname="F1", fontsize=10)
    page.insert_text((20, 56), "Telefone 3215", fontname="F1", fontsize=10)
    page.insert_text((20, 68), "Rodapé menor", fontname="F1", fontsize=7)  # outro tamanho
    # Bloco centralizado em x=180 (larguras diferentes).
    for i, t in enumerate(("Centro", "Linha bem mais longa")):
        larg = fitz.Font(fontfile=_FONTE).text_length(t, fontsize=8)
        page.insert_text((180 - larg / 2, 100 + i * 10), t, fontname="F1", fontsize=8)
    base = doc.tobytes()
    doc.close()

    campos, _ = campos_editaveis(base)
    por = {c["marcador"]: c for c in campos}
    g = por["Gabinete 773"].get("grupo")
    assert g and por["Anexo III"]["grupo"] == g and por["Telefone 3215"]["grupo"] == g
    assert por["Gabinete 773"]["grupo_alinhamento"] == "esquerda"
    assert abs(por["Gabinete 773"]["entrelinha"] - 1.2) < 0.05
    assert not por["Nome Negrito"].get("grupo") and not por["Rodapé menor"].get("grupo")
    gc = por["Centro"].get("grupo")
    assert gc and gc != g and por["Linha bem mais longa"]["grupo"] == gc
    assert por["Centro"]["grupo_alinhamento"] == "centro"


def test_bloco_detectado_editar_uma_linha_empurra_as_outras():
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    base = _pdf_base_repeticao()
    campos, _ = campos_editaveis(base)
    assert len({c.get("grupo") for c in campos}) == 1
    regioes: list = []
    saida = svc.renderizar(base, campos, {}, textos={"1:Gabinete 773": "Gabinete 773\nBloco B"}, regioes=regioes)
    linhas = dict(_linhas_com_y(saida))
    assert abs(linhas["Gabinete 773"] - 40) < 1.5
    assert linhas["Anexo III"] > linhas["Bloco B"] > linhas["Gabinete 773"]
    assert linhas["Telefone 3215"] > linhas["Anexo III"]
    assert {r["grupo"] for r in regioes} == {"auto-1"}

    # Sem edição: o bloco fica intacto, mas a prévia já sabe que é um bloco.
    regioes = []
    svc.renderizar(base, campos, {}, textos={}, regioes=regioes)
    assert {(r["grupo"], r["grupo_align_h"]) for r in regioes} == {("auto-1", "esquerda")}


def test_replica_junta_pedacos_da_mesma_linha_e_ignora_sobrepostos():
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    if not os.path.isfile(_FONTE):
        pytest.skip("fonte Arial indisponível")
    fonte = fitz.Font(fontfile=_FONTE)
    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    page.insert_font(fontname="F1", fontfile=_FONTE)

    def direita(t: str, y: float, x1: float = 230) -> None:
        page.insert_text((x1 - fonte.text_length(t, fontsize=8), y), t, fontname="F1", fontsize=8)

    direita("Av. Tancredo Neves, 274", 40)
    direita("- Loja 1 - Térreo", 50)
    # «Bloco B» na mesma linha, um espaço antes (outro trecho do PDF).
    page.insert_text((230 - fonte.text_length("- Loja 1 - Térreo", fontsize=8) - 2.2 - fonte.text_length("Bloco B", fontsize=8), 50), "Bloco B", fontname="F1", fontsize=8)
    direita("Centro Empresarial", 60)
    base = doc.tobytes()
    doc.close()

    campos, _ = campos_editaveis(base)
    n = lambda t: t.replace("\xad", "-")  # noqa: E731 — hífen extraído como hífen suave
    por = {n(c["marcador"]): c for c in campos}
    assert "- Loja 1 - Térreo" not in por
    linha = por["Bloco B"]
    assert n(linha["template"]) == "Bloco B - Loja 1 - Térreo"
    assert [n(m) for m in linha["juntar"]] == ["- Loja 1 - Térreo"]
    g = linha["grupo"]
    assert g and por["Av. Tancredo Neves, 274"]["grupo"] == g == por["Centro Empresarial"]["grupo"]
    assert linha["grupo_alinhamento"] == "direita"

    # Editar a 1ª linha: a linha juntada desce inteira, alinhada à direita.
    regioes: list = []
    saida = svc.renderizar(
        base, campos, {}, textos={"1:Av. Tancredo Neves, 274": "Av. Tancredo Neves, 274\nSala 2"}, regioes=regioes
    )
    assert "Bloco B - Loja 1 - Térreo" in n(_textos(saida)).replace("\n", " ")
    assert any(n(r["texto"]) == "Bloco B - Loja 1 - Térreo" for r in regioes)


def test_detectar_blocos_linha_com_pedacos_sobrepostos_fica_de_fora():
    """Verso da SP 6374: «Blo» + «ck - Shop…» + «B» sobrepostos quebram o bloco."""
    from services.papelaria_repeticao_service import detectar_blocos

    def t(m, x0, x1, base):
        return {"marcador": m, "pagina": 2, "fonte": "Stone", "tamanho": 6.5,
                "bbox_pt": [x0, base - 4.8, x1, base + 1.7], "base_pt": base}

    textos = [
        t("Av. Tancredo Neves, nº 274", 153.05, 232.14, 77.18),
        t("ck    - Shop 1 - Ground Floor", 149.72, 232.14, 84.93),
        t("Blo", 140.72, 149.72, 84.93),
        t("B", 157.82, 161.55, 84.93),
        t("Iguatemi Business Center", 159.95, 232.14, 92.69),
        t("Path of the Trees", 180.0, 232.14, 100.45),
    ]
    ajustes, juntados = detectar_blocos(textos)
    assert not juntados
    grupos = {textos[i]["marcador"]: a.get("grupo") for i, a in ajustes.items()}
    # A linha bagunçada não entra; as de baixo seguem formando um bloco (à direita).
    assert "Blo" not in grupos and "B" not in grupos and "ck    - Shop 1 - Ground Floor" not in grupos
    assert grupos["Iguatemi Business Center"] == grupos["Path of the Trees"] is not None


def test_biblioteca_de_fontes_completa_o_subconjunto(tmp_path, monkeypatch):
    """Fonte do PDF em subconjunto + fonte inteira na biblioteca: a edição sai sem erro."""
    import shutil

    from services import papelaria_fontes_service as fontes_svc
    from services import papelaria_prova_pdf_service as svc

    doc = fitz.open()
    page = doc.new_page(width=200, height=100)
    page.insert_font(fontname="F1", fontfile=_FONTE)
    page.insert_text((20, 40), "abc", fontname="F1", fontsize=10)
    # Subconjunto como o do Corel: o mapa de letras só tem «abc».
    xref = page.get_fonts()[0][0]
    emb = svc.ler_fonte_embutida(doc, xref)
    pares = "".join(f"<{emb.uni_cid[c]:04X}> <{ord(c):04X}>\n" for c in "abc")
    tu = int(doc.xref_get_key(xref, "ToUnicode")[1].split()[0])
    doc.update_stream(tu, (
        "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
        "1 begincodespacerange <0000> <FFFF> endcodespacerange\n"
        f"3 beginbfchar\n{pares}endbfchar\nendcmap end end\n"
    ).encode())
    base = doc.tobytes()
    doc.close()
    campos = [{**c, "template": c["marcador"], "somente_se_editado": True}
              for c in svc.analisar_pdf(base)["textos"]]
    campos = [svc._normalizar_campo(c, {"abc"}) for c in campos]
    edit = {"1:abc": "Xyzção"}

    monkeypatch.setattr(fontes_svc, "raiz", lambda: tmp_path)
    with pytest.raises(svc.ProvaPdfError, match="Configurações"):
        svc.renderizar(base, campos, {}, textos=edit)

    assert fontes_svc.nome_postscript(open(_FONTE, "rb").read()) == "ArialMT"
    info = fontes_svc.salvar("arial.ttf", open(_FONTE, "rb").read())
    assert info["arquivo"] == "ArialMT.ttf" and [f["nome"] for f in fontes_svc.listar()] == ["ArialMT"]
    saida = svc.renderizar(base, campos, {}, textos=edit)
    assert "Xyzção" in _textos(saida)

    with pytest.raises(fontes_svc.FontesError):
        fontes_svc.salvar("x.ttf", b"nao e fonte")
    with pytest.raises(fontes_svc.FontesError):
        fontes_svc.remover("../config.json")
    fontes_svc.remover("ArialMT.ttf")
    assert fontes_svc.listar() == []
    shutil.rmtree(tmp_path, ignore_errors=True)


def test_apagar_linha_encolhe_a_regiao_do_campo():
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    base = _pdf_base_repeticao()
    campos, _ = campos_editaveis(base)
    for c in campos:
        c.pop("grupo", None)

    def area(textos):
        regioes: list = []
        svc.renderizar(base, campos, {}, textos=textos, regioes=regioes)
        return next(r["area"] for r in regioes if r["marcador"] == "Gabinete 773")

    duas = area({"1:Gabinete 773": "Gabinete 773\nBloco B"})
    uma = area({"1:Gabinete 773": "Gabinete"})
    altura = lambda a: a[3] - a[1]  # noqa: E731
    assert altura(uma) < altura(duas) * 0.7
    assert uma[2] - uma[0] < duas[2] - duas[0]


def test_posicao_absoluta_regiao_informa_ancora_usada():
    """Campo de base movido na prévia: a região diz «base», como o servidor aplica o y_pt.

    Antes ela dizia «topo» e a prévia mandava o y do topo: setas/arraste levavam o
    campo para o lado oposto.
    """
    from services import papelaria_prova_pdf_service as svc

    pdf = _pdf_rodape()
    campos = [_campo_rodape("Linha A")]
    antes: list[dict] = []
    svc.renderizar(pdf, campos, {}, regioes=antes)
    r0 = antes[0]
    assert r0["align_v"] == "base"
    for passo in range(2):
        x0, y0, x1, y1 = r0["area"]
        pw, ph = r0["page_w"], r0["page_h"]
        alvo_y1 = y1 + 10 / ph  # 10 pt para baixo
        x_pt = (x0 + x1) / 2 * pw if r0["align_h"] == "centro" else x0 * pw
        y_pt = alvo_y1 * ph if r0["align_v"] == "base" else (y0 + 10 / ph) * ph
        estilos = {"1:RODAPELINHAUM": {"x_pt": x_pt, "y_pt": y_pt}}
        depois: list[dict] = []
        svc.renderizar(pdf, campos, {}, estilos=estilos, regioes=depois)
        r1 = depois[0]
        assert r1["align_v"] == "base", f"passo {passo}"
        assert r1["area"][3] == pytest.approx(alvo_y1, abs=0.002), f"passo {passo}"
        r0 = r1


def test_repeticao_mover_texto_nao_editado_redesenha_na_posicao():
    """Base da repetição: mover um texto sem editá-lo também vale (antes ficava fixo)."""
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    base = _pdf_base_repeticao()
    campos, _ = campos_editaveis(base)
    for c in campos:
        c.pop("grupo", None)
    for c in campos:
        c["alinhamento"] = "centro"  # detectado; a prévia ainda manda a esquerda/topo da caixa
    estilos = {"1:Anexo III": {"x_pt": 100.0, "y_pt": 90.0}}
    regioes: list[dict] = []
    saida = svc.renderizar(base, campos, {}, exigir_campos=False, textos={}, estilos=estilos, regioes=regioes)
    reg = next(r for r in regioes if r["marcador"] == "Anexo III")
    assert reg["area"][0] * reg["page_w"] == pytest.approx(100.0, abs=0.5)
    assert reg["area"][1] * reg["page_h"] == pytest.approx(90.0, abs=0.5)
    assert (reg["align_h"], reg["align_v"]) == ("esquerda", "topo")
    linhas = dict(_linhas_com_y(saida))
    assert linhas["Anexo III"] > 90 and linhas["Gabinete 773"] == pytest.approx(40, abs=0.5)


def _pdf_linhas(*linhas) -> bytes:
    """Cada linha: lista de (texto, "F1" normal | "F2" negrito)."""
    if not os.path.isfile(_FONTE) or not os.path.isfile(_FONTE_BOLD):
        pytest.skip("fontes Arial/Arial Bold indisponíveis")
    fontes = {"F1": fitz.Font(fontfile=_FONTE), "F2": fitz.Font(fontfile=_FONTE_BOLD)}
    doc = fitz.open()
    page = doc.new_page(width=255.1, height=141.7)
    for nome, arq in (("F1", _FONTE), ("F2", _FONTE_BOLD)):
        if any(f == nome for linha in linhas for _t, f in linha):
            page.insert_font(fontname=nome, fontfile=arq)
    for i, linha in enumerate(linhas):
        x = 20.0
        for texto, f in linha:
            page.insert_text((x, 40 + 20 * i), texto, fontname=f, fontsize=8)
            x += fontes[f].text_length(texto, fontsize=8)
    data = doc.tobytes()
    doc.close()
    return data


def _spans(pdf: bytes) -> list[tuple[str, bool, float]]:
    out = fitz.open(stream=pdf, filetype="pdf")
    try:
        return [
            (sp["text"].replace("\xa0", " ").strip(), "Bold" in sp["font"], round(sp["size"], 1))
            for b in out[0].get_text("dict")["blocks"]
            for ln in b.get("lines", [])
            for sp in ln["spans"]
            if sp["text"].strip()
        ]
    finally:
        out.close()


def _editar_replica(pdf: bytes, textos: dict, estilos: dict):
    from services import papelaria_prova_pdf_service as svc
    from services.papelaria_repeticao_service import campos_editaveis

    campos, _ = campos_editaveis(pdf)
    regioes: list = []
    avisos: list = []
    saida = svc.renderizar(pdf, campos, {}, textos=textos, estilos=estilos, regioes=regioes, avisos=avisos)
    return _spans(saida), {r["marcador"]: r for r in regioes}, avisos, saida


def test_texto_que_nasce_em_negrito_perde_o_negrito_inteiro_ou_em_parte():
    pdf = _pdf_linhas([("Nome Deputado", "F2")], [("Anexo III", "F1")])
    chave, manual = "1:Nome Deputado", {"1:Nome Deputado": {"negrito_manual": True}}

    _s, reg, _a, _p = _editar_replica(pdf, {}, {})
    assert reg["Nome Deputado"]["negrito"] == [[0, 13]] and reg["Nome Deputado"]["fonte_negrito"]
    assert reg["Nome Deputado"]["tamanho_pt"] == pytest.approx(8)
    assert reg["Anexo III"]["negrito"] == [] and not reg["Anexo III"]["fonte_negrito"]

    spans, reg, avisos, _p = _editar_replica(pdf, {chave: "Nome Deputado"}, manual)
    assert ("Nome Deputado", False, 8.0) in spans and reg["Nome Deputado"]["negrito"] == [] and not avisos
    spans, reg, _a, _p = _editar_replica(pdf, {chave: "Nome **Deputado**"}, manual)
    assert ("Nome", False, 8.0) in spans and ("Deputado", True, 8.0) in spans
    assert reg["Nome Deputado"]["negrito"] == [[5, 13]]
    # Edição antiga, sem a escolha do operador: continua como nasceu.
    spans, _r, _a, _p = _editar_replica(pdf, {chave: "Nome Novo"}, {})
    assert ("Nome Novo", True, 8.0) in spans


def test_sem_a_versao_normal_da_fonte_continua_negrito_com_aviso(monkeypatch):
    from services import papelaria_fontes_service as fontes

    monkeypatch.setattr(fontes, "listar", lambda: [])
    pdf = _pdf_linhas([("Nome Deputado", "F2")])
    spans, reg, avisos, _p = _editar_replica(
        pdf, {"1:Nome Deputado": "Nome Deputado"}, {"1:Nome Deputado": {"negrito_manual": True}}
    )
    assert spans == [("Nome Deputado", True, 8.0)]
    assert reg["Nome Deputado"]["negrito"] == [[0, 13]] and "tirar o negrito" in avisos[0]


def test_replica_linha_mista_informa_o_negrito_e_o_mantem_ao_mover():
    pdf = _pdf_linhas([("Gabinete do ", "F1"), ("Nome", "F2"), (" AB/SP", "F1")])
    marcador = "Gabinete do Nome AB/SP"
    _s, reg, _a, _p = _editar_replica(pdf, {}, {})
    assert reg[marcador]["negrito"] == [[12, 16]]
    spans, reg, _a, _p = _editar_replica(pdf, {}, {f"1:{marcador}": {"x_pt": 30.0, "y_pt": 60.0}})
    assert ("Nome", True, 8.0) in spans and reg[marcador]["negrito"] == [[12, 16]]


def test_negrito_parcial_usa_a_fonte_da_biblioteca_ou_simula(monkeypatch, tmp_path):
    from services import papelaria_fontes_service as fontes

    pdf = _pdf_linhas([("Anexo III", "F1")])
    textos = {"1:Anexo III": "Anexo **III**"}
    monkeypatch.setattr(fontes, "raiz", lambda: tmp_path)
    spans, _r, avisos, saida = _editar_replica(pdf, textos, {})
    assert [t for t, _b, _s in spans] and "simulado" in avisos[0]
    doc = fitz.open(stream=saida, filetype="pdf")
    assert b"2 Tr" in b"".join(doc.xref_stream(x) for x in doc[0].get_contents())
    doc.close()

    (tmp_path / "arialbd.ttf").write_bytes(open(_FONTE_BOLD, "rb").read())
    spans, _r, avisos, _p = _editar_replica(pdf, textos, {})
    assert ("Anexo", False, 8.0) in spans and ("III", True, 8.0) in spans and not avisos


@pytest.mark.parametrize(
    "a, b",
    [
        ("StoneSansStd-Medium", "StoneSansStd-Medium-SemiBold"),
        ("StoneSansStd-MediumItalic", "StoneSansStd-SemiboldItalic"),
        ("ArialMT", "Arial-BoldMT"),
        ("TimesNewRomanPSMT", "TimesNewRomanPS-BoldMT"),
        ("SourceSansPro", "SourceSansPro-Semibold"),
    ],
)
def test_familia_da_fonte_ignora_o_estilo(a, b):
    from services import papelaria_prova_pdf_service as svc

    assert svc._familia_fonte(a) == svc._familia_fonte(b)


def test_extra_ao_lado_de_texto_negrito_so_tem_o_negrito_marcado():
    from services.papelaria_campos_extras_service import aplicar_campos_extras, normalizar_campos_extras

    pdf = _pdf_linhas([("Nome Deputado", "F2")], [("Anexo III", "F1")])
    _s, reg, _a, saida = _editar_replica(pdf, {}, {})
    ancora = {**reg["Nome Deputado"], "chave": "0:1:Nome Deputado", "pagina_saida": 0}
    extras = normalizar_campos_extras(
        [{"id": "x1", "tipo": "texto", "ancora_chave": ancora["chave"], "direcao": "abaixo",
          "texto": "Sala 12", "negrito": [[5, 7]]}]
    )
    spans = _spans(aplicar_campos_extras(saida, extras, [ancora], modelo_id=0))
    assert ("Sala", False, 8.0) in spans and ("12", True, 8.0) in spans
