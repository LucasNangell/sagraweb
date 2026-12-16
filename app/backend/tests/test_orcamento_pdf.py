"""PDF do ofício e textos auxiliares do orçamento, sem I/O de OS."""
from __future__ import annotations

import re
import zlib
from datetime import date

import fitz

from services.orcamento_os_service import (
    montar_especificacao,
    montar_especificacao_grupos,
    montar_oficio_preview,
)
from services.orcamento_pdf_service import BRASAO_PATH, build_orcamento_pdf

P26 = {
    "codigo": "p26",
    "categoria": "papel",
    "especificacao": "Papel Couchê fosco 300gr (66x96cm)",
    "ativo": True,
}


def _pdf_streams(pdf: bytes) -> str:
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.+?)\r?\nendstream", pdf, re.S):
        raw = match.group(1)
        try:
            # decompressobj tolera o último byte (\r) que a regex acima remove
            raw = zlib.decompressobj().decompress(raw)
        except zlib.error:
            pass
        chunks.append(raw.decode("latin-1", "replace"))
    return "\n".join(chunks)


def _payload_marcador():
    return {
        "os": {
            "produto": "Marcador",
            "titulo": "Marcador de página — Leonardo da Vinci",
            "papel_os": "Couchê fosco 300g",
        },
        "tiragem": 100,
        "tecnologia": "digital",
        "componentes": [
            {
                "nome": "Marcador",
                "tipo": "UNICO",
                "menor_mm": 55,
                "maior_mm": 200,
                "papel_codigo": "p26",
                "papel_nome_os": "Couchê fosco 300g",
                "cor": True,
                "frente_verso": True,
                "paginas": 2,
                "laminacao": True,
                "laminacao_fv": False,
            }
        ],
    }


def test_montar_especificacao_usa_descricao_nao_codigo():
    payload = _payload_marcador()
    text = montar_especificacao(payload, insumos=[P26])
    assert "55×200 mm" in text
    assert "Couchê fosco 300g" in text
    assert "p26" not in text
    assert "Papel Couchê fosco 300gr" not in text
    assert "laminação fosca somente na frente" in text
    assert "Tiragem: 100" in text


def test_grupos_produto_material_impressao_acabamento():
    grupos = montar_especificacao_grupos(_payload_marcador(), insumos=[P26])
    titulos = [g["titulo"] for g in grupos]
    assert titulos == ["Produto", "Material", "Impressão", "Acabamento"]
    material = next(g for g in grupos if g["titulo"] == "Material")
    papéis = [l for l in material["linhas"] if l["label"].startswith("Papel")]
    assert len(papéis) == 1
    assert papéis[0]["label"] == "Papel"
    assert papéis[0]["valor"] == "Couchê fosco 300g"
    assert "p26" not in papéis[0]["valor"]
    assert not any("OS" in l["label"] for l in material["linhas"])


def test_papel_sem_os_usa_descricao_cadastro():
    payload = _payload_marcador()
    payload["os"]["papel_os"] = ""
    payload["componentes"][0]["papel_nome_os"] = ""
    grupos = montar_especificacao_grupos(payload, insumos=[P26])
    material = next(g for g in grupos if g["titulo"] == "Material")
    papel = next(l for l in material["linhas"] if l["label"] == "Papel")
    assert "Couchê fosco 300gr" in papel["valor"]
    assert "p26" not in papel["valor"]


def test_oficio_preview_usa_os_nao_numero_de_orcamento():
    payload = {
        "os": {
            "solicitante": "Leonardo",
            "titulo": "Marcador",
            "processo": "123",
            "nro_protocolo": 1365,
            "ano_protocolo": 2026,
        },
        "tiragem": 100,
        "componentes": [{"paginas": 2, "menor_mm": 55, "maior_mm": 200}],
    }
    resultado = {
        "tecnologia_escolhida": "digital",
        "escolhido": {"total": 124.9},
        "total": 124.9,
    }
    oficio = montar_oficio_preview(
        payload,
        resultado,
        {
            "validade_dias": 180,
            "prazo_entrega_dias": 7,
            "pdf_clausula_validade": "Este orçamento tem validade de {validade_dias} dias.",
            "pdf_clausula_entrega": "Impressão em equipamento {tecnologia}. Entrega em {prazo_entrega_dias} ({prazo_extenso}) dias úteis.",
            "pdf_signatario": "Diretor Teste",
            "pdf_cargo": "Diretor",
            "pdf_endereco": "Via N3",
            "pdf_telefone": "3216-2701",
        },
    )
    assert oficio["os_numero"] == 1365
    assert oficio["numero"] is None
    assert "180" in oficio["clausula_validade"]
    assert "Digital" in oficio["clausula_entrega"]
    assert oficio["especificacao_grupos"]
    assert oficio["especificacao_grupos"][0]["titulo"] == "Produto"
    assert oficio["data_geracao"] == date.today().isoformat()


def test_pdf_oficio_contem_numero_proprio_e_os():
    pdf = build_orcamento_pdf(
        {
            "numero": 132,
            "ano": 2026,
            "nro_protocolo": 1365,
            "ano_protocolo": 2026,
            "snapshot": {
                "oficio": {
                    "solicitante": "Leonardo",
                    "titulo": "Marcador de página",
                    "processo": "PROC-1",
                    "especificacao": "Publicação no formato 55x200mm.",
                    "especificacao_grupos": [
                        {
                            "titulo": "Produto",
                            "linhas": [
                                {"label": "Publicação", "valor": "Marcador"},
                                {"label": "Formato", "valor": "55×200 mm"},
                            ],
                        },
                        {
                            "titulo": "Material",
                            "linhas": [
                                {
                                    "label": "Papel",
                                    "valor": "Papel Couchê fosco 300gr (66x96cm)",
                                }
                            ],
                        },
                    ],
                    "paginas": 2,
                    "tiragem": 100,
                    "valor_total": 124.9,
                    "clausula_validade": "Este orçamento tem validade de 180 dias.",
                    "clausula_entrega": "Impressão em equipamento Digital. Entrega em 07 (sete) dias úteis.",
                    "signatario": "Jorge Luiz",
                    "cargo": "Diretor",
                    "endereco": "Via N3, Projeção L",
                    "telefone": "3216-2701",
                },
                "entrada": {"os": {"data_entrada": "2026-06-10"}},
            },
        }
    )
    assert pdf.startswith(b"%PDF")
    text = _pdf_streams(pdf)
    assert "132/2026" in text
    assert "1365/2026" in text
    assert "Jorge Luiz" in text
    assert "Couch" in text
    assert "Papel p26" not in text
    assert "Especifica" in text


def test_pdf_snapshot_antigo_sem_grupos_usa_texto():
    pdf = build_orcamento_pdf(
        {
            "numero": 1,
            "ano": 2026,
            "nro_protocolo": 10,
            "ano_protocolo": 2026,
            "snapshot": {
                "oficio": {
                    "solicitante": "A",
                    "titulo": "B",
                    "especificacao": "Publicação no formato 55x200mm.",
                    "valor_total": 10,
                    "clausula_validade": "val",
                    "clausula_entrega": "ent",
                    "signatario": "X",
                    "cargo": "Y",
                    "endereco": "Z",
                    "telefone": "1",
                },
                "entrada": {"os": {"data_entrada": "2026-06-10"}},
            },
        }
    )
    text = _pdf_streams(pdf)
    assert "55x200mm" in text


def _oficio_record(**overrides):
    record = {
        "numero": 132,
        "ano": 2026,
        "nro_protocolo": 1365,
        "ano_protocolo": 2026,
        "criado_em": "2026-08-27",
        "snapshot": {
            "oficio": {
                "solicitante": "Leonardo",
                "titulo": "Marcador de página",
                "processo": "PROC-1",
                "especificacao": "Publicação no formato 55x200mm.",
                "valor_total": 124.9,
                "clausula_validade": "Este orçamento tem validade de 180 dias.",
                "clausula_entrega": "Impressão em equipamento Digital.",
                "signatario": "Jorge Luiz",
                "cargo": "Diretor",
                "endereco": "Via N3, Projeção L",
                "telefone": "3216-2701",
                "data_geracao": "2026-08-27",
            },
            "entrada": {"os": {"data_entrada": "2026-01-12"}},
        },
    }
    record.update(overrides)
    return record


def _pdf_words(pdf: bytes) -> list:
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        return doc[0].get_text("words")
    finally:
        doc.close()


def _first_word(words: list, prefix: str, *, exact: bool = False):
    needle = prefix.casefold()
    for word in words:
        token = word[4].casefold()
        if exact:
            if token == needle:
                return word
        elif token.startswith(needle):
            return word
    raise AssertionError(f"palavra {prefix!r} não encontrada")


def test_pdf_usa_data_de_geracao_nao_data_entrada_os():
    pdf = build_orcamento_pdf(_oficio_record())
    text = _pdf_streams(pdf)
    assert "27 de agosto de 2026" in text
    assert "12 de janeiro de 2026" not in text
    assert "10 de junho de 2026" not in text


def test_pdf_cabecalho_institucional_e_brasao():
    assert BRASAO_PATH.is_file()
    pdf = build_orcamento_pdf(_oficio_record())
    text = _pdf_streams(pdf)
    assert "C" in text and "MARA DOS DEPUTADOS" in text.replace("\n", "")
    doc = fitz.open(stream=pdf, filetype="pdf")
    try:
        images = doc[0].get_images()
        assert images, "PDF deve embutir o brasão"
        page_text = doc[0].get_text()
    finally:
        doc.close()
    assert "CÂMARA DOS DEPUTADOS" in page_text
    assert "Departamento de Apoio Parlamentar" in page_text
    assert "Coordenação Gráfica da Câmara" in page_text
    words = _pdf_words(pdf)
    titulo = next(
        (
            w
            for w in words
            if "RCAMENTO" in w[4].upper().replace("Ç", "C")
        ),
        None,
    )
    assert titulo is not None
    assert titulo[0] > 280, "ORÇAMENTO deve ficar alinhado à direita"


def test_pdf_assinaturas_alinhadas_em_duas_colunas():
    pdf = build_orcamento_pdf(_oficio_record())
    words = _pdf_words(pdf)
    encaminho = _first_word(words, "Encaminho")
    autorizo = _first_word(words, "Autorizo")
    jorge = _first_word(words, "Jorge")
    responsavel = _first_word(words, "Respons")
    diretor = _first_word(words, "Diretor", exact=True)
    assinatura = _first_word(words, "Assinatura")
    assert autorizo[0] > encaminho[0] + 40
    assert jorge[0] > encaminho[0] + 8
    assert responsavel[0] > autorizo[0] + 8
    assert abs(jorge[0] - diretor[0]) < 20
    assert abs(jorge[1] - responsavel[1]) < 5
    assert abs(diretor[1] - assinatura[1]) < 5

