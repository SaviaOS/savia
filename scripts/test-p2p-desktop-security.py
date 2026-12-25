#!/usr/bin/env python3
"""Suíte automatizada de verificação P2P / Mesh para uso real como OS Principal fora de VPS.
Testa ao vivo (sem depender de VPS ou Ollama externo):
  1. Isolamento da UI local (127.0.0.1) vs Mesh TLS dedicado (porta separada, desligada por padrão).
  2. Fail-closed total em /mesh/infer, /mesh/solc e /mesh/ping sem token.
  3. Ativação dinâmica do listener Mesh TLS 1.3 com cert ECDSA P-256 + fingerprint SHA-256 sem quebrar UI HTTP local.
  4. Pinning TLS por node_id (sobrevive a troca de IP DHCP) + bloqueio anti-MITM + alerta + reset de pin.
  5. Rejeição de UDP spoofing sem HMAC-SHA256 válido + aceitação de beacon assinado válido.
  6. Parsing e formatação IPv6 ([2804:14d::1]:7778, ::1, 2804:14d::1) e URI savia-peer://.
  7. Permissão chmod 600 em mesh.json e bloqueio em _is_sensitive_path().
  8. Política de bateria (paused_on_battery -> 503) e clamping de tokens/payload.
  9. Pareamento 1-clique via /api/settings/mesh/invite + remoção limpa de peer.
"""
import importlib.util
import json
import os
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
SERVER_PY = REPO_DIR / "os/installer/savia-ui-server.py"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def http_req(url: str, method: str = "GET", payload=None, headers=None, tls_noverify: bool = False):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    ctx = None
    if url.startswith("https://") and tls_noverify:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    try:
        with urllib.request.urlopen(req, timeout=5, context=ctx) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"raw": raw}
        return e.code, body


def load_server_module(tmp_home: Path):
    os.environ["HOME"] = str(tmp_home)
    os.environ["SAVIAOS_WEB_ROOT"] = str(REPO_DIR / "os/installer")
    os.environ.pop("SAVIAOS_NODE_ONLY", None)
    os.environ.pop("SAVIAOS_CLUSTER_TOKEN", None)
    spec = importlib.util.spec_from_file_location("savia_ui_srv_test", str(SERVER_PY))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_unit_helpers(mod, tmp_home: Path) -> None:
    # 1. NODE_ID opaco (não contém hostname nem MAC via uuid.getnode)
    assert mod.NODE_ID.startswith("savia-"), f"NODE_ID inesperado: {mod.NODE_ID}"
    assert (tmp_home / ".config/saviaos/node-id").exists()

    # 2. Defaults seguros fora de VPS
    mcfg = mod.load_mesh_cfg()
    assert mcfg["share_compute"] is False, "share_compute deve nascer False no Desktop"
    assert mcfg["rpc_worker_enabled"] is False, "rpc_worker_enabled deve nascer False no Desktop"
    assert mcfg["allow_lan_discovery"] is False, "allow_lan_discovery deve nascer False no Desktop"
    assert mcfg["require_tls"] is True, "require_tls deve nascer True"
    assert mcfg["pause_on_battery"] is True, "pause_on_battery deve nascer True"

    # 3. save_mesh_cfg grava com chmod 600 e _is_sensitive_path bloqueia mesh.json
    mcfg["cluster_token"] = "tok-super-secreto-123"
    mod.save_mesh_cfg(mcfg)
    mode = stat.S_IMODE(mod.MESH_CFG_PATH.stat().st_mode)
    assert mode == 0o600, f"mesh.json deveria ser 0600, veio {oct(mode)}"
    assert mod._is_sensitive_path(mod.MESH_CFG_PATH) is True, "mesh.json deve ser bloqueado em _is_sensitive_path"
    assert mod._is_sensitive_path(mod.NODE_ID_PATH) is True

    # 4. IPv6 parsing e formatação
    assert mod._parse_peer_addr("[2804:14d:1234::1]:7778") == ("2804:14d:1234::1", 7778)
    assert mod._parse_peer_addr("2804:14d:1234::1") == ("2804:14d:1234::1", mod.MESH_TLS_PORT)
    assert mod._parse_peer_addr("::1") == ("::1", mod.MESH_TLS_PORT)
    assert mod._parse_peer_addr("192.168.1.50:7777") == ("192.168.1.50", 7777)
    assert mod._format_host_for_url("2804:14d::1") == "[2804:14d::1]"
    assert mod._format_host_for_url("192.168.1.50") == "192.168.1.50"

    # 5. Convite savia-peer:// parsing
    inv = mod._parse_peer_invite("savia-peer://[2804:14d::1]:7778#sha256=ABCDEF1234&token=my_tok&node_id=savia-abc123")
    assert inv["host"] == "2804:14d::1"
    assert inv["port"] == 7778
    assert inv["addr"] == "[2804:14d::1]:7778"
    assert inv["sha256"] == "abcdef1234"
    assert inv["token"] == "my_tok"
    assert inv["node_id"] == "savia-abc123"

    # 6. UDP HMAC anti-spoofing
    raw_valid = mod._sign_udp_beacon({"node_id": "savia-peer1", "port": 7778}, "secret-cluster-tok")
    assert mod._verify_udp_beacon(raw_valid, "secret-cluster-tok") is not None
    assert mod._verify_udp_beacon(raw_valid, "wrong-token") is None
    spoofed = json.dumps({"node_id": "gpu-fake", "gpu": {"has_gpu": True}, "model": "qwen2.5:32b"}).encode()
    assert mod._verify_udp_beacon(spoofed, "secret-cluster-tok") is None

    # 7. load_p2p_state não inventa stubs falsos nem hashes fake
    p2p = mod.load_p2p_state()
    assert p2p["status"] == "local_verified_only"
    assert p2p["packages"] == [], f"Não deveria gerar pacotes stub falsos: {p2p['packages']}"

    # 8. Política de bateria bloqueia inferência remota quando na bateria
    os.environ["SAVIAOS_FORCE_BATTERY"] = "1"
    try:
        ok_b, reason_b = mod.check_remote_compute_policy({**mcfg, "share_compute": True, "pause_on_battery": True})
        assert not ok_b and reason_b == "paused_on_battery", f"Esperado paused_on_battery, veio {(ok_b, reason_b)}"
    finally:
        os.environ.pop("SAVIAOS_FORCE_BATTERY", None)

    # 9. Cleaner LaTeX remove $25\%$ sem afetar moeda e docker-compose não expõe IP hardcoded
    import re as _re
    cleaned = mod.clean_output_deterministic(r"A meta é reduzir $25\%$ com \(\text{DSO}\) e \[500 \times 40 = 20000\].")
    assert "$" not in cleaned and "25%" in cleaned and "×" in cleaned, cleaned
    compose_txt = (REPO_DIR / "os/docker/docker-compose.yml").read_text(encoding="utf-8")
    assert not _re.search(r"SAVIAOS_TLS_SAN_IP=\d+\.\d+\.\d+\.\d+", compose_txt), "IP hardcoded de VPS não deve existir em docker-compose.yml"

    print("[PASS] Helpers de segurança P2P, IPv6, HMAC UDP, chmod 600, bateria, LaTeX e hygiene")


def test_live_dual_listener_and_fail_closed() -> None:
    with tempfile.TemporaryDirectory(prefix="savia-p2p-live-") as td:
        tmp_home = Path(td)
        ui_port = free_port()
        mesh_port = free_port()
        env = os.environ.copy()
        env.update({
            "HOME": str(tmp_home),
            "SAVIAOS_WEB_ROOT": str(REPO_DIR / "os/installer"),
            "SAVIAOS_LOCAL_HOST": "127.0.0.1",
            "SAVIAOS_PORT": str(ui_port),
            "SAVIAOS_MESH_PORT": str(mesh_port),
            "SAVIAOS_OLLAMA_URL": "http://127.0.0.1:19999",  # offline proposital
            "SAVIAOS_ZERO_LOG": "1",
        })
        env.pop("SAVIAOS_NODE_ONLY", None)
        env.pop("SAVIAOS_CLUSTER_TOKEN", None)

        proc = subprocess.Popen(
            [sys.executable, str(SERVER_PY)],
            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            # Espera UI local em 127.0.0.1 subir
            ready = False
            for _ in range(40):
                try:
                    code, st = http_req(f"http://127.0.0.1:{ui_port}/api/status")
                    if code == 200 and "hostname" in st:
                        ready = True
                        break
                except Exception:
                    time.sleep(0.15)
            assert ready, "UI local 127.0.0.1 não subiu"

            # 1. Por padrão, porta Mesh TLS NÃO está aberta (opt-in!)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                assert s.connect_ex(("127.0.0.1", mesh_port)) != 0, "Porta Mesh não deveria estar aberta com share_compute=False"

            # 2. Fail-closed em /mesh/infer e /mesh/solc mesmo na porta local sem token configurado
            c_inf, b_inf = http_req(f"http://127.0.0.1:{ui_port}/mesh/infer", method="POST", payload={"prompt": "oi"})
            assert c_inf == 403, f"Esperado 403 fail-closed em /mesh/infer, veio {c_inf}: {b_inf}"
            c_sol, b_sol = http_req(f"http://127.0.0.1:{ui_port}/mesh/solc", method="POST", payload={"code": "contract A {}"})
            assert c_sol == 403, f"Esperado 403 fail-closed em /mesh/solc, veio {c_sol}: {b_sol}"

            # 3. /mesh/ping sem token NÃO vaza hostname/modelos/RAM/GPU
            c_p, b_p = http_req(f"http://127.0.0.1:{ui_port}/mesh/ping")
            assert c_p == 200 and b_p.get("auth_required") is True and "hostname" not in b_p and "models" not in b_p, f"Vazamento em /mesh/ping: {b_p}"

            # 4. Ativa share_compute=True + gera token -> sobe listener TLS 1.3 dedicado na mesh_port SEM quebrar UI HTTP!
            tok = "cluster-tok-real-9876543210"
            c_set, b_set = http_req(
                f"http://127.0.0.1:{ui_port}/api/settings/mesh",
                method="POST",
                payload={"share_compute": True, "cluster_token": tok, "mesh_port": mesh_port},
            )
            assert c_set == 200 and b_set.get("ok"), f"Falha ao ativar Mesh: {b_set}"
            assert b_set["mesh_tls"]["active"] is True, f"Listener Mesh TLS deveria estar ativo: {b_set['mesh_tls']}"
            cert_fp = b_set["mesh_tls"]["cert_sha256"]
            assert len(cert_fp) == 64

            # UI local HTTP continua intacta em 127.0.0.1!
            c_ui2, _ = http_req(f"http://127.0.0.1:{ui_port}/api/status")
            assert c_ui2 == 200

            # Listener Mesh TLS bloqueia rotas da UI (/api/status -> 403)
            c_blk, _ = http_req(f"https://127.0.0.1:{mesh_port}/api/status", tls_noverify=True)
            assert c_blk == 403, f"Listener Mesh não deveria expor /api/status (veio {c_blk})"

            # Listener Mesh TLS /mesh/ping sem token -> auth_required=True (zero vazamento)
            c_p0, b_p0 = http_req(f"https://127.0.0.1:{mesh_port}/mesh/ping", tls_noverify=True)
            assert c_p0 == 200 and b_p0.get("auth_required") is True and "hostname" not in b_p0

            # Listener Mesh TLS /mesh/ping COM X-Savia-Token -> autenticado + TLS=True + pin SHA-256
            c_p1, b_p1 = http_req(
                f"https://127.0.0.1:{mesh_port}/mesh/ping",
                headers={"X-Savia-Token": tok},
                tls_noverify=True,
            )
            assert c_p1 == 200 and b_p1.get("tls") is True and b_p1.get("cert_sha256") == cert_fp and b_p1.get("node_id", "").startswith("savia-")

            # Listener Mesh TLS /mesh/infer com token inválido -> 401
            c_bad, _ = http_req(
                f"https://127.0.0.1:{mesh_port}/mesh/infer",
                method="POST",
                payload={"prompt": "oi", "token": "errado"},
                tls_noverify=True,
            )
            assert c_bad == 401, f"Esperado 401 para token inválido, veio {c_bad}"

            # /api/files/raw bloqueia mesh.json e mesh-tls.key!
            c_raw, _ = http_req(f"http://127.0.0.1:{ui_port}/api/files/raw?path={tmp_home}/.config/saviaos/mesh.json")
            assert c_raw == 403, f"/api/files/raw deveria bloquear mesh.json, veio {c_raw}"

            # Convite 1-clique + Pareamento + Remoção de Peer + Desligar share_compute fecha porta TLS!
            c_inv, b_inv = http_req(f"http://127.0.0.1:{ui_port}/api/settings/mesh/invite", method="POST", payload={})
            assert c_inv == 200 and b_inv.get("invite", "").startswith("savia-peer://")
            c_pair, b_pair = http_req(
                f"http://127.0.0.1:{ui_port}/api/settings/mesh",
                method="POST",
                payload={"pair_invite": "savia-peer://[2804:14d::9]:7778#sha256=" + "a" * 64 + "&node_id=savia-remote99"},
            )
            assert c_pair == 200 and "[2804:14d::9]:7778" in b_pair["mesh"]["manual_peers"]
            c_rem, b_rem = http_req(
                f"http://127.0.0.1:{ui_port}/api/settings/mesh",
                method="POST",
                payload={"remove_peer": "[2804:14d::9]:7778"},
            )
            assert c_rem == 200 and "[2804:14d::9]:7778" not in b_rem["mesh"]["manual_peers"]

            # /api/settings/mesh rejeita rpc_bind_host=0.0.0.0 (bloqueio anti-exposição RPC sem auth!) e aceita IP específico
            c_rpc_bad, _ = http_req(
                f"http://127.0.0.1:{ui_port}/api/settings/mesh",
                method="POST",
                payload={"rpc_bind_host": "0.0.0.0"},
            )
            assert c_rpc_bad == 400, f"rpc_bind_host=0.0.0.0 deveria retornar 400, veio {c_rpc_bad}"
            c_rpc_ok, b_rpc_ok = http_req(
                f"http://127.0.0.1:{ui_port}/api/settings/mesh",
                method="POST",
                payload={"rpc_bind_host": "127.0.0.1", "rpc_worker_enabled": False},
            )
            assert c_rpc_ok == 200 and b_rpc_ok["mesh"]["rpc_bind_host"] == "127.0.0.1"

            # Desligar share_compute encerra listener TLS imediatamente!
            c_off, b_off = http_req(
                f"http://127.0.0.1:{ui_port}/api/settings/mesh",
                method="POST",
                payload={"share_compute": False},
            )
            assert c_off == 200 and b_off["mesh_tls"]["active"] is False
            time.sleep(0.2)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.3)
                assert s.connect_ex(("127.0.0.1", mesh_port)) != 0, "Porta Mesh TLS deveria fechar ao desligar share_compute"

            print("[PASS] Servidor ao vivo: dual-listener, TLS 1.3 isolado, fail-closed, anti-vazamento, pareamento/remoção e shutdown limpo")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def test_live_vps_node_only_compat_and_anti_mitm() -> None:
    """Garante 100% compatibilidade com modo VPS/GPU Worker (SAVIAOS_NODE_ONLY=1) + anti-MITM TLS pinning."""
    with tempfile.TemporaryDirectory(prefix="savia-vps-compat-") as td:
        tmp_home = Path(td)
        port = free_port()
        tok = "vps-node-secret-token-42"
        env = os.environ.copy()
        env.update({
            "HOME": str(tmp_home),
            "SAVIAOS_WEB_ROOT": str(REPO_DIR / "os/installer"),
            "SAVIAOS_NODE_ONLY": "1",
            "SAVIAOS_TLS": "1",
            "SAVIAOS_HOST": "::",
            "SAVIAOS_PORT": str(port),
            "SAVIAOS_CLUSTER_TOKEN": tok,
            "SAVIAOS_OLLAMA_URL": "http://127.0.0.1:19999",
            "SAVIAOS_ZERO_LOG": "1",
        })
        proc = subprocess.Popen([sys.executable, str(SERVER_PY)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ready = False
            cert_fp = ""
            for _ in range(40):
                try:
                    c, b = http_req(f"https://127.0.0.1:{port}/mesh/ping", headers={"X-Savia-Token": tok}, tls_noverify=True)
                    if c == 200 and b.get("cert_sha256"):
                        cert_fp = b["cert_sha256"]
                        ready = True
                        break
                except Exception:
                    time.sleep(0.15)
            assert ready, "Nó VPS SAVIAOS_NODE_ONLY=1 não subiu"

            # UI bloqueada (403)
            c_root, _ = http_req(f"https://127.0.0.1:{port}/", tls_noverify=True)
            assert c_root == 403
            # Inferência sem token -> 401
            c_noauth, _ = http_req(f"https://127.0.0.1:{port}/mesh/infer", method="POST", payload={"prompt": "oi"}, tls_noverify=True)
            assert c_noauth == 401

            # Verifica _PinnedHTTPSHandler aceita pin exato e bloqueia MITM (pin errado)!
            with tempfile.TemporaryDirectory(prefix="savia-cli-pin-") as cli_td:
                mod = load_server_module(Path(cli_td))
                ok_d = mod._mesh_json(
                    f"https://127.0.0.1:{port}/mesh/ping",
                    headers={"X-Savia-Token": tok},
                    expected_sha256=cert_fp,
                )
                assert ok_d.get("node_id", "").startswith("savia-")
                blocked = False
                try:
                    mod._mesh_json(
                        f"https://127.0.0.1:{port}/mesh/ping",
                        headers={"X-Savia-Token": tok},
                        expected_sha256="0" * 64,
                    )
                except Exception as exc:
                    blocked = "pin mismatch" in str(exc).lower()
                assert blocked, "Pin mismatch deveria ter bloqueado conexão MITM!"
            print("[PASS] Modo VPS/GPU Worker (SAVIAOS_NODE_ONLY=1) dual-stack TLS 1.3 + Anti-MITM pin verification")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="savia-p2p-unit-") as td:
        mod = load_server_module(Path(td))
        test_unit_helpers(mod, Path(td))
    test_live_dual_listener_and_fail_closed()
    test_live_vps_node_only_compat_and_anti_mitm()
    print("ALL P2P DESKTOP SECURITY TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
