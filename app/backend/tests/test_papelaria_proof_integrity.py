from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import fitz
import pikepdf
import pytest

from services import papelaria_proof_integrity as integrity
from services import papelaria_repeticao_service as repeticao

ANO, OS = 2026, 6000
MM = 72 / 25.4


@pytest.fixture
def setup_proof(tmp_path, monkeypatch):
    monkeypatch.setattr(integrity, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_KEYS", json.dumps({"v1": "3f" * 32}))
    monkeypatch.delenv("SAGRA_PAPELARIA_PROOF_ENFORCE", raising=False)
    monkeypatch.delenv("SAGRA_PAPELARIA_PROOF_ACTIVE_KEY", raising=False)
    monkeypatch.setattr(repeticao, "formato_do_produto", lambda *args: ((85, 50), 2, None))
    monkeypatch.setattr("services.proof_papelaria_service._os_produto_e_cores", lambda *args: ("Cartão", "4x4"))
    return tmp_path


def _a4(path, *, verso="Arte do verso"):
    with fitz.open() as doc:
        page = doc.new_page(width=595, height=842)
        for top, face, text in [(120, "Frente", "Arte da frente"), (360, "Verso", verso)]:
            frame = fitz.Rect(150, top, 150 + 85 * MM, top + 50 * MM)
            page.insert_text((150, top - 8), face)
            page.draw_rect(frame, color=(0.15, 0.15, 0.15), width=0.3)
            page.insert_text((170, top + 40), text)
        page.insert_text((60, 780), "Prova SEFOC carimbo")
        doc.save(path)


def _approve_path(path, monkeypatch, *, os_id=OS, proof_id=42):
    monkeypatch.setattr("services.proof_files_service.resolve_proof_pdf_path", lambda *args: str(path))
    capture = integrity.capture(ANO, os_id, "prova.pdf")
    row = {"ID": proof_id, "Versao": "3", "Aprovado": None, "IntegridadePapelaria": capture}
    approved = integrity.approve(row, ANO, os_id)
    row.update(Aprovado=1, IntegridadePapelaria=json.dumps(approved))
    return row


def test_a4_proof_is_pinned_and_compares_the_extracted_faces(setup_proof, monkeypatch):
    proof = setup_proof / "original.pdf"
    _a4(proof)
    original = proof.read_bytes()
    approved = _approve_path(proof, monkeypatch)
    monkeypatch.setattr(integrity.db, "execute_query", lambda *args: [approved])
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_ENFORCE", "a4:direta")

    base = setup_proof / "BaseSefoc.pdf"
    base.write_bytes(repeticao.montar_base(original, (85, 50), 2)[0])
    assert integrity.check_direct(ANO, OS, str(base), relevo=False) == [(ANO, OS, 42)]

    _a4(proof, verso="Telefone alterado no verso")
    assert Path(integrity.archived_proof(approved, ANO, OS)).read_bytes() == original
    base.write_bytes(repeticao.montar_base(proof.read_bytes(), (85, 50), 2)[0])
    with pytest.raises(integrity.IntegrityError, match="face 2"):
        integrity.check_direct(ANO, OS, str(base), relevo=False)
    monkeypatch.delenv("SAGRA_PAPELARIA_PROOF_ENFORCE")
    assert integrity.check_direct(ANO, OS, str(base), relevo=False) == []


def test_same_filename_with_new_bytes_requires_a_new_token(setup_proof, monkeypatch):
    proof = setup_proof / "prova.pdf"
    _a4(proof)
    monkeypatch.setattr("services.proof_files_service.resolve_proof_pdf_path", lambda *args: str(proof))
    previous = integrity.capture(ANO, OS, "prova.pdf")
    row = {"ID": 42, "Token": "anterior", "Versao": "3", "ArquivoProva": "prova.pdf",
           "IntegridadePapelaria": json.dumps(previous)}
    calls = []

    def fetch():
        return row if "FROM tabProofTokens" in calls[-1][0] else {"NroProtocolo": OS}

    cursor = SimpleNamespace(execute=lambda sql, params: calls.append((sql, params)), fetchone=fetch)
    monkeypatch.setattr(integrity.db, "execute_transaction", lambda ops: [ops[0](cursor)])
    assert integrity.issue_token(ANO, OS, "3", "prova.pdf", "novo", None) == "anterior"
    _a4(proof, verso="Outro verso")
    assert integrity.issue_token(ANO, OS, "3", "prova.pdf", "novo", None) == "novo"
    assert "SET DataExpiracao = NOW()" in calls[-2][0]
    assert "INSERT INTO tabProofTokens" in calls[-1][0]
    assert json.loads(calls[-1][1][-1])["sha256"] != previous["sha256"]


def test_relevo_accepts_existing_guide_removal_but_rejects_changed_ink(setup_proof, monkeypatch):
    from services.papelaria_relevo_pdf_service import arte_sem_guias

    proof = setup_proof / "relevo.pdf"

    def write(path, ink):
        with pikepdf.new() as pdf:
            page = pdf.add_blank_page(page_size=(85 * MM, 50 * MM))
            page.Contents = pdf.make_stream(
                ink + b" k 20 30 40 25 re f .38 .99 .73 .02 K 2 w 10 40 m 90 40 l S"
            )
            pdf.save(path)

    write(proof, b"0 0 0 .8")
    monkeypatch.setattr("services.proof_papelaria_service._os_produto_e_cores", lambda *args: ("Cartão", "Relevo Seco"))
    approved = _approve_path(proof, monkeypatch)
    monkeypatch.setattr(integrity.db, "execute_query", lambda *args: [approved])
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_ENFORCE", "produto:direta")
    assert integrity.check_direct(ANO, OS, arte_sem_guias(str(proof)), relevo=True) == [(ANO, OS, 42)]
    write(proof, b"0 0 0 .9")
    with pytest.raises(integrity.IntegrityError, match="face 1"):
        integrity.check_direct(ANO, OS, arte_sem_guias(str(proof)), relevo=True)


def test_unsigned_scope_and_new_unsealed_revision_cannot_fall_back(setup_proof, monkeypatch):
    proof = setup_proof / "original.pdf"
    _a4(proof)
    approved = _approve_path(proof, monkeypatch)
    payload = json.loads(approved["IntegridadePapelaria"])
    payload["formato"] = "produto"
    approved["IntegridadePapelaria"] = json.dumps(payload)
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_ENFORCE", "a4:direta")
    monkeypatch.setattr(integrity.db, "execute_query", lambda *args: [approved])
    with pytest.raises(integrity.IntegrityError, match="selo"):
        integrity.check_direct(ANO, OS, str(proof), relevo=False)

    unsealed = {"ID": 43, "Versao": "4", "Aprovado": 1, "IntegridadePapelaria": None}
    monkeypatch.setattr(
        integrity.db, "execute_query",
        lambda sql, params: [unsealed] if "ORDER BY ID" in sql else [{"ID": 42}],
    )
    with pytest.raises(integrity.IntegrityError, match="integridade"):
        integrity.check_direct(ANO, OS, str(proof), relevo=False)


def test_publish_rechecks_under_lock_before_running_the_action(monkeypatch):
    executed = []
    cursor = SimpleNamespace(execute=lambda sql, args: executed.append(sql), fetchone=lambda: {"ID": 43, "Aprovado": 1})
    monkeypatch.setattr(integrity.db, "execute_transaction", lambda ops: [ops[0](cursor)])
    with pytest.raises(integrity.IntegrityError, match="revisão mudou"):
        integrity.publish([(ANO, OS, 42)], lambda: executed.append("publicou"))
    assert len(executed) == 2
    assert all("FOR UPDATE" in sql for sql in executed)


def test_publish_catches_first_protected_revision_created_after_initial_check(monkeypatch):
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_ENFORCE", "a4:direta")
    executed = []
    current = {"ID": 43, "Aprovado": None, "IntegridadePapelaria": {"schema": 1, "sha256": "f" * 64}}
    cursor = SimpleNamespace(execute=lambda sql, args: executed.append(sql), fetchone=lambda: current)
    monkeypatch.setattr(integrity.db, "execute_transaction", lambda ops: [ops[0](cursor)])
    with pytest.raises(integrity.IntegrityError, match="revisão mudou"):
        integrity.publish([], lambda: executed.append("publicou"), pipeline="direta", orders=((ANO, OS),))
    assert len(executed) == 2


def test_lote_validates_each_approved_slot(setup_proof, monkeypatch):
    from services import papelaria_imposicao_arte_pdf as arte

    lote = []
    approvals = {}
    for nro in (OS, OS + 1):
        prova = setup_proof / f"prova-{nro}.pdf"
        pre = setup_proof / f"pre-{nro}.pdf"
        with fitz.open() as doc:
            page = doc.new_page(width=85 * MM, height=50 * MM)
            page.insert_text((20, 45), f"Arte da OS {nro}")
            doc.save(prova)
        approvals[nro] = _approve_path(prova, monkeypatch, os_id=nro, proof_id=nro)
        arte.gerar_pre_impresso_de_pdf(str(prova), str(pre))
        lote.append({"ano": ANO, "nro": nro, "pre_pdf_path": str(pre)})

    dados = {"juntada_lote": lote}
    gang = str(setup_proof / "gang.pdf")
    arte.montar_pdf_combinado(dados, gang)
    monkeypatch.setattr(integrity.db, "execute_query", lambda sql, params: [approvals[params[1]]])
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_ENFORCE", "produto:pre_impresso")
    assert integrity.check_gang(dados, gang) == [(ANO, OS, OS), (ANO, OS + 1, OS + 1)]

    arte.montar_pdf_combinado({"juntada_lote": list(reversed(lote))}, gang)
    with pytest.raises(integrity.IntegrityError, match="slot 1"):
        integrity.check_gang(dados, gang)


def test_jdf_uses_the_verified_copy_and_recuses_divergence(setup_proof, monkeypatch):
    from services import papelaria_jobs_service as jobs

    proof = setup_proof / "prova.pdf"
    _a4(proof)
    approved = _approve_path(proof, monkeypatch)
    monkeypatch.setattr(integrity.db, "execute_query", lambda *args: [approved])
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_ENFORCE", "a4:direta")
    destination = setup_proof / "apogee"
    destination.mkdir()
    monkeypatch.setenv("SAGRA_PAPELARIA_PROOF_APOGEE_DIR", str(destination))
    published = []
    monkeypatch.setattr(jobs, "_write_imposicao_jdf_artifacts", lambda **kwargs: published.append(kwargs))

    base = setup_proof / "BaseSefoc.pdf"
    base.write_bytes(repeticao.montar_base(proof.read_bytes(), (85, 50), 2)[0])
    jobs._build_imposicao_jdf_artifacts(ano=ANO, nro=OS, base_pdf_path=str(base))
    staged = Path(published[0]["base_pdf_path"])
    assert staged.is_relative_to(destination)
    assert staged.name == base.name
    assert staged.read_bytes() == base.read_bytes()
    assert published[0]["integrity_checks"] == [(ANO, OS, 42)]

    base.write_bytes(proof.read_bytes())
    with pytest.raises(integrity.IntegrityError, match="face 1"):
        jobs._build_imposicao_jdf_artifacts(ano=ANO, nro=OS, base_pdf_path=str(base))
    assert len(published) == 1
