"""Resolução do IP do cliente: cabeçalhos forjados não mudam o IP nem dão MASTER.

Topologia de produção: Nginx (cgrafsysvm :80) -> Uvicorn 127.0.0.1:8050 com
``--proxy-headers --forwarded-allow-ips=127.0.0.1,10.1.1.73``. O Uvicorn já
entrega em ``request.client.host`` o IP que o Nginx anexou ao X-Forwarded-For;
o cabeçalho original continua visível para a aplicação.
"""
from __future__ import annotations

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from security.api_auth import is_master_client as _REAL_IS_MASTER_CLIENT

MASTER = "10.120.2.11"
INTRANET_PC = "10.120.5.20"
SERVER = "10.1.1.73"
CF_EDGE = "172.70.100.5"  # 172.64.0.0/13 (faixa publicada da Cloudflare)
VISITOR = "200.219.133.108"


@pytest.fixture(autouse=True)
def _no_remote_master(monkeypatch):
    monkeypatch.setattr(
        "security.remote_master.is_remote_master_request", lambda _request: False
    )
    monkeypatch.delenv("SAGRA_TRUSTED_PROXIES", raising=False)
    monkeypatch.delenv("SAGRA_CLOUDFLARE_PROXIES", raising=False)


def _app() -> FastAPI:
    from security.api_auth import (
        is_master_client,
        is_privileged_request,
        resolve_client_ip,
    )

    app = FastAPI()

    @app.get("/who")
    def who(request: Request):
        return {
            "ip": resolve_client_ip(request),
            "privileged": is_privileged_request(request),
            "master": is_master_client(request),
        }

    return app


def _who(peer: str, headers: dict[str, str] | None = None) -> dict:
    client = TestClient(_app(), client=(peer, 50000))
    return client.get("/who", headers=headers or {}).json()


class TestForgedHeaders:
    """Peer comum (já resolvido pelo Uvicorn) enviando cabeçalhos falsos."""

    def test_forged_xff_from_untrusted_peer_is_ignored(self):
        res = _who(INTRANET_PC, {"X-Forwarded-For": f"{MASTER}, {INTRANET_PC}"})
        assert res == {"ip": INTRANET_PC, "privileged": False, "master": False}

    def test_forged_xff_server_ip_does_not_grant_master(self):
        res = _who(INTRANET_PC, {"X-Forwarded-For": f"{SERVER}, 127.0.0.1"})
        assert res["ip"] == INTRANET_PC
        assert res["master"] is False

    def test_forged_x_real_ip_is_ignored(self):
        res = _who(INTRANET_PC, {"X-Real-IP": MASTER})
        assert res["ip"] == INTRANET_PC
        assert res["privileged"] is False

    def test_forged_cf_connecting_ip_from_untrusted_peer_is_ignored(self):
        res = _who(INTRANET_PC, {"CF-Connecting-IP": MASTER})
        assert res == {"ip": INTRANET_PC, "privileged": False, "master": False}

    def test_forged_cf_connecting_ip_through_nginx_is_ignored(self):
        # Sem --proxy-headers: peer = Nginx local, XFF real anexado no fim.
        res = _who(
            "127.0.0.1",
            {
                "CF-Connecting-IP": MASTER,
                "X-Forwarded-For": f"{MASTER}, {INTRANET_PC}",
                "X-Real-IP": INTRANET_PC,
            },
        )
        assert res == {"ip": INTRANET_PC, "privileged": False, "master": False}

    def test_client_prefix_in_xff_through_nginx_uses_rightmost_untrusted(self):
        # Cliente manda "XFF: 10.120.2.11"; Nginx ($proxy_add_x_forwarded_for) anexa o IP real.
        res = _who("127.0.0.1", {"X-Forwarded-For": f"{MASTER}, {INTRANET_PC}"})
        assert res["ip"] == INTRANET_PC
        assert res["master"] is False

    def test_garbage_hop_is_not_privileged(self):
        res = _who("127.0.0.1", {"X-Forwarded-For": "not-an-ip"})
        assert res["ip"] == "not-an-ip"
        assert res["privileged"] is False


class TestLegitimateNginx:
    def test_master_via_nginx_with_proxy_headers(self):
        # Uvicorn já trocou o peer para o IP real; XFF = o que o Nginx montou.
        res = _who(MASTER, {"X-Forwarded-For": MASTER, "X-Real-IP": MASTER})
        assert res == {"ip": MASTER, "privileged": True, "master": True}

    def test_master_via_nginx_without_proxy_headers(self):
        res = _who("127.0.0.1", {"X-Forwarded-For": MASTER, "X-Real-IP": MASTER})
        assert res == {"ip": MASTER, "privileged": True, "master": True}

    def test_intranet_pc_via_nginx(self):
        res = _who("127.0.0.1", {"X-Forwarded-For": INTRANET_PC})
        assert res == {"ip": INTRANET_PC, "privileged": False, "master": False}

    def test_x_real_ip_used_when_trusted_peer_has_no_xff(self):
        res = _who("127.0.0.1", {"X-Real-IP": INTRANET_PC})
        assert res["ip"] == INTRANET_PC

    def test_direct_loopback_without_headers_is_privileged(self):
        # Watchdog / serviços locais chamando 127.0.0.1:8050 direto.
        res = _who("127.0.0.1")
        assert res == {"ip": "127.0.0.1", "privileged": True, "master": True}

    def test_server_hop_chain_resolves_visitor(self):
        # Domínio público: visitante -> salto no servidor (10.1.1.73) -> Nginx.
        res = _who("127.0.0.1", {"X-Forwarded-For": f"{VISITOR}, {SERVER}"})
        assert res == {"ip": VISITOR, "privileged": False, "master": False}

    def test_server_itself_via_nginx_stays_privileged(self):
        res = _who("127.0.0.1", {"X-Forwarded-For": SERVER})
        assert res["ip"] == SERVER
        assert res["privileged"] is True

    def test_ipv4_mapped_peer_is_normalized(self):
        res = _who(f"::ffff:{MASTER}")
        assert res["ip"] == MASTER
        assert res["master"] is True


class TestCloudflare:
    def test_cf_connecting_ip_from_cloudflare_edge_hop(self):
        res = _who(
            "127.0.0.1",
            {
                "X-Forwarded-For": f"{VISITOR}, {CF_EDGE}, {SERVER}",
                "CF-Connecting-IP": VISITOR,
            },
        )
        assert res == {"ip": VISITOR, "privileged": False, "master": False}

    def test_cf_edge_as_peer_after_uvicorn_rewrite(self):
        # Uvicorn resolveu o peer para a borda Cloudflare.
        res = _who(CF_EDGE, {"CF-Connecting-IP": VISITOR})
        assert res["ip"] == VISITOR

    def test_cf_connecting_ip_cannot_claim_master_unless_from_edge(self):
        # Mesmo vindo da borda, CF-Connecting-IP é sobrescrito pela Cloudflare;
        # só confiamos nele porque o salto é a Cloudflare.
        res = _who("10.120.9.9", {"CF-Connecting-IP": VISITOR})
        assert res["ip"] == "10.120.9.9"

    def test_cf_edge_without_cf_header_returns_edge(self):
        res = _who("127.0.0.1", {"X-Forwarded-For": f"{CF_EDGE}, {SERVER}"})
        assert res["ip"] == CF_EDGE

    def test_invalid_cf_header_falls_back_to_hop(self):
        res = _who(CF_EDGE, {"CF-Connecting-IP": "lixo"})
        assert res["ip"] == CF_EDGE

    def test_configured_tunnel_connector(self, monkeypatch):
        connector = "10.120.3.50"  # PC com cloudflared
        monkeypatch.setenv("SAGRA_CLOUDFLARE_PROXIES", connector)
        res = _who(connector, {"CF-Connecting-IP": VISITOR})
        assert res["ip"] == VISITOR
        monkeypatch.delenv("SAGRA_CLOUDFLARE_PROXIES")
        res = _who(connector, {"CF-Connecting-IP": VISITOR})
        assert res["ip"] == connector


class TestConfiguredTunnelProxy:
    def test_zrok_host_as_trusted_proxy_resolves_visitor(self, monkeypatch):
        zrok_pc = "10.120.3.60"
        monkeypatch.setenv("SAGRA_TRUSTED_PROXIES", zrok_pc)
        # zrok no PC -> Nginx anexa o IP do PC; Uvicorn entrega o PC como peer.
        res = _who(zrok_pc, {"X-Forwarded-For": f"{VISITOR}, {zrok_pc}"})
        assert res == {"ip": VISITOR, "privileged": False, "master": False}

    def test_untrusted_zrok_host_is_the_client(self):
        res = _who("10.120.3.60", {"X-Forwarded-For": f"{MASTER}, 10.120.3.60"})
        assert res["ip"] == "10.120.3.60"
        assert res["master"] is False

    def test_trusted_proxies_accepts_cidr(self, monkeypatch):
        monkeypatch.setenv("SAGRA_TRUSTED_PROXIES", "10.120.3.0/24")
        res = _who("10.120.3.61", {"X-Forwarded-For": VISITOR})
        assert res["ip"] == VISITOR


class TestAdminMiddleware:
    """Rotas /api/admin/* pelo APIAccessMiddleware (com is_master_client real)."""

    @pytest.fixture(autouse=True)
    def _real_master_check(self, api_test_app, monkeypatch):
        monkeypatch.setattr("security.api_auth.is_master_client", _REAL_IS_MASTER_CLIENT)

    def test_forged_xff_does_not_open_admin_route(self, api_test_app, session_cookies):
        client = TestClient(api_test_app, client=(INTRANET_PC, 50000))
        client.cookies.update(session_cookies)
        resp = client.get(
            "/api/admin/secret",
            headers={"X-Forwarded-For": MASTER, "CF-Connecting-IP": MASTER},
        )
        assert resp.status_code == 403

    def test_master_peer_opens_admin_route(self, api_test_app, session_cookies):
        client = TestClient(api_test_app, client=(MASTER, 50000))
        client.cookies.update(session_cookies)
        resp = client.get("/api/admin/secret")
        assert resp.status_code == 200
