"""CorelDRAW mantido aberto entre trabalhos (keep-warm) — regras, sem COM."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import corel_generator as cg  # noqa: E402


class _Docs:
    def __init__(self, n=0):
        self.Count = n


class _FakeCorel:
    def __init__(self):
        self.Visible = False
        self.Documents = _Docs(0)
        self.quit_chamado = False

    def Quit(self):
        self.quit_chamado = True


@pytest.fixture
def sessao(monkeypatch):
    fake = _FakeCorel()
    monkeypatch.setattr(cg, "_ensure_com_in_current_thread", lambda: None)
    monkeypatch.setattr(cg, "dispatch_corel_application", lambda: fake)
    monkeypatch.setattr(cg, "_ping_corel_application", lambda c: True)
    nova = cg._CorelSession()
    monkeypatch.setattr(cg, "_corel_session", nova)
    cg.configurar_keep_warm(90)
    yield nova, fake
    cg.configurar_keep_warm(0)


def test_apos_trabalho_fica_aberto_e_reaproveita(sessao):
    s, fake = sessao
    assert s.get_application(False) is fake
    logs: list[str] = []
    cg._release_corel_after_job(logs, completed=True)
    assert s.possui_instancia() and not fake.quit_chamado
    assert "mantido aberto" in logs[0]
    cg.finalizar_trabalho_corel()  # fim do job no loop não fecha
    assert not fake.quit_chamado
    assert s.get_application(False) is fake  # próximo trabalho reaproveita
    assert s.segundos_ocioso() is None  # em uso de novo


def test_falha_ou_keep_warm_zero_fecha(sessao):
    s, fake = sessao
    s.get_application(False)
    cg._release_corel_after_job([], completed=False)
    assert fake.quit_chamado and not s.possui_instancia()

    fake.quit_chamado = False
    cg.configurar_keep_warm(0)
    s.get_application(False)
    cg._release_corel_after_job([], completed=True)
    assert fake.quit_chamado


def test_ocioso_fecha_depois_do_tempo(sessao, monkeypatch):
    s, fake = sessao
    s.get_application(False)
    s.marcar_ocioso()
    assert cg._verificar_corel_ocioso_impl() == "aberto"
    cg.configurar_keep_warm(1)
    monkeypatch.setattr(cg.time, "monotonic", lambda: 10**9)
    assert cg._verificar_corel_ocioso_impl() == "fechado"
    assert fake.quit_chamado


@pytest.mark.parametrize("tomar", ["visivel", "documento"])
def test_designer_pega_o_corel_worker_solta_sem_fechar(sessao, tomar):
    s, fake = sessao
    s.get_application(False)
    s.marcar_ocioso()
    if tomar == "visivel":
        fake.Visible = True
    else:
        fake.Documents = _Docs(1)
    assert cg._verificar_corel_ocioso_impl() == "tomado"
    assert not fake.quit_chamado
    assert not s.possui_instancia()


def test_job_nao_usa_corel_tomado(sessao):
    s, fake = sessao
    s.get_application(False)
    s.marcar_ocioso()
    fake.Documents = _Docs(2)
    with pytest.raises(cg.CorelTomadoPeloUsuarioError):
        s.get_application(False)
    assert not fake.quit_chamado and not s.possui_instancia()


def test_encerrar_forcado_nao_mata_corel_tomado(sessao, monkeypatch):
    s, fake = sessao
    s.get_application(False)
    s.marcar_ocioso()
    fake.Visible = True
    chamados = []
    monkeypatch.setattr(cg.subprocess, "run", lambda *a, **k: chamados.append(a))
    cg.encerrar_corel_forcadamente(matar_processo=True)
    assert chamados == []  # taskkill não roda
    assert not fake.quit_chamado


def test_corel_do_worker_nao_conta_como_externo(sessao, monkeypatch):
    s, _fake = sessao
    monkeypatch.setattr(cg, "corel_processo_em_execucao", lambda: True)
    assert cg.corel_em_uso_externamente() is True
    s.get_application(False)
    assert cg.corel_em_uso_externamente() is False


def test_thread_unica_do_corel():
    import threading

    t = cg._CorelThread()
    ids = {t.executar(threading.get_ident, timeout=5) for _ in range(3)}
    assert len(ids) == 1 and threading.get_ident() not in ids
    assert t.executar(t.na_thread, timeout=5) is True
    assert t.na_thread() is False
    t.reiniciar()
    assert t.executar(threading.get_ident, timeout=5) not in ids
