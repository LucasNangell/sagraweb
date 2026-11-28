"""Chave de terminal de painel — emissão, pedido/aprovação, migração de IP e clonagem."""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import Any, Optional

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from routers import painel_terminal_routes
from security.painel_access import allow_painel_anonymous_api
from security.session_auth import SESSION_COOKIE_NAME, SessionData, create_session_token
from services import painel_terminal_service as svc

NOW = datetime(2026, 11, 28, 10, 0, 0)


class FakeRepo:
    def __init__(self) -> None:
        self.keys: dict[int, dict] = {}
        self.pedidos: dict[int, dict] = {}
        self.events: list[dict] = []
        self.ip_rows: dict[int, dict] = {}
        self._seq = 0

    def _id(self) -> int:
        self._seq += 1
        return self._seq

    # helpers de teste
    def add_ip_row(self, ip: str, *, painel: bool = True, ativo: bool = True, tablet: bool = False) -> int:
        row_id = self._id()
        self.ip_rows[row_id] = {
            "id": row_id, "ip": ip, "ativo": 1 if ativo else 0, "descricao": f"PC {ip}",
            "sb_dashboard_setor": 1 if painel else 0, "sb_dashboard_global": 0,
            "sb_dashboard_tablet": 1 if tablet else 0, "painel_setores": None,
        }
        return row_id

    def event_types(self) -> list[str]:
        return [e["tipo"] for e in self.events]

    # chaves
    def find_key_by_hash(self, key_hash: str) -> Optional[dict]:
        return next((dict(k) for k in self.keys.values() if k["KeyHash"] == key_hash), None)

    def find_key_by_prev_hash(self, key_hash: str) -> Optional[dict]:
        return next((dict(k) for k in self.keys.values() if k.get("PrevKeyHash") == key_hash), None)

    def insert_key(self, **v: Any) -> int:
        key_id = self._id()
        self.keys[key_id] = {
            "Id": key_id, "ClientId": v["client_id"], "KeyHash": v["key_hash"],
            "PrevKeyHash": None, "RotatedAt": None, "IpPermissionId": v["ip_permission_id"],
            "IpAtual": v["ip"], "UserAgent": v["user_agent"], "Origem": v["origem"],
            "AprovadoPor": v.get("aprovado_por") or "", "Status": "ativa", "Motivo": "",
            "CriadaEm": v["now"], "UltimoUsoEm": v["now"],
        }
        return key_id

    def touch_key(self, key_id: int, ip: str, now: datetime) -> None:
        self.keys[key_id].update(UltimoUsoEm=now, IpAtual=ip)

    def rotate_key(self, key_id: int, new_hash: str, old_hash: str, ip: str, now: datetime) -> None:
        self.keys[key_id].update(KeyHash=new_hash, PrevKeyHash=old_hash, RotatedAt=now,
                                 UltimoUsoEm=now, IpAtual=ip)

    def revoke_key(self, key_id: int, motivo: str, now: datetime) -> None:
        if key_id in self.keys and self.keys[key_id]["Status"] == "ativa":
            self.keys[key_id].update(Status="revogada", Motivo=motivo)

    def count_active_keys_for_row(self, ip_permission_id: int) -> int:
        return sum(1 for k in self.keys.values()
                   if k["IpPermissionId"] == ip_permission_id and k["Status"] == "ativa")

    def count_events(self, key_id: int, tipo: str, since: datetime) -> int:
        return sum(1 for e in self.events
                   if e.get("chave_id") == key_id and e["tipo"] == tipo and e["at"] >= since)

    def add_event(self, **v: Any) -> None:
        self.events.append({**v, "at": self._now})

    _now = NOW

    # ip_permissions
    def get_ip_row(self, row_id: int) -> Optional[dict]:
        row = self.ip_rows.get(row_id)
        return dict(row) if row else None

    def find_ip_row_exact(self, ip: str) -> Optional[dict]:
        return next((dict(r) for r in self.ip_rows.values() if r["ip"] == ip), None)

    def update_ip_row_ip(self, row_id: int, new_ip: str) -> None:
        self.ip_rows[row_id]["ip"] = new_ip

    def create_painel_ip_row(self, ip: str, descricao: str, liberar_tablet: bool) -> int:
        return self.add_ip_row(ip, tablet=liberar_tablet)

    # pedidos
    def find_pedido_by_hash(self, pedido_hash: str) -> Optional[dict]:
        return next((dict(p) for p in self.pedidos.values() if p["PedidoHash"] == pedido_hash), None)

    def get_pedido(self, pedido_id: int) -> Optional[dict]:
        p = self.pedidos.get(pedido_id)
        return dict(p) if p else None

    def insert_pedido(self, **v: Any) -> int:
        pedido_id = self._id()
        self.pedidos[pedido_id] = {
            "Id": pedido_id, "ClientId": v["client_id"], "PedidoHash": v["pedido_hash"],
            "Codigo": v["codigo"], "Ip": v["ip"], "UserAgent": v["user_agent"],
            "Status": "pendente", "IpPermissionId": None, "ChaveId": None,
            "AprovadoPor": "", "CriadoEm": v["now"], "ExpiraEm": v["expira_em"],
        }
        return pedido_id

    def count_pending_for_ip(self, ip: str, now: datetime) -> int:
        return sum(1 for p in self.pedidos.values()
                   if p["Ip"] == ip and p["Status"] == "pendente" and p["ExpiraEm"] >= now)

    def count_pending_total(self, now: datetime) -> int:
        return sum(1 for p in self.pedidos.values()
                   if p["Status"] == "pendente" and p["ExpiraEm"] >= now)

    def update_pedido(self, pedido_id: int, **v: Any) -> None:
        mapping = {"status": "Status", "ip_permission_id": "IpPermissionId",
                   "chave_id": "ChaveId", "aprovado_por": "AprovadoPor"}
        for key, value in v.items():
            self.pedidos[pedido_id][mapping[key]] = value

    def list_pending(self, now: datetime) -> list[dict]:
        return [dict(p) for p in self.pedidos.values()
                if p["Status"] == "pendente" and p["ExpiraEm"] >= now]

    def list_active_keys(self) -> list[dict]:
        return [dict(k) for k in self.keys.values() if k["Status"] == "ativa"]

    def list_recent_events(self, limit: int) -> list[dict]:
        return [{"Id": i, "Tipo": e["tipo"]} for i, e in enumerate(self.events[-limit:], 1)]


def run(repo: FakeRepo, *, ip: str, key: Optional[str] = None, pedido: Optional[str] = None,
        now: datetime = NOW, auto: bool = True, client_id: str = "client-0001") -> svc.TerminalResult:
    repo._now = now
    return svc.ensure_terminal(
        client_id=client_id, ip=ip, user_agent="Chrome", key_secret=key,
        pedido_secret=pedido, repo=repo, now=now, auto_emissao=auto,
    )


# ---------------------------------------------------------------------------
# Emissão
# ---------------------------------------------------------------------------

def test_ip_cadastrado_com_painel_recebe_chave_automatica():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50")
    result = run(repo, ip="10.1.1.50")
    assert result.status == "ativa"
    assert result.set_key
    stored = next(iter(repo.keys.values()))
    assert stored["KeyHash"] == svc.hash_secret(result.set_key)
    assert result.set_key not in str(stored)  # segredo nunca vai para o banco
    assert stored["Origem"] == "auto_ip"


def test_auto_emissao_desligada_abre_pedido_mesmo_com_ip_cadastrado():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50")
    result = run(repo, ip="10.1.1.50", auto=False)
    assert result.status == "pendente"
    assert result.set_pedido and result.codigo
    assert not repo.keys


def test_ip_cadastrado_sem_permissao_de_painel_vai_para_pedido():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50", painel=False)
    assert run(repo, ip="10.1.1.50").status == "pendente"


def test_ip_cadastrado_inativo_vai_para_pedido():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50", ativo=False)
    assert run(repo, ip="10.1.1.50").status == "pendente"


def test_limite_de_chaves_automaticas_por_ip():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50")
    assert run(repo, ip="10.1.1.50", client_id="client-a001").set_key
    assert run(repo, ip="10.1.1.50", client_id="client-a002").set_key
    third = run(repo, ip="10.1.1.50", client_id="client-a003")
    assert third.status == "pendente"


def test_chave_valida_no_mesmo_ip_so_renova_uso():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50")
    key = run(repo, ip="10.1.1.50").set_key
    later = NOW + timedelta(days=10)
    result = run(repo, ip="10.1.1.50", key=key, now=later)
    assert result.status == "ativa"
    assert result.set_key is None and not result.clear_key
    assert next(iter(repo.keys.values()))["UltimoUsoEm"] == later


def test_chave_desconhecida_e_limpa_e_segue_o_fluxo():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50")
    result = run(repo, ip="10.1.1.50", key="inventada")
    assert result.status == "ativa"
    assert result.set_key  # emissão automática nova


def test_chave_parada_ha_mais_de_90_dias_expira():
    repo = FakeRepo()
    repo.add_ip_row("10.1.1.50")
    key = run(repo, ip="10.1.1.50").set_key
    result = run(repo, ip="10.1.1.50", key=key, now=NOW + timedelta(days=91), auto=False)
    assert result.status == "pendente"
    assert result.clear_key
    assert "expirada" in repo.event_types()


def test_cadastro_de_ip_removido_revoga_a_chave():
    repo = FakeRepo()
    row_id = repo.add_ip_row("10.1.1.50")
    key = run(repo, ip="10.1.1.50").set_key
    del repo.ip_rows[row_id]
    result = run(repo, ip="10.1.1.50", key=key)
    assert result.status == "pendente"
    assert next(iter(repo.keys.values()))["Status"] == "revogada"


# ---------------------------------------------------------------------------
# Pedido e aprovação
# ---------------------------------------------------------------------------

def test_pedido_so_entrega_chave_para_quem_tem_o_cookie_do_pedido():
    repo = FakeRepo()
    pending = run(repo, ip="10.9.9.9")
    assert pending.status == "pendente"
    pedido_id = next(iter(repo.pedidos))
    svc.approve_pedido(pedido_id, codigo=pending.codigo, admin_ponto="918713", repo=repo, now=NOW)

    # Outro navegador, mesmo IP e mesmo clientId, sem o cookie do pedido: não recebe.
    other = run(repo, ip="10.9.9.9", auto=False)
    assert other.status == "pendente"
    assert other.set_key is None

    delivered = run(repo, ip="10.9.9.9", pedido=pending.set_pedido)
    assert delivered.status == "ativa"
    assert delivered.set_key and delivered.clear_pedido
    assert repo.pedidos[pedido_id]["Status"] == "entregue"


def test_aprovacao_cria_cadastro_minimo_quando_ip_nao_existe():
    repo = FakeRepo()
    pending = run(repo, ip="10.9.9.9")
    pedido_id = next(iter(repo.pedidos))
    out = svc.approve_pedido(pedido_id, codigo=pending.codigo, admin_ponto="918713",
                             descricao="TV Acabamento", repo=repo, now=NOW)
    assert out["cadastroCriado"] is True
    row = repo.find_ip_row_exact("10.9.9.9")
    assert row["sb_dashboard_setor"] == 1 and row["sb_dashboard_tablet"] == 0


def test_aprovacao_vincula_cadastro_existente_sem_alterar_permissoes():
    repo = FakeRepo()
    row_id = repo.add_ip_row("10.1.1.50")
    pending = run(repo, ip="10.1.1.50", auto=False)
    pedido_id = next(iter(repo.pedidos))
    out = svc.approve_pedido(pedido_id, codigo=pending.codigo, admin_ponto="918713",
                             liberar_tablet=True, repo=repo, now=NOW)
    assert out == {"pedidoId": pedido_id, "ipPermissionId": row_id, "cadastroCriado": False}
    assert repo.ip_rows[row_id]["sb_dashboard_tablet"] == 0


def test_aprovacao_exige_o_codigo_exibido_no_terminal():
    repo = FakeRepo()
    run(repo, ip="10.9.9.9")
    pedido_id = next(iter(repo.pedidos))
    with pytest.raises(svc.TerminalAdminError):
        svc.approve_pedido(pedido_id, codigo="AAA-AAA", admin_ponto="918713", repo=repo, now=NOW)


def test_codigo_aceita_minusculas_e_sem_traco():
    repo = FakeRepo()
    pending = run(repo, ip="10.9.9.9")
    pedido_id = next(iter(repo.pedidos))
    codigo = pending.codigo.replace("-", "").lower()
    svc.approve_pedido(pedido_id, codigo=codigo, admin_ponto="918713", repo=repo, now=NOW)
    assert repo.pedidos[pedido_id]["Status"] == "aprovado"


def test_pedido_expirado_nao_pode_ser_aprovado_e_e_refeito():
    repo = FakeRepo()
    pending = run(repo, ip="10.9.9.9")
    pedido_id = next(iter(repo.pedidos))
    later = NOW + timedelta(hours=25)
    with pytest.raises(svc.TerminalAdminError):
        svc.approve_pedido(pedido_id, codigo=pending.codigo, admin_ponto="1", repo=repo, now=later)
    again = run(repo, ip="10.9.9.9", pedido=pending.set_pedido, now=later)
    assert again.status == "pendente"
    assert again.codigo != pending.codigo or again.set_pedido != pending.set_pedido
    assert repo.pedidos[pedido_id]["Status"] == "expirado"


def test_pedido_rejeitado_avisa_o_terminal():
    repo = FakeRepo()
    pending = run(repo, ip="10.9.9.9")
    pedido_id = next(iter(repo.pedidos))
    svc.reject_pedido(pedido_id, admin_ponto="918713", repo=repo)
    result = run(repo, ip="10.9.9.9", pedido=pending.set_pedido)
    assert result.status == "negada" and result.motivo == "rejeitado"
    assert result.clear_pedido


def test_limite_de_pedidos_pendentes_por_ip():
    repo = FakeRepo()
    for i in range(svc.MAX_PENDING_PER_IP):
        assert run(repo, ip="10.9.9.9", client_id=f"client-p{i:03d}").status == "pendente"
    blocked = run(repo, ip="10.9.9.9", client_id="client-pxxx")
    assert blocked.status == "negada" and blocked.motivo == "limite_pedidos"


def test_mesmo_pedido_nao_gera_novo_codigo_a_cada_consulta():
    repo = FakeRepo()
    pending = run(repo, ip="10.9.9.9")
    again = run(repo, ip="10.9.9.9", pedido=pending.set_pedido)
    assert again.status == "pendente" and again.codigo == pending.codigo
    assert again.set_pedido is None
    assert len(repo.pedidos) == 1


# ---------------------------------------------------------------------------
# Migração de IP
# ---------------------------------------------------------------------------

def _terminal(repo: FakeRepo, ip: str = "10.1.1.50") -> tuple[int, str]:
    row_id = repo.add_ip_row(ip)
    key = run(repo, ip=ip).set_key
    return row_id, key


def test_ip_novo_livre_migra_cadastro_e_troca_a_chave():
    repo = FakeRepo()
    row_id, key = _terminal(repo)
    result = run(repo, ip="10.1.1.77", key=key)
    assert result.status == "ativa"
    assert result.ip_migrado == ("10.1.1.50", "10.1.1.77")
    assert result.set_key and result.set_key != key
    assert repo.ip_rows[row_id]["ip"] == "10.1.1.77"
    assert repo.find_ip_row_exact("10.1.1.50") is None  # IP antigo perde o acesso
    assert set(result.invalidate_ips) == {"10.1.1.50", "10.1.1.77"}
    # A chave nova funciona no IP novo.
    assert run(repo, ip="10.1.1.77", key=result.set_key).status == "ativa"


def test_ip_novo_de_outro_cadastro_nao_sobrescreve():
    repo = FakeRepo()
    row_id, key = _terminal(repo)
    repo.add_ip_row("10.1.1.77")
    result = run(repo, ip="10.1.1.77", key=key)
    assert result.status == "ativa" and result.aviso == "conflito_ip"
    assert result.set_key is None
    assert repo.ip_rows[row_id]["ip"] == "10.1.1.50"
    assert "conflito_ip" in repo.event_types()


def test_ip_externo_nao_migra():
    repo = FakeRepo()
    row_id, key = _terminal(repo)
    result = run(repo, ip="200.10.20.30", key=key)
    assert result.aviso == "ip_externo"
    assert repo.ip_rows[row_id]["ip"] == "10.1.1.50"


def test_cadastro_por_faixa_nao_migra():
    repo = FakeRepo()
    row_id = repo.add_ip_row("10.1.1.%")
    key_id = repo.insert_key(client_id="client-0001", key_hash=svc.hash_secret("k"),
                             ip_permission_id=row_id, ip="10.1.1.5", user_agent="",
                             origem="aprovacao", now=NOW)
    result = run(repo, ip="10.2.2.2", key="k")
    assert result.aviso == "ip_padrao_nao_migra" and result.key_id == key_id
    assert repo.ip_rows[row_id]["ip"] == "10.1.1.%"


def test_limite_de_trocas_de_ip_em_24h():
    repo = FakeRepo()
    row_id, key = _terminal(repo)
    for i in range(svc.MAX_MIGRATIONS_24H):
        result = run(repo, ip=f"10.1.2.{i + 1}", key=key, now=NOW + timedelta(minutes=10 * (i + 1)))
        assert result.ip_migrado
        key = result.set_key
    blocked = run(repo, ip="10.1.3.1", key=key, now=NOW + timedelta(hours=1))
    assert blocked.aviso == "limite_migracoes"
    assert repo.ip_rows[row_id]["ip"] == f"10.1.2.{svc.MAX_MIGRATIONS_24H}"


def test_chave_antiga_reapresentada_depois_da_troca_e_tratada_como_clone():
    repo = FakeRepo()
    _row_id, key = _terminal(repo)
    run(repo, ip="10.1.1.77", key=key)
    result = run(repo, ip="10.1.1.99", key=key, now=NOW + timedelta(minutes=10))
    assert result.status == "revogada" and result.motivo == "clone_detectado"
    assert result.clear_key
    assert next(iter(repo.keys.values()))["Status"] == "revogada"


def test_corrida_da_mesma_aba_durante_a_troca_nao_revoga():
    repo = FakeRepo()
    _row_id, key = _terminal(repo)
    run(repo, ip="10.1.1.77", key=key)
    result = run(repo, ip="10.1.1.77", key=key, now=NOW + timedelta(seconds=5))
    assert result.status == "ativa" and result.set_key is None
    assert next(iter(repo.keys.values()))["Status"] == "ativa"


def test_chave_revogada_pelo_admin_nao_e_aceita():
    repo = FakeRepo()
    _row_id, key = _terminal(repo)
    key_id = next(iter(repo.keys))
    svc.revoke_terminal(key_id, admin_ponto="918713", repo=repo, now=NOW)
    result = run(repo, ip="10.1.1.50", key=key, auto=False)
    assert result.status == "pendente" and result.clear_key


# ---------------------------------------------------------------------------
# Utilidades, middleware e rotas
# ---------------------------------------------------------------------------

def test_redes_internas_configuraveis(monkeypatch):
    assert svc.is_internal_ip("10.120.2.11")
    assert not svc.is_internal_ip("8.8.8.8")
    assert not svc.is_internal_ip("lixo")
    monkeypatch.setenv(svc.REDES_INTERNAS_ENV, "172.30.0.0/16")
    assert svc.is_internal_ip("172.30.4.5")
    assert not svc.is_internal_ip("10.1.1.1")


def test_auto_emissao_desligada_por_padrao(monkeypatch):
    monkeypatch.delenv(svc.AUTO_EMISSAO_ENV, raising=False)
    assert svc.auto_emissao_enabled() is False
    monkeypatch.setenv(svc.AUTO_EMISSAO_ENV, "true")
    assert svc.auto_emissao_enabled() is True


def test_codigo_sem_caracteres_ambiguos():
    for _ in range(50):
        codigo = svc.new_codigo()
        assert len(codigo) == 7 and codigo[3] == "-"
        assert not set(codigo) & set("01OIL")


def test_middleware_libera_so_a_rota_publica_da_chave_sem_cadastro():
    no_perms = lambda _ip: None  # noqa: E731
    assert allow_painel_anonymous_api(
        "/api/painel-terminal/chave", "POST", client_ip="10.9.9.9", get_client_permissions=no_perms
    )
    assert allow_painel_anonymous_api(
        "/sagra/api/painel-terminal/chave", "POST", client_ip="10.9.9.9", get_client_permissions=no_perms
    )
    assert not allow_painel_anonymous_api(
        "/api/painel-terminal/chave", "GET", client_ip="10.9.9.9", get_client_permissions=no_perms
    )
    assert not allow_painel_anonymous_api(
        "/api/admin/painel/terminais", "GET", client_ip="10.9.9.9", get_client_permissions=no_perms
    )
    assert not allow_painel_anonymous_api(
        "/api/os/2026/1/history", "POST", client_ip="10.9.9.9", get_client_permissions=no_perms
    )


def _client() -> TestClient:
    app = FastAPI()
    app.include_router(painel_terminal_routes.router)
    return TestClient(app)


def _admin_cookies(ponto: int = 918713) -> dict[str, str]:
    token = create_session_token(
        SessionData(ponto=ponto, nome="Teste", ip="127.0.0.1", iat=int(time.time()))
    )
    return {SESSION_COOKIE_NAME: token}


def test_rota_chave_grava_cookie_httponly_e_nao_devolve_segredo(monkeypatch):
    repo = FakeRepo()
    repo.add_ip_row("testclient")
    monkeypatch.setattr(svc, "MySqlTerminalRepo", lambda: repo)
    monkeypatch.setattr(svc, "auto_emissao_enabled", lambda: True)
    monkeypatch.setattr(painel_terminal_routes, "resolve_client_ip", lambda _r: "10.1.1.50")
    repo.ip_rows[next(iter(repo.ip_rows))]["ip"] = "10.1.1.50"

    response = _client().post("/api/painel-terminal/chave", json={"clientId": "client-0001"})
    assert response.status_code == 200
    assert response.json() == {"status": "ativa", "podeLancar": False}
    cookie = response.headers["set-cookie"]
    assert svc.KEY_COOKIE_NAME in cookie and "HttpOnly" in cookie
    assert response.headers["cache-control"] == "no-store"


def test_rota_chave_rejeita_client_id_invalido():
    response = _client().post("/api/painel-terminal/chave", json={"clientId": "x"})
    assert response.status_code == 400


def test_rota_chave_abre_pedido_com_codigo(monkeypatch):
    repo = FakeRepo()
    monkeypatch.setattr(svc, "MySqlTerminalRepo", lambda: repo)
    monkeypatch.setattr(painel_terminal_routes, "resolve_client_ip", lambda _r: "10.9.9.9")
    response = _client().post("/api/painel-terminal/chave", json={"clientId": "client-0001"})
    body = response.json()
    assert body["status"] == "pendente" and len(body["codigo"]) == 7
    assert svc.PEDIDO_COOKIE_NAME in response.headers["set-cookie"]


def test_rotas_admin_exigem_o_admin_dos_paineis(monkeypatch):
    monkeypatch.setattr(svc, "MySqlTerminalRepo", lambda: FakeRepo())
    client = _client()
    assert client.get("/api/admin/painel/terminais").status_code == 403
    assert client.get("/api/admin/painel/terminais", cookies=_admin_cookies(123)).status_code == 403
    ok = client.get("/api/admin/painel/terminais", cookies=_admin_cookies())
    assert ok.status_code == 200
    assert set(ok.json()) == {"autoEmissao", "pedidos", "terminais", "eventos"}
