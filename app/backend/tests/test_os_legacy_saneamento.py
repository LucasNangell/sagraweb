"""Saneamento dos campos legados: só resíduos da Web antiga, nada do que o Access gravou."""
from __future__ import annotations

import json
from pathlib import Path

from services.os_especificacao_service import legacy_hash
from services.os_legacy_saneamento import (
    desduplicar_lista,
    desembrulhar_acabamento,
    remover_prefixo_generico,
    sanear_detalhes,
    snapshot_deve_acompanhar,
    tem_blocos_por_componente,
)

CORPUS = Path(__file__).parent / "fixtures" / "legado_detalhes_corpus.json"
LF, CRLF = chr(10), chr(13) + chr(10)


class TestRegras:
    def test_prefixo_arquivo(self):
        assert remover_prefixo_generico("Arquivo: ap 240gr") == "ap 240gr"
        assert remover_prefixo_generico("Genérico: Preto" + CRLF + "obs") == "Preto" + CRLF + "obs"
        assert remover_prefixo_generico("Capa: CF 250g") == "Capa: CF 250g"
        assert remover_prefixo_generico(None) is None

    def test_desembrulha_acabamento(self):
        assert desembrulhar_acabamento("Arquivo:" + LF + "  Dobra manual" + LF + "  Refile") == (
            "Dobra manual" + LF + "Refile")
        assert desembrulhar_acabamento("Arquivo: Refile") == "Refile"

    def test_nao_desembrulha_com_outros_blocos(self):
        memo = "Arquivo:" + LF + "  Refile" + LF + "Capa:" + LF + "  Laminação"
        assert desembrulhar_acabamento(memo) == memo

    def test_desduplica_lista_simples(self):
        memo = "- Refile" + CRLF + "- Grampo" + CRLF + "- refile" + CRLF + "Refile."
        assert desduplicar_lista(memo) == "- Refile" + CRLF + "- Grampo"

    def test_blocos_por_componente_nao_sao_reescritos(self):
        memo = "Capa:" + LF + "  Refile" + LF + "Miolo:" + LF + "  Refile"
        assert tem_blocos_por_componente(memo)
        assert desduplicar_lista(memo) == memo
        novos, _, revisar = sanear_detalhes({"DescAcabamento": memo})
        assert revisar == ["DescAcabamento em blocos por componente"]
        assert novos == {"DescAcabamento": memo.replace(LF, CRLF)}  # só a quebra de linha

    def test_lf_solto_em_todos_os_memos(self):
        novos, motivos, _ = sanear_detalhes({"Observ": "a" + LF + "b", "PapelDescricao": "x" + CRLF + "y"})
        assert novos == {"Observ": "a" + CRLF + "b"}
        assert motivos == ["lf_solto:Observ"]

    def test_combinado(self):
        row = {"PapelDescricao": "Arquivo: ap 240gr", "DescAcabamento": "- Refile" + LF + "- Refile"}
        novos, motivos, _ = sanear_detalhes(row)
        assert novos == {"PapelDescricao": "ap 240gr", "DescAcabamento": "- Refile"}
        assert "acabamento_repetido" in motivos and "prefixo_arquivo:PapelDescricao" in motivos

    def test_snapshot_so_acompanha_se_coerente(self):
        antes = {"PapelLink": "Diversos", "Pags": 10}
        assert snapshot_deve_acompanhar({"hash": legacy_hash(antes)}, antes)
        assert not snapshot_deve_acompanhar({"hash": legacy_hash({"PapelLink": "x"})}, antes)
        assert not snapshot_deve_acompanhar(None, antes)


class TestCorpusAccess:
    def test_texto_gravado_pelo_access_so_ganha_crlf(self):
        """No corpus do Access (sem resíduos da Web) o saneamento não muda conteúdo, só quebras."""
        regs = json.loads(CORPUS.read_text(encoding="utf-8"))["registros"]
        for reg in regs:
            novos, motivos, _ = sanear_detalhes(reg)
            for campo, valor in novos.items():
                antes = reg.get(campo) or ""
                if f"prefixo_arquivo:{campo}" in motivos:
                    continue  # resíduo "Arquivo:" da Web antiga (correção intencional)
                if "acabamento_repetido" in motivos and campo == "DescAcabamento":
                    continue
                assert valor.replace(CRLF, LF) == antes.replace(CRLF, LF).replace(chr(13), LF), (campo, reg)
