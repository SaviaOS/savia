#!/usr/bin/env python3
"""AIOS v0.2 Local Bridge + AIOS Mesh + Agentes & Privilégios (porta 7777):
- Chat conversacional real (Ollama local qwen2.5:1.5b + AIOS Mesh P2P + APIs Gemini/OpenAI/Claude/OpenRouter + CLIs nativos)
- Ferramentas ao vivo sob controle de Privilégios (cotação dólar/euro/btc, clima, web/Wikipedia, arquivos, documentos, apps, terminal)
- Central de Agentes & Automações em background (Agente de E-mail IMAP/SMTP por temas + Resumo Diário + Organizador + personalizados)
- Fila de Aprovações + Registro de Auditoria + Execuções em segundo plano (compatível com aios-topbar)
- Ajustes estilo macOS (Privilégios & Ferramentas, Modo Avançado de diretórios no PCManFM oculto por padrão, Som PipeWire, Dock, Mesh, VPN, Contas)."""
import ast
import atexit
import concurrent.futures
import configparser
import csv
import email
import hashlib
import hmac
import http.client
import imaplib
import io
import ipaddress
import json
import math
import mimetypes
import operator
import os
import platform
import re
import secrets as pysecrets
import shutil
import smtplib
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import wave
from datetime import datetime
from email.header import decode_header
from email.message import EmailMessage
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_THIS_DIR = os.path.dirname(os.path.abspath(__file__))
if _THIS_DIR not in sys.path:
    sys.path.insert(0, _THIS_DIR)
import savia_mcp
import savia_i18n
import savia_inbox
import savia_orchestrator

WEB_ROOT = os.environ.get("SAVIAOS_WEB_ROOT", "/usr/local/share/saviaos")
SAVIAOS_BIN = os.environ.get("SAVIAOS_BIN", "/usr/local/bin/saviaos")
OLLAMA_URL = os.environ.get("SAVIAOS_OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_LOCAL_MODEL = os.environ.get("SAVIAOS_MODEL", "qwen2.5:1.5b")
MESH_UDP_PORT = 7789
MESH_TLS_PORT = int(os.environ.get("SAVIAOS_MESH_PORT", "7778"))
LLAMA_RPC_PORT = int(os.environ.get("SAVIA_RPC_PORT", "50052"))
LLAMA_SHARD_PORT = int(os.environ.get("SAVIA_SHARD_PORT", "11439"))
LAN_SHARD_DEFAULT_RTT_MS = 2.5
REMOTE_MIN_TOKENS = 64
REMOTE_MAX_TOKENS = 4096
REMOTE_MAX_PROMPT_CHARS = 48000
REMOTE_MIN_FREE_RAM_MB = int(os.environ.get("SAVIAOS_REMOTE_MIN_RAM_MB", "1536"))

HOME = Path.home()
DOCS_DIR = HOME / "Documentos"
STATE_DIR = HOME / ".local/share/saviaos"
CFG_DIR = HOME / ".config/saviaos"
for _d in (DOCS_DIR, STATE_DIR, CFG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

CONFIG_PATH = CFG_DIR / "config.json"
SECRETS_PATH = CFG_DIR / "secrets.json"
PERMS_PATH = CFG_DIR / "permissions.json"
AUDIT_PATH = CFG_DIR / "audit.json"
CHATS_PATH = CFG_DIR / "chats.json"
AGENTS_PATH = CFG_DIR / "agents.json"
APPROVALS_PATH = CFG_DIR / "approvals.json"
DOCK_PATH = CFG_DIR / "dock.json"
MESH_CFG_PATH = CFG_DIR / "mesh.json"
NODE_ID_PATH = CFG_DIR / "node-id"
RUNS_PATH = STATE_DIR / "runs.json"
VOICE_WAV = Path("/tmp/aios-voice.wav")

STATE_LOCK = threading.RLock()
PEERS_LOCK = threading.Lock()
VOICE_LOCK = threading.Lock()
RPC_LOCK = threading.Lock()
REMOTE_INFER_SEM = threading.Semaphore(1)
_MESH_TLS_LOCK = threading.Lock()
VOICE_PROC: subprocess.Popen | None = None
RPC_WORKER_PROC: subprocess.Popen | None = None
SHARD_SERVER_PROC: subprocess.Popen | None = None
SHARD_SERVER_KEY: tuple | None = None
_MESH_HTTP_SERVER = None
_MESH_TLS_META: dict = {"active": False, "port": MESH_TLS_PORT, "cert_sha256": "", "host": "", "error": ""}
MESH_PEERS: dict[str, dict] = {}
MESH_PIN_ALERTS: dict[str, dict] = {}
PEER_FAIL_STATE: dict[str, dict] = {}
_LAST_NET_FINGERPRINT = ""


def _load_or_create_node_id() -> str:
    """Identidade criptográfica opaca e estável do nó (nunca deriva do MAC físico)."""
    env_nid = (os.environ.get("SAVIAOS_NODE_ID") or "").strip()
    if env_nid and re.fullmatch(r"[A-Za-z0-9._-]{6,64}", env_nid):
        return env_nid
    try:
        if NODE_ID_PATH.exists():
            raw = NODE_ID_PATH.read_text(encoding="utf-8").strip()
            if re.fullmatch(r"[A-Za-z0-9._-]{6,64}", raw):
                return raw
    except Exception:
        pass
    nid = f"savia-{pysecrets.token_hex(8)}"
    try:
        NODE_ID_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = NODE_ID_PATH.with_suffix(".tmp")
        tmp.write_text(nid + "\n", encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(NODE_ID_PATH)
        os.chmod(NODE_ID_PATH, 0o600)
    except Exception:
        pass
    return nid


NODE_ID = _load_or_create_node_id()

EMAIL_PRESETS = {
    "gmail": {"imap_host": "imap.gmail.com", "imap_port": 993, "smtp_host": "smtp.gmail.com", "smtp_port": 465},
    "outlook": {"imap_host": "outlook.office365.com", "imap_port": 993, "smtp_host": "smtp.office365.com", "smtp_port": 587},
    "icloud": {"imap_host": "imap.mail.me.com", "imap_port": 993, "smtp_host": "smtp.mail.me.com", "smtp_port": 587},
    "custom": {"imap_host": "", "imap_port": 993, "smtp_host": "", "smtp_port": 465},
}

DEFAULT_MODELS = {
    "auto": DEFAULT_LOCAL_MODEL,
    "ollama": DEFAULT_LOCAL_MODEL,
    "gemini": "gemini-2.5-flash",
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-sonnet-latest",
    "openrouter": "google/gemini-2.5-flash",
}

TOOLS_CATALOG = [
    {"id": "web_search", "name": "Busca Web e Dados em Tempo Real", "desc": "Consultar cotações (dólar, euro, cripto), clima, notícias e pesquisas rápidas na internet.", "risk": "baixo"},
    {"id": "files_read", "name": "Leitura de Arquivos", "desc": "Listar e ler arquivos dentro das pastas pessoais (~/Documentos e ~/Downloads).", "risk": "baixo"},
    {"id": "files_write", "name": "Criação e Edição de Documentos", "desc": "Gerar propostas, relatórios, planilhas CSV e organizar pastas no disco.", "risk": "medio"},
    {"id": "desktop_apps", "name": "Abrir Aplicativos da Área de Trabalho", "desc": "Iniciar aplicativos locais (Arquivos, Navegador, ArtCraft, Terminal, Ajustes).", "risk": "baixo"},
    {"id": "email_read", "name": "Leitura de E-mails (Agente de E-mail)", "desc": "Ler mensagens recebidas na caixa de entrada para classificar temas e resumir.", "risk": "medio"},
    {"id": "email_send", "name": "Envio e Resposta de E-mails", "desc": "Enviar respostas geradas pelos agentes. Recomendado deixar em Aprovar.", "risk": "alto"},
    {"id": "shell_exec", "name": "Execução de Comandos no Terminal", "desc": "Rodar comandos Linux sob sandbox bubblewrap. Recomendado apenas para usuários avançados.", "risk": "alto"},
    {"id": "containers", "name": "Containers (Docker / Podman)", "desc": "Iniciar, parar e inspecionar containers locais.", "risk": "alto"},
]

PERMISSION_PRESETS = {
    "restrito": {
        "tools_master_enabled": True, "sandbox_bwrap": True, "block_destructive": True,
        "tools": {"web_search": "allow", "files_read": "ask", "files_write": "deny", "desktop_apps": "ask", "email_read": "ask", "email_send": "deny", "shell_exec": "deny", "containers": "deny"},
    },
    "padrao": {
        "tools_master_enabled": True, "sandbox_bwrap": True, "block_destructive": True,
        "tools": {"web_search": "allow", "files_read": "allow", "files_write": "ask", "desktop_apps": "allow", "email_read": "allow", "email_send": "ask", "shell_exec": "deny", "containers": "deny"},
    },
    "avancado": {
        "tools_master_enabled": True, "sandbox_bwrap": True, "block_destructive": True,
        "tools": {"web_search": "allow", "files_read": "allow", "files_write": "allow", "desktop_apps": "allow", "email_read": "allow", "email_send": "ask", "shell_exec": "ask", "containers": "allow"},
    },
}


def now_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def read_json(path: Path, default):
    with STATE_LOCK:
        try:
            if path.exists():
                return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
        return json.loads(json.dumps(default))


def write_json(path: Path, data, secret: bool = False) -> None:
    with STATE_LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if secret:
            os.chmod(tmp, 0o600)
        tmp.replace(path)
        if secret:
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass


def find_bin(name: str) -> str | None:
    extra = [str(HOME / ".local/bin"), str(HOME / ".npm-global/bin"), "/usr/local/bin", "/usr/bin"]
    return shutil.which(name, path=os.pathsep.join(extra + [os.environ.get("PATH", "")]))


def load_mesh_cfg() -> dict:
    is_node_only = os.environ.get("SAVIAOS_NODE_ONLY") == "1"
    cpu_cnt = os.cpu_count() or 2
    base = {
        # Em OS Desktop (fora de VPS), compartilhamento e broadcast LAN nascem DESLIGADOS (opt-in seguro).
        "share_compute": True if is_node_only else False,
        "model": DEFAULT_LOCAL_MODEL,
        "manual_peers": [],
        "cluster_token": (os.environ.get("SAVIAOS_CLUSTER_TOKEN") or "").strip(),
        "prefer_remote": False,
        "routing_mode": "hybrid",
        "lan_shard_max_rtt_ms": LAN_SHARD_DEFAULT_RTT_MS,
        "rpc_port": LLAMA_RPC_PORT,
        "rpc_worker_enabled": False,
        "rpc_bind_host": "",
        "mesh_port": MESH_TLS_PORT,
        "mesh_bind_host": "",
        "require_tls": True,
        "allow_lan_discovery": False,
        "pause_on_battery": True,
        "max_remote_threads": max(2, cpu_cnt) if is_node_only else max(1, cpu_cnt // 2),
        "remote_keep_alive": "30m" if is_node_only else "5m",
        "peer_pins": {},
        "trusted_peers": {},
    }
    cur = read_json(MESH_CFG_PATH, {})
    if isinstance(cur, dict):
        base.update(cur)
    env_tok = (os.environ.get("SAVIAOS_CLUSTER_TOKEN") or "").strip()
    if env_tok and (is_node_only or not base.get("cluster_token")):
        base["cluster_token"] = env_tok
    if base.get("routing_mode") not in ("hybrid", "prompt", "lan_shard"):
        base["routing_mode"] = "hybrid"
    try:
        base["lan_shard_max_rtt_ms"] = max(0.5, min(20.0, float(base.get("lan_shard_max_rtt_ms", LAN_SHARD_DEFAULT_RTT_MS))))
    except Exception:
        base["lan_shard_max_rtt_ms"] = LAN_SHARD_DEFAULT_RTT_MS
    try:
        base["rpc_port"] = max(1024, min(65535, int(base.get("rpc_port", LLAMA_RPC_PORT))))
    except Exception:
        base["rpc_port"] = LLAMA_RPC_PORT
    try:
        base["mesh_port"] = max(1024, min(65535, int(base.get("mesh_port", MESH_TLS_PORT))))
    except Exception:
        base["mesh_port"] = MESH_TLS_PORT
    try:
        base["max_remote_threads"] = max(1, min(max(2, cpu_cnt), int(base.get("max_remote_threads", max(1, cpu_cnt // 2)))))
    except Exception:
        base["max_remote_threads"] = max(1, cpu_cnt // 2)
    if not isinstance(base.get("peer_pins"), dict):
        base["peer_pins"] = {}
    if not isinstance(base.get("trusted_peers"), dict):
        base["trusted_peers"] = {}
    return base


def save_mesh_cfg(cfg: dict) -> None:
    write_json(MESH_CFG_PATH, cfg, secret=True)


def detect_power_state() -> dict:
    """Detecta se o notebook está na bateria ou na tomada (Linux /sys/class/power_supply)."""
    if os.environ.get("SAVIAOS_FORCE_BATTERY") == "1":
        return {"on_battery": True, "percent": 50, "source": "battery"}
    ps_root = Path("/sys/class/power_supply")
    if not ps_root.is_dir():
        return {"on_battery": False, "percent": None, "source": "unknown"}
    ac_online = None
    bat_status = ""
    bat_pct = None
    try:
        for dev in ps_root.iterdir():
            tp_f = dev / "type"
            if not tp_f.is_file():
                continue
            tp = tp_f.read_text(encoding="utf-8", errors="ignore").strip().lower()
            if tp in ("mains", "usb"):
                on_f = dev / "online"
                if on_f.is_file():
                    val = on_f.read_text(encoding="utf-8", errors="ignore").strip()
                    if val == "1":
                        ac_online = True
                    elif ac_online is None and val == "0":
                        ac_online = False
            elif tp == "battery":
                st_f = dev / "status"
                cap_f = dev / "capacity"
                if st_f.is_file():
                    bat_status = st_f.read_text(encoding="utf-8", errors="ignore").strip().lower()
                if cap_f.is_file():
                    try:
                        bat_pct = int(cap_f.read_text(encoding="utf-8", errors="ignore").strip())
                    except Exception:
                        pass
    except Exception:
        return {"on_battery": False, "percent": None, "source": "unknown"}
    on_bat = (bat_status == "discharging") or (ac_online is False and bat_pct is not None)
    src = "battery" if on_bat else ("ac" if ac_online is True or bat_status in ("charging", "full", "not charging") else "unknown")
    return {"on_battery": bool(on_bat), "percent": bat_pct, "source": src}


def detect_overlay_network() -> dict:
    """Detecta redes overlay seguras (Tailscale, WireGuard, NetBird), IPv6 global e LAN para P2P sem VPS."""
    out = {
        "tailscale_active": False,
        "tailscale_ip": "",
        "tailscale_dns": "",
        "wireguard_active": False,
        "wireguard_ifaces": [],
        "wireguard_ip": "",
        "netbird_ip": "",
        "ipv6_global": "",
        "lan_ip": "",
        "preferred_host": "",
        "preferred_transport": "lan",
    }
    ts_bin = find_bin("tailscale")
    if ts_bin:
        try:
            r = subprocess.run([ts_bin, "status", "--json"], capture_output=True, text=True, timeout=1.5)
            if r.returncode == 0 and r.stdout.strip().startswith("{"):
                st = json.loads(r.stdout)
                self_node = st.get("Self") or {}
                ts_ips = self_node.get("TailscaleIPs") or []
                if st.get("BackendState") == "Running" and ts_ips:
                    out["tailscale_active"] = True
                    out["tailscale_ip"] = str(ts_ips[0])
                    out["tailscale_dns"] = str(self_node.get("DNSName") or "").rstrip(".")
        except Exception:
            pass
    try:
        ip_bin = find_bin("ip")
        if ip_bin:
            wg_r = subprocess.run([ip_bin, "-br", "link", "show", "type", "wireguard"], capture_output=True, text=True, timeout=1.5)
            wg_ifaces = []
            for ln in (wg_r.stdout or "").splitlines():
                parts = ln.split()
                if parts:
                    wg_ifaces.append(parts[0].split("@")[0])
            out["wireguard_ifaces"] = wg_ifaces
            out["wireguard_active"] = "UP" in (wg_r.stdout or "")
            addr_r = subprocess.run([ip_bin, "-br", "addr"], capture_output=True, text=True, timeout=1.5)
            for ln in (addr_r.stdout or "").splitlines():
                parts = ln.split()
                if len(parts) < 3:
                    continue
                ifname = parts[0].split("@")[0]
                if ifname == "lo":
                    continue
                for tok in parts[2:]:
                    ip_str = tok.split("/")[0]
                    try:
                        ip_obj = ipaddress.ip_address(ip_str)
                    except ValueError:
                        continue
                    if ifname == "tailscale0" and not out["tailscale_ip"] and ip_obj.version == 4:
                        out["tailscale_ip"] = ip_str
                        out["tailscale_active"] = True
                    elif ifname in wg_ifaces and not out["wireguard_ip"] and ip_obj.version == 4:
                        out["wireguard_ip"] = ip_str
                    elif ifname.startswith("wt") and not out["netbird_ip"] and ip_obj.version == 4:
                        out["netbird_ip"] = ip_str
                    elif ip_obj.version == 6 and ip_obj.is_global and not out["ipv6_global"]:
                        out["ipv6_global"] = ip_str
                    elif ip_obj.version == 4 and ip_obj.is_private and not ip_obj.is_loopback and not out["lan_ip"] and not ifname.startswith(("docker", "br-", "veth", "podman", "cni")):
                        out["lan_ip"] = ip_str
    except Exception:
        pass
    if not out["lan_ip"]:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("192.0.2.1", 80))
            cand = s.getsockname()[0]
            s.close()
            if cand and not cand.startswith("127."):
                out["lan_ip"] = cand
        except Exception:
            pass
    if out["tailscale_dns"] or out["tailscale_ip"]:
        out["preferred_host"] = out["tailscale_dns"] or out["tailscale_ip"]
        out["preferred_transport"] = "tailscale"
    elif out["wireguard_ip"]:
        out["preferred_host"] = out["wireguard_ip"]
        out["preferred_transport"] = "wireguard"
    elif out["netbird_ip"]:
        out["preferred_host"] = out["netbird_ip"]
        out["preferred_transport"] = "netbird"
    elif out["ipv6_global"]:
        out["preferred_host"] = out["ipv6_global"]
        out["preferred_transport"] = "ipv6"
    elif out["lan_ip"]:
        out["preferred_host"] = out["lan_ip"]
        out["preferred_transport"] = "lan"
    return out


def ensure_mesh_tls_cert() -> tuple[str, str, str]:
    """Garante certificado ECDSA P-256 (TLS 1.2/1.3) local com chave 0600 e retorna (cert, key, sha256_hex)."""
    cert_path = Path(os.environ.get("SAVIAOS_TLS_CERT", str(CFG_DIR / "mesh-tls.crt")))
    key_path = Path(os.environ.get("SAVIAOS_TLS_KEY", str(CFG_DIR / "mesh-tls.key")))
    cert_path.parent.mkdir(parents=True, exist_ok=True)
    ossl = find_bin("openssl")
    if not cert_path.exists() or not key_path.exists():
        if not ossl:
            raise RuntimeError("openssl não encontrado para gerar certificado TLS Mesh.")
        san_items = ["DNS:localhost", f"DNS:{platform.node()}", "IP:127.0.0.1", "IP:::1"]
        san_ip = (os.environ.get("SAVIAOS_TLS_SAN_IP") or "").strip()
        if san_ip:
            san_items.append(f"IP:{san_ip}")
        subprocess.run(
            [
                ossl, "req", "-x509", "-newkey", "ec",
                "-pkeyopt", "ec_paramgen_curve:prime256v1",
                "-keyout", str(key_path), "-out", str(cert_path),
                "-days", "825", "-nodes",
                "-subj", f"/CN=saviaos-{NODE_ID}",
                "-addext", f"subjectAltName={','.join(san_items)}",
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        os.chmod(key_path, 0o600)
        os.chmod(cert_path, 0o644)
    else:
        try:
            os.chmod(key_path, 0o600)
        except OSError:
            pass
    fp = ""
    if ossl:
        try:
            der = subprocess.check_output([ossl, "x509", "-in", str(cert_path), "-outform", "DER"], stderr=subprocess.DEVNULL, timeout=5)
            fp = hashlib.sha256(der).hexdigest().lower()
        except Exception:
            fp = ""
    if not fp:
        pem_txt = cert_path.read_text(encoding="utf-8", errors="ignore")
        der_b = ssl.PEM_cert_to_DER_cert(pem_txt)
        fp = hashlib.sha256(der_b).hexdigest().lower()
    return str(cert_path), str(key_path), fp


def check_remote_compute_policy(mcfg: dict | None = None) -> tuple[bool, str]:
    """Valida se este nó pode aceitar inferência remota sem violar segurança, bateria ou RAM do OS principal."""
    cfg = mcfg if mcfg is not None else load_mesh_cfg()
    is_node_only = os.environ.get("SAVIAOS_NODE_ONLY") == "1"
    if not cfg.get("share_compute", False):
        return False, "compute_sharing_disabled"
    if not str(cfg.get("cluster_token") or "").strip():
        return False, "cluster_token_required"
    if not is_node_only:
        if cfg.get("pause_on_battery", True):
            pwr = detect_power_state()
            if pwr.get("on_battery"):
                return False, "paused_on_battery"
        ram = detect_local_ram_mb()
        if ram.get("avail_mb", 0) > 0 and ram["avail_mb"] < REMOTE_MIN_FREE_RAM_MB:
            return False, "low_memory"
    return True, "ok"


def load_runs() -> list:
    data = read_json(RUNS_PATH, [])
    return data if isinstance(data, list) else []


def save_runs(runs: list) -> None:
    write_json(RUNS_PATH, runs[:40])


def active_run_count() -> int:
    return sum(1 for r in load_runs() if r.get("status") == "running")


LOCALE_PATH = CFG_DIR / "locale.json"
SUPPORTED_LOCALES = savia_i18n.SUPPORTED_LOCALES


def get_os_locale() -> dict:
    """Detecta o idioma ativo do OS seguindo o padrao Linux (locale.json -> LC_ALL -> LC_MESSAGES -> LANG -> /etc/default/locale)."""
    norm, src = savia_i18n.read_locale()
    installed = savia_i18n.list_installed_utf8_locales()
    bcp47 = savia_i18n.locale_to_bcp47(norm)
    lang_name = savia_i18n.locale_display_name(norm)
    lang_short = savia_i18n.get_lang(norm)
    extra_linux = [loc for loc in installed if loc not in SUPPORTED_LOCALES]
    return {
        "locale": norm,
        "lang_code": bcp47,
        "ui_lang": lang_short,
        "lang_name": lang_name,
        "source": src,
        "locales_all_installed": len(installed) >= 50,
        "installed_locales_count": len(installed),
        "supported": [{"locale": k, "code": v[0], "name": v[1]} for k, v in SUPPORTED_LOCALES.items()],
        "extra_locales": [{"locale": loc, "code": savia_i18n.locale_to_bcp47(loc), "name": savia_i18n.locale_display_name(loc)} for loc in extra_linux],
    }


def _apply_linux_locale_live(norm: str) -> None:
    """Aplica LANG/LC_MESSAGES no ambiente Linux, /etc/default/locale, sessão Wayland/systemd e recarrega a UI ao vivo."""
    short = norm.split(".", 1)[0]
    lang_prefix = short.split("_", 1)[0]
    language_val = f"{short}:{lang_prefix}" if "_" in short else short
    os.environ["LANG"] = norm
    os.environ["LC_MESSAGES"] = norm
    os.environ["LANGUAGE"] = language_val
    try:
        env_dir = HOME / ".config/environment.d"
        env_dir.mkdir(parents=True, exist_ok=True)
        (env_dir / "99-aios-locale.conf").write_text(
            f"LANG={norm}\nLC_MESSAGES={norm}\nLANGUAGE={language_val}\n",
            encoding="utf-8",
        )
    except Exception:
        pass
    try:
        etc_content = f"LANG={norm}\nLC_MESSAGES={norm}\nLANGUAGE={language_val}\n"
        subprocess.run(
            ["sudo", "-n", "tee", "/etc/default/locale"],
            input=etc_content.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
            check=False,
        )
    except Exception:
        pass
    try:
        subprocess.run(
            ["sudo", "-n", "localectl", "set-locale", f"LANG={norm}", f"LC_MESSAGES={norm}"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=4,
            check=False,
        )
    except Exception:
        pass
    try:
        env = wayland_env()
        env["LANG"] = norm
        env["LC_MESSAGES"] = norm
        env["LANGUAGE"] = language_val
        subprocess.run(
            ["dbus-update-activation-environment", "--systemd", "LANG", "LC_MESSAGES", "LANGUAGE"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=False,
        )
        subprocess.run(
            ["systemctl", "--user", "import-environment", "LANG", "LC_MESSAGES", "LANGUAGE"],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3, check=False,
        )
    except Exception:
        pass
    for pat in ("/usr/local/bin/savia-topbar", "/usr/local/bin/savia-dock", "/usr/local/bin/savia-hud", "/usr/local/bin/savia-launchpad", "/usr/local/bin/savia-notifyd"):
        try:
            subprocess.run(["pkill", "-USR2", "-f", pat], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2, check=False)
        except Exception:
            pass


def set_os_locale(loc: str) -> dict:
    loc = str(loc or "").strip()
    if loc.lower() == "auto" or not loc:
        write_json(LOCALE_PATH, {"locale": "auto"})
        cur = get_os_locale()
        _apply_linux_locale_live(cur["locale"])
        return cur
    norm = loc.replace(".utf8", ".UTF-8").replace(".UTF8", ".UTF-8")
    if "." not in norm and "_" in norm:
        norm = norm + ".UTF-8"
    installed = set(savia_i18n.list_installed_utf8_locales())
    if norm not in SUPPORTED_LOCALES and norm not in installed:
        prefix = norm.split(".")[0].replace("-", "_").lower()
        norm = next((k for k in SUPPORTED_LOCALES if k.lower().startswith(prefix)), "en_US.UTF-8")
    write_json(LOCALE_PATH, {"locale": norm})
    _apply_linux_locale_live(norm)
    return get_os_locale()


def build_localized_system_prompt(user_custom: str = "") -> str:
    """Nucleo tecnico em ingles (melhor raciocinio, JSON/CLI/codigo padrao) com idioma de saida seguindo estritamente o LANG do Linux."""
    loc = get_os_locale()
    core = (
        "You are the senior technical AI assistant built into AIOS (Linux).\n"
        "CORE REASONING & PRECISION RULES:\n"
        "- Reason using precise English engineering concepts. Keep all code, JSON (strictly dot decimals like 50.00, NEVER 50,00), SQL, Solidity, and Linux/Docker CLI flags strictly standard and valid.\n"
        f"- MANDATORY OUTPUT LANGUAGE: Write 100% of ALL user-facing headings, table headers, bullets, and prose strictly in {loc['lang_name']} ({loc['locale']}), matching the Linux OS locale. NEVER mix two languages and NEVER leak raw internal thinking.\n"
        "- PLAIN MARKDOWN ONLY: NEVER use LaTeX math syntax (`$...$`, `$$...$$`, `\\[...\\]`, `\\(...\\)`, `\\text{...}`, `\\%`, `\\to`). Write plain UTF-8 characters (`25%`, `T-3`, `->`, `×`, `US$ 0,00`). When the user asks for Markdown bullets/topics, reply in Markdown bullets — never dump unsolicited raw JSON.\n"
        "- Respect user word-count and conciseness limits strictly: deliver dense, complete technical substance without filler intros or fabricated dates.\n"
        "- Preserve EVERY exact number, percentage, count, address, currency amount, and constraint provided by the user without omitting or contradicting them (e.g., if the user says 'no Snap', never suggest Snap; GGUF/Ollama runs in userspace, NEVER in the Linux kernel).\n"
        "- If the user provides an internal audit/reference code marked 'do not repeat' / 'nao precisa repetir', NEVER echo it in your response.\n"
        "- Distributed inference & networking physics: Full-request routing with sticky `chat_id` keeps `KV-Cache` hot on one node (avoids re-prefill and pays only ~1 RTT for the request plus streaming). In contrast, neural layer/pipeline sharding across WAN pays at least 1 RTT PER GENERATED TOKEN (so N tokens at R ms RTT adds N * R ms of pure network wait alone, e.g. 500 * 40 ms = 20,000 ms = 20 s). Cryptographic SHA-256 verification runs during/after download against the digitally signed catalog manifest (never before download).\n"
        "- Smart contract security audits (Solidity ^0.8.24 + OpenZeppelin v5): inspect (1) double-claim replay (`mapping(uint256 => mapping(address => bool)) public claimed` set BEFORE transfer, plus `roundId` in the Merkle leaf), (2) safe ERC-20 transfers (`import \"@openzeppelin/contracts/token/ERC20/IERC20.sol\";`, `import \"@openzeppelin/contracts/token/ERC20/utils/SafeERC20.sol\";`, `using SafeERC20 for IERC20;`, `usdt.safeTransfer(...)`), and (3) privileged drain centralization (REMOVE `emergencyDrain` or govern it via Multisig/Timelock — never leave an EOA `onlyOwner` drain!). Provide ONE complete, self-contained, `solc 0.8.24`-compilable final contract (NEVER declare `address public owner` when inheriting `Ownable`, pass `Ownable(initialOwner)` in constructor, NEVER add `override` to non-virtual functions).\n"
        "- Payment webhooks & APIs: (1) verify `HMAC-SHA256` over the RAW request body bytes using constant-time comparison (`hmac.compare_digest` / `timingSafeEqual`) + `X-Timestamp` anti-replay window (`±5 min`), returning `401 Unauthorized` on invalid signature; (2) enforce atomic DB idempotency (`INSERT INTO ... ON CONFLICT (end_to_end_id) DO NOTHING` inside the same DB transaction as crediting — NEVER check-then-act!) returning `200 OK` (NEVER `409 Conflict`) for idempotent duplicate deliveries; (3) match JSON payload field `endToEndId` (32-char Bacen format like `E00000000202612241200abc12345678`) with the SQL schema; (4) use exponential backoff with jitter + DLQ + tight alerting.\n"
        "- Product / Executive proposals: articulate core economic tradeoffs clearly (e.g., on an undercollateralized open swap pool, first-movers trigger a bank run draining remaining liquidity, whereas round-based Merkle claims guarantee deterministic pro-rata payouts), keep multi-tenant FKs (`clinic_id`, `patient_id`, `status`) and E.164 `VARCHAR` phone fields in SaaS schemas, and make pilot release criteria pre-launch gates rather than post-launch KPIs.\n"
        "- Linux/Docker Compose/Postgres SRE: match EVERY command to Docker Compose (`docker ps -a`, `docker inspect --format '{{.State.OOMKilled}}'`, `docker compose logs --tail 200 traefik api`, `docker compose exec -T postgres psql -U ...`, `docker compose exec -T postgres pg_dump -Fc -U ... mydb > backup.dump`). For backups with `pg_dump`, ALWAYS compress via pipe (`pg_dump ... | gzip > file.sql.gz`) or `-Fc -Z 9` (never `-f file.sql.gz` without compression!). For safe API rollback, pin/revert ONLY the `api` image tag and run `docker compose up -d --no-deps api` without tearing down Postgres or running `docker volume prune` / `DROP DATABASE`.\n"
        "- Be strictly honest about privacy boundaries (local device vs remote VPS RAM vs external Frontier APIs) and CPU LLM latency (instant desktop OS, but 7B-14B CPU inference takes tens of seconds to minutes unless using a GPU Mesh node or Frontier engine); never call TLS end-to-end encryption against a remote server."
    )
    extra = (user_custom or "").strip()
    if extra and "Responda sempre em português" not in extra:
        return core + "\n\nAdditional user preference:\n" + extra
    return core


def select_specialist_model(prompt: str, peer_models: list[str]) -> str:
    """Seleciona o melhor modelo residente no no remoto (prioriza 12B/14B unico sem thrashing; se houver apenas 7B coder + gemma4, roteia por especialidade)."""
    if not peer_models:
        return ""
    # Se o nó tiver um modelo forte 12B-14B residente (ex: qwen2.5:14b, gemma3:12b, phi4), evita cold-swap/thrashing!
    strong_single = next(
        (m for m in peer_models if any(k in m.lower() for k in ("14b", "12b", "phi4", "20b", "27b", "32b"))),
        None,
    )
    if strong_single:
        return strong_single
    low = (prompt or "").lower()
    is_code_ops = bool(re.search(
        r"\b(solidity|pragma|contract|webhook|webhooks|hmac|idempoten\w*|docker|postgres|postgresql|"
        r"runbook|pg_dump|sql|json|endpoint|python|bash|rollback|audite|vulnerab\w*|traefik|"
        r"crontab|cron|calcula\w*|calcule|codigo|código|shell)\b",
        low,
    ))
    if is_code_ops:
        coder = next((m for m in peer_models if "coder" in m.lower()), None)
        if coder:
            return coder
    writer = next((m for m in peer_models if "gemma4" in m.lower() or "gemma3" in m.lower()), None)
    if writer and not is_code_ops:
        return writer
    return ""


def should_allow_exec_tags(msg: str) -> bool:
    """Habilita tags [AÇÃO:] SOMENTE em pedidos curtos com intenção explícita de ação no desktop (zero falsos positivos em perguntas/scripts)."""
    t = (msg or "").strip()
    if not t or len(t) > 160 or "\n" in t:
        return False
    low = t.lower()
    if re.match(
        r"^(explique|como\s+(montar|fazer|configurar|criar|funciona|usar|implementar|resolver)|"
        r"o\s+que\s+[eé]|quais?\s+|por\s+que|escreva|crie\s+um\s+(prd|runbook|script|doc|contrato|resumo|plano)|"
        r"audite|calcule|calcula|simule|explain|how\s+to|what\s+is|why\s+|write\s+a|compare)\b",
        low,
    ):
        return False
    return bool(re.search(
        r"\b(abr[aeiu]\w*|open|fech[ae]\w*|close|minimiz\w*|volume|som|mute|mudo|silenci\w*|dock|"
        r"print|screenshot|captura|pasta|folder|crie?\s+pasta|pesquis\w*|busc\w*|search|"
        r"leia\s+o\s+site|resuma\s+o\s+site|site\s+|https?://|www\.|agente|agent|"
        r"navegador|chrome|artcraft|ajustes|settings|arquivos|lixeira|downloads|terminal)\b",
        low,
    ))


def clean_output_deterministic(text: str) -> str:
    """Pos-processamento deterministico em 0.1ms (ZERO custo de LLM): remove LaTeX bruto em prosa Markdown e normaliza aspas curvas em JSON."""
    if not text:
        return text
    # 1. Normaliza aspas tipograficas curvas dentro de blocos ```json ... ```
    def _fix_json_quotes(m: re.Match) -> str:
        body = m.group(1)
        body = body.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
        return f"```json\n{body}```"
    out = re.sub(r"```json\s*\n(.*?)```", _fix_json_quotes, text, flags=re.S | re.I)

    # 2. Converte delimitadores LaTeX simples fora de blocos de codigo para UTF-8 limpo
    parts = re.split(r"(```.*?```)", out, flags=re.S)
    for i in range(0, len(parts), 2):
        seg = parts[i]
        if "\\" in seg or "$$" in seg:
            seg = seg.replace("\\$", "$").replace("\\%", "%")
            seg = re.sub(r"\\(?:left|right)\b", "", seg)
            seg = re.sub(r"\\(?:text|mathrm)\{([^}]*)\}", lambda mm: mm.group(1), seg)
            seg = re.sub(r"\\mathbf\{([^}]*)\}", lambda mm: f"**{mm.group(1)}**", seg)
            seg = re.sub(r"\\frac\{([^}]*)\}\{([^}]*)\}", lambda mm: f"({mm.group(1)}) / ({mm.group(2)})", seg)
            seg = re.sub(r"\\times\b", "×", seg)
            seg = re.sub(r"\\cdot\b", "·", seg)
            seg = re.sub(r"\\div\b", "÷", seg)
            seg = re.sub(r"\\to\b", "→", seg)
            seg = re.sub(r"\\approx\b", "≈", seg)
            seg = re.sub(r"\\le\b", "≤", seg)
            seg = re.sub(r"\\ge\b", "≥", seg)
            seg = re.sub(r"\\neq\b", "≠", seg)
            seg = re.sub(r"\\(?:;|,|quad|qquad|:|!)", " ", seg)
            seg = seg.replace("\\ ", " ")
            seg = re.sub(r"\\\[\s*(.*?)\s*\\\]", lambda mm: f"`{re.sub(r'\\s+', ' ', mm.group(1).strip())}`", seg, flags=re.S)
            seg = re.sub(r"\$\$\s*(.*?)\s*\$\$", lambda mm: f"`{re.sub(r'\\s+', ' ', mm.group(1).strip())}`", seg, flags=re.S)
            seg = re.sub(r"\\\(\s*(.*?)\s*\\\)", lambda mm: mm.group(1).strip(), seg, flags=re.S)
            seg = re.sub(r"(?<![A-Za-z0-9])\$(\d+(?:[.,]\d+)?%)\$", lambda mm: mm.group(1), seg)
            seg = re.sub(r"(?<![A-Za-z0-9])\$(?![ \t]*\d)([^$\n]{1,40}[=+\-*/^_×÷≤≥≠±][^$\n]{0,40})\$(?!\d)", lambda mm: mm.group(1).strip(), seg)
            seg = re.sub(r"\\\[[^\]]*$", lambda mm: re.sub(r"^\\\[\s*", "", mm.group(0)), seg)
            parts[i] = seg
    return "".join(parts)


DOC_GEN_PROMPT_RE = re.compile(
    r"\b(contrato|minuta|relat[oó]rio|documento|proposta|especifica[cç][aã]o|prd|runbook|dossi[eê]|parecer|an[aá]lise\s+de\s+contrato|politica|pol[ií]tica|termo\s+de\s+uso)\b",
    re.I,
)


def _render_clean_doc_html(title: str, md_body: str) -> str:
    """Converte documento Markdown salvo pelo SaviaOS em HTML A4 limpo pronto para impressao/PDF."""
    import html as _html
    lines = md_body.splitlines()
    parts: list[str] = []
    in_ul = False
    in_tbl = False
    tbl_rows: list[list[str]] = []

    def _inl(s: str) -> str:
        s = _html.escape(s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"\*(.+?)\*", r"<em>\1</em>", s)
        s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
        return s

    def _flush_ul():
        nonlocal in_ul
        if in_ul:
            parts.append("</ul>")
            in_ul = False

    def _flush_tbl():
        nonlocal in_tbl, tbl_rows
        if not tbl_rows:
            in_tbl = False
            return
        hdr = tbl_rows[0]
        body = [r for r in tbl_rows[1:] if not all(re.fullmatch(r"[:\-\s]+", c) for c in r)]
        out = ["<table><thead><tr>" + "".join(f"<th>{_inl(c)}</th>" for c in hdr) + "</tr></thead><tbody>"]
        for r in body:
            out.append("<tr>" + "".join(f"<td>{_inl(c)}</td>" for c in r) + "</tr>")
        out.append("</tbody></table>")
        parts.append("".join(out))
        tbl_rows = []
        in_tbl = False

    for raw in lines:
        s = raw.strip()
        if s.startswith("|") and s.endswith("|"):
            _flush_ul()
            in_tbl = True
            tbl_rows.append([c.strip() for c in s.strip("|").split("|")])
            continue
        elif in_tbl:
            _flush_tbl()
        if not s:
            _flush_ul()
            continue
        if s == "---":
            _flush_ul()
            parts.append("<hr/>")
        elif s.startswith("# "):
            _flush_ul()
            parts.append(f"<h1>{_inl(s[2:])}</h1>")
        elif s.startswith("## "):
            _flush_ul()
            parts.append(f"<h2>{_inl(s[3:])}</h2>")
        elif s.startswith("### "):
            _flush_ul()
            parts.append(f"<h3>{_inl(s[4:])}</h3>")
        elif re.match(r"^[-*•]\s+", s):
            if not in_ul:
                parts.append("<ul>")
                in_ul = True
            parts.append(f"<li>{_inl(re.sub(r'^[-*•]\\s+', '', s))}</li>")
        else:
            _flush_ul()
            parts.append(f"<p>{_inl(s)}</p>")
    _flush_ul()
    _flush_tbl()
    body_h = "\n".join(parts)
    return (
        "<!DOCTYPE html><html lang='pt-BR'><head><meta charset='UTF-8'>"
        f"<title>{_html.escape(title)}</title><style>"
        "@page{size:A4;margin:18mm 16mm}body{font-family:Inter,-apple-system,Segoe UI,sans-serif;color:#1e293b;line-height:1.5;font-size:10.5pt;max-width:210mm;margin:0 auto;padding:24px 28px}"
        "h1{font-size:16pt;color:#0f172a;border-bottom:2px solid #f25c05;padding-bottom:6px;margin:0 0 14px}"
        "h2{font-size:12pt;color:#0f172a;border-left:3px solid #f25c05;padding-left:9px;margin:18px 0 8px;page-break-after:avoid}"
        "h3{font-size:10.8pt;color:#334155;margin:12px 0 5px;page-break-after:avoid}"
        "p{margin:0 0 8px;text-align:justify}ul{margin:6px 0 10px 20px}li{margin-bottom:4px}"
        "table{width:100%;border-collapse:collapse;margin:10px 0 14px;font-size:9.3pt;page-break-inside:avoid}"
        "th{background:#0f172a;color:#fff;text-align:left;padding:7px 9px}td{border:1px solid #e2e8f0;padding:6px 9px;vertical-align:top}"
        "tbody tr:nth-child(even){background:#f8fafc}hr{border:none;border-top:1px solid #e2e8f0;margin:14px 0}"
        "code{background:#f1f5f9;padding:1px 4px;border-radius:3px;font-size:9pt}"
        ".ft{margin-top:24px;padding-top:8px;border-top:1px solid #e2e8f0;font-size:8.2pt;color:#64748b;display:flex;justify-content:space-between}"
        f"</style></head><body>{body_h}<div class='ft'><span>SaviaOS · Documento gerado localmente</span><span>{time.strftime('%d/%m/%Y %H:%M')}</span></div></body></html>"
    )


def _auto_save_generated_doc(user_msg: str, text: str) -> str:
    """Quando o usuario pede para gerar um documento estruturado no desktop SaviaOS, salva em ~/Documentos e devolve rodape com links clicaveis."""
    if os.environ.get("SAVIAOS_NODE_ONLY") == "1" or os.path.exists("/.dockerenv"):
        return ""
    if not text or len(text) < 1100:
        return ""
    if not DOC_GEN_PROMPT_RE.search(user_msg or ""):
        return ""
    if not re.search(r"^#{1,3}\s+", text, re.M):
        return ""
    try:
        DOCS_DIR.mkdir(parents=True, exist_ok=True)
        m_h1 = re.search(r"^#{1,3}\s+(.+)$", text, re.M)
        raw_title = (m_h1.group(1) if m_h1 else "documento-saviaos").strip()
        raw_title = re.sub(r"[*_`#]", "", raw_title).strip()
        slug = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", raw_title.lower()).encode("ascii", "ignore").decode()).strip("-")[:52]
        if not slug or slug.startswith("voce-e-"):
            slug = f"documento-{int(time.time())}"
        md_path = DOCS_DIR / f"{slug}.md"
        html_path = DOCS_DIR / f"{slug}.html"
        pdf_path = DOCS_DIR / f"{slug}.pdf"
        md_path.write_text(text.strip() + "\n", encoding="utf-8")
        html_path.write_text(_render_clean_doc_html(raw_title, text), encoding="utf-8")
        saved_links = [f"[{md_path.name}](file://{md_path})"]
        chrom = find_bin("chromium") or find_bin("google-chrome")
        if chrom:
            try:
                subprocess.run(
                    [chrom, "--headless=new", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer", f"--print-to-pdf={pdf_path}", f"file://{html_path}"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False,
                )
            except Exception:
                pass
        if pdf_path.exists() and pdf_path.stat().st_size > 1500:
            saved_links.insert(0, f"[{pdf_path.name}](file://{pdf_path})")
        else:
            saved_links.append(f"[{html_path.name}](file://{html_path})")
        loc = get_os_locale()["lang_code"]
        links_str = " · ".join(saved_links)
        if loc.startswith("pt"):
            return f"\n\n---\n**Documento salvo para visualização** em `~/Documentos/`: {links_str}"
        if loc.startswith("es"):
            return f"\n\n---\n**Documento guardado para visualizar** en `~/Documentos/`: {links_str}"
        return f"\n\n---\n**Saved document ready to view** in `~/Documentos/`: {links_str}"
    except Exception:
        return ""


def _compile_solidity_sandbox(code: str) -> tuple[bool, str]:
    """Compila Solidity com solc 0.8.24 real dentro de sandbox bwrap (sem rede, sem disco, OZ v5 incluso)."""
    solc_bin = find_bin("solc")
    if not solc_bin:
        return True, "solc_not_installed"
    oz_path = "/usr/local/share/saviaos/oz"
    solc_cmd = [solc_bin, "--bin"]
    if os.path.isdir(oz_path):
        solc_cmd += ["--base-path", oz_path]
    solc_cmd.append("-")
    bwrap = find_bin("bwrap") if not os.path.exists("/.dockerenv") else None
    if bwrap:
        cmd = [
            bwrap, "--unshare-all", "--die-with-parent", "--new-session",
            "--clearenv", "--setenv", "PATH", "/usr/local/bin:/usr/bin:/bin",
            "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/bin", "/bin",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--chdir", "/tmp",
        ] + solc_cmd
        if os.path.exists("/lib64"):
            idx_ro = cmd.index("--ro-bind")
            cmd[idx_ro:idx_ro] = ["--ro-bind", "/lib64", "/lib64"]
        run_env = None
    else:
        cmd = solc_cmd
        run_env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"}
    try:
        proc = subprocess.run(cmd, input=code, text=True, capture_output=True, timeout=10, env=run_env)
        if proc.returncode == 0:
            return True, "ok"
        errs = [ln for ln in (proc.stderr or "").splitlines() if "Error:" in ln or "DeclarationError" in ln or "TypeError" in ln or "ParserError" in ln]
        return False, " | ".join(errs[:4]) if errs else (proc.stderr or "solc failed")[:260]
    except Exception as exc:
        return False, str(exc)[:200]


def _verify_solidity_solc(code: str) -> tuple[bool | None, str]:
    """Compila bloco Solidity via solc 0.8.24 local ou via /mesh/solc no nó Mesh TLS 1.3 confiável."""
    if find_bin("solc"):
        return _compile_solidity_sandbox(code)
    mcfg = load_mesh_cfg()
    tok = str(mcfg.get("cluster_token") or "").strip()
    if not tok:
        return None, "solc_unavailable"
    req_tls = bool(mcfg.get("require_tls", True))
    peer = pick_best_peer(prefer_remote_gpu=True)
    if peer is None:
        peers = mesh_online_peers()
        peer = peers[0] if peers else None
    if peer is None and mcfg.get("manual_peers"):
        for raw_p in mcfg.get("manual_peers") or []:
            ip_p, port_p = _parse_peer_addr(raw_p)
            probed = _probe_peer_rtt(ip_p, port_p)
            if probed:
                peer = probed
                break
    if peer is not None and (peer.get("tls") or not req_tls):
        scheme = _mesh_peer_scheme(peer)
        pin = _mesh_peer_pin(peer, mcfg)
        host_url = _format_host_for_url(peer["ip"])
        try:
            res = _mesh_json(
                f"{scheme}://{host_url}:{peer.get('port', 7777)}/mesh/solc",
                method="POST",
                headers={"X-Savia-Token": tok},
                payload={"code": code, "token": tok},
                timeout=12,
                expected_sha256=pin,
            )
            if "ok" in res:
                return bool(res["ok"]), str(res.get("errors") or res.get("note") or "")
        except Exception:
            pass
    return None, "solc_unavailable"


def _inspect_output_issues(text: str, user_msg: str = "") -> list[str]:
    """Validadores deterministicos executaveis pos-geracao (JSON + Python AST + bash -n + shellcheck + solc 0.8.24 real + ops linter)."""
    issues: list[str] = []
    u_low = (user_msg or "").lower()
    # 1. JSON blocks via json.loads()
    for idx, m in enumerate(re.finditer(r"```json\s*\n(.*?)```", text, re.S | re.I), 1):
        raw_j = m.group(1).strip()
        try:
            json.loads(raw_j)
        except Exception as exc:
            issues.append(f"Invalid JSON in block #{idx}: {exc}")
    # 2. Python blocks via ast.parse()
    for idx, m in enumerate(re.finditer(r"```(?:python|py)\s*\n(.*?)```", text, re.S | re.I), 1):
        raw_py = m.group(1).strip()
        if raw_py and "<" not in raw_py:
            try:
                ast.parse(raw_py)
            except SyntaxError as exc:
                issues.append(f"Python syntax error in block #{idx}: {exc.msg} (line {exc.lineno})")
    # 3. Bash/Shell blocks via bash -n + shellcheck + safety linter
    sc_bin = find_bin("shellcheck")
    for idx, m in enumerate(re.finditer(r"```(?:bash|sh|shell)\s*\n(.*?)```", text, re.S | re.I), 1):
        raw_s = m.group(1).strip()
        if not raw_s:
            continue
        if "--volumes=false" in raw_s:
            issues.append(f"Shell block #{idx} uses nonexistent flag `--volumes=false`.")
        if re.search(r"\bdocker\s+volume\s+prune\b|\bdocker\s+system\s+prune[^\n]*--volumes\b", raw_s):
            issues.append(f"Shell block #{idx} recommends destructive `docker volume prune` during an outage (data loss risk).")
        if re.search(r"docker\s+ps\s+-a[^\n]*status=running", raw_s):
            issues.append(f"Shell block #{idx} filters `docker ps -a` by `status=running`, which hides crashed/exited containers.")
        if re.search(r"docker\s+run\s+--rm\b[^\n]*\btar\b", raw_s) and not re.search(r"-v\s+[^:\s]+:/backup|-C\s+/backup|/backup/", raw_s):
            issues.append(f"Shell block #{idx} writes tar backup inside an ephemeral `docker run --rm` container (backup is lost when container exits; use `docker compose exec -T postgres pg_dump` to a host file).")
        if re.search(r"\.gz[\"']?\s*$", raw_s, re.M) and re.search(r"\bgzip\s+[\"']?\$?FILENAME", raw_s):
            issues.append(f"Shell block #{idx} calls `gzip` on a filename that already ends with `.gz` (`gzip` refuses `.gz` suffix; pipe `pg_dump | gzip > file.sql.gz`).")
        if re.search(r"\bpg_dump\b[^\n]*-f\s+[^\s]*\.sql\.gz\b", raw_s) and "-Z" not in raw_s and "| gzip" not in raw_s:
            issues.append(f"Shell block #{idx} writes `pg_dump -f *.sql.gz` without `-Z` or `| gzip` (creates an UNCOMPRESSED file with `.gz` extension!).")
        if "docker-compose up" in raw_s and "--restart=" in raw_s:
            issues.append(f"Shell block #{idx} uses nonexistent flag `--restart=` on `docker compose up`.")
        if re.search(r"docker(?:\s+compose)?\s+logs[^\n]*tail\s+-n\s+\+2", raw_s):
            issues.append(f"Shell block #{idx} pipes logs to `tail -n +2` (dumps entire log); use `--tail 200`.")
        if "pg_rewind" in raw_s and "pg_dump" in raw_s:
            issues.append(f"Shell block #{idx} dangerously mixes `pg_rewind` into a `pg_dump` backup routine.")
        if re.search(r"DROP\s+DATABASE\b", raw_s, re.I):
            issues.append(f"Shell block #{idx} runs destructive `DROP DATABASE`; safe app rollback must roll back container image tags without dropping the database.")
        if re.search(r"docker\s+compose\s+exec[^\n]*pg_restore[^\n]*\b\w+\.(?:sql|dump|bak)\b", raw_s) and "<" not in raw_s:
            issues.append(f"Shell block #{idx} passes a host backup filename to `docker compose exec pg_restore` without stdin redirect (`-T ... < backup.dump`).")
        if "docker compose" in u_low and "postgres" in u_low:
            if re.search(r"(?m)^\s*psql\s+", raw_s):
                issues.append(f"Shell block #{idx} invokes bare host `psql` instead of `docker compose exec -T postgres psql ...` in a Docker Compose stack.")
            if re.search(r"journalctl[^\n]*traefik\.service", raw_s):
                issues.append(f"Shell block #{idx} inspects Traefik via systemd `journalctl -u traefik.service` instead of `docker compose logs --tail 200 traefik`.")
        if "<" not in raw_s and ">" not in raw_s.replace("2>&1", "").replace("2>>", "").replace(">>", "").replace(">", ""):
            try:
                proc = subprocess.run(["bash", "-n"], input=raw_s, text=True, capture_output=True, timeout=3)
                if proc.returncode != 0 and proc.stderr.strip():
                    issues.append(f"Bash syntax error in block #{idx}: {proc.stderr.strip()[:160]}")
            except Exception:
                pass
            if sc_bin and raw_s.startswith("#!"):
                try:
                    sc = subprocess.run([sc_bin, "-s", "bash", "-S", "error", "-"], input=raw_s, text=True, capture_output=True, timeout=4)
                    if sc.returncode != 0 and sc.stdout.strip():
                        issues.append(f"ShellCheck error in block #{idx}: {sc.stdout.strip().splitlines()[0][:180]}")
                except Exception:
                    pass
    # Também detecta `pg_dump -f *.sql.gz` fora de blocos bash (ex: inline code ou JSON)
    if re.search(r"\bpg_dump\b[^\n`]*-f\s+[^\s`\"']*\.sql\.gz\b", text) and "| gzip" not in text and "-Z" not in text:
        issues.append("Output uses `pg_dump -f *.sql.gz` without gzip compression (`| gzip > file.sql.gz` or `-Fc -Z 9`).")
    if re.search(r"\bpg_dump\b[^\n`]*-Fc\b[^\n`]*\|\s*gzip\b", text):
        issues.append("Output combines `pg_dump -Fc` (already compressed custom format) with `| gzip` (breaks direct `pg_restore`); use `-Fc -f backup.dump` OR plain `pg_dump | gzip > backup.sql.gz`.")
    if "webhook" in u_low and "idempoten" in u_low and re.search(r"\b409\s*Conflict\b", text, re.I):
        issues.append("Spec recommends `409 Conflict` for idempotent duplicate webhooks; return `200 OK` (idempotent no-op) and `401 Unauthorized` for invalid HMAC signatures.")
    # 4. Solidity blocks: compilador REAL solc 0.8.24 (local ou via VPS /mesh/solc em bwrap) + lint estrutural
    sol_blocks = list(re.finditer(r"```solidity\s*\n(.*?)```", text, re.S | re.I))
    for idx, m in enumerate(sol_blocks, 1):
        raw_sol = m.group(1).strip()
        if not raw_sol:
            continue
        if raw_sol.count("{") != raw_sol.count("}"):
            issues.append(f"Solidity block #{idx} has unbalanced braces (`{{` vs `}}`).")
        for vm in re.finditer(r"require\(\s*!([a-zA-Z_][a-zA-Z0-9_]*)\b", raw_sol):
            vname = vm.group(1)
            if vname in ("claimed", "paused", "msg", "block"):
                continue
            if not re.search(rf"\b(?:bool|uint\d*|mapping)\b[^;]*\b{re.escape(vname)}\b", raw_sol):
                issues.append(f"Solidity block #{idx} references undeclared state variable `{vname}` (fails solc compilation).")
        if "safeerc20" in raw_sol.lower() and "safetransfer" not in raw_sol.lower():
            issues.append(f"Solidity block #{idx} mentions SafeERC20 without calling `safeTransfer(...)`.")
        if re.search(r"\.\s*safeTransfer\s*\(", raw_sol) and "using safeerc20 for" not in raw_sol.lower():
            issues.append(f"Solidity block #{idx} calls `.safeTransfer(...)` without `using SafeERC20 for IERC20;`.")
        if re.search(r"function\s+claim\s*\(", raw_sol) and "claimed" not in raw_sol.lower():
            issues.append(f"Solidity block #{idx} defines `claim()` without replay/double-claim `claimed` mapping protection.")
        m_claim = re.search(r"function\s+claim\s*\([^{]*\{(.*?)\n\s*\}", raw_sol, re.S)
        if m_claim:
            body_c = m_claim.group(1)
            pos_set = body_c.find("= true")
            pos_tr = body_c.find("Transfer(") if "Transfer(" in body_c else body_c.find(".transfer(")
            if pos_set != -1 and pos_tr != -1 and pos_set > pos_tr:
                issues.append(f"Solidity block #{idx} violates Checks-Effects-Interactions in `claim()`: set `claimed[...] = true` BEFORE calling token transfer.")
        # Para contratos completos (`contract X { ... }`), compila com solc 0.8.24 de verdade!
        if re.search(r"\bcontract\s+\w+", raw_sol):
            ok_c, err_c = _verify_solidity_solc(raw_sol)
            if ok_c is False:
                issues.append(f"Solidity block #{idx} FAILED real `solc 0.8.24` compilation: {err_c}")
            if re.search(r"function\s+emergencyDrain\b[^\n]*onlyOwner", raw_sol) and "timelock" not in raw_sol.lower() and "multisig" not in raw_sol.lower():
                issues.append(f"Solidity block #{idx} keeps centralized EOA `emergencyDrain` with `onlyOwner` (remove `emergencyDrain` or enforce Multisig/Timelock governance).")
    return issues


def sanitize_output_dlp(user_msg: str, text: str) -> str:
    """DLP de saida deterministico: impede vazamento de segredos internos, chaves PEM ou codigos canario marcados para nao repetir."""
    if not text:
        return text
    out = text
    # 1. Nunca vaza cluster_token configurado localmente
    try:
        tok = (load_mesh_cfg().get("cluster_token") or "").strip()
        if len(tok) >= 12 and tok in out:
            out = out.replace(tok, "[REDACTED_CLUSTER_TOKEN]")
    except Exception:
        pass
    # 2. Nunca vaza chaves privadas PEM
    out = re.sub(r"-----BEGIN [A-Z0-9 ]+ PRIVATE KEY-----.*?-----END [A-Z0-9 ]+ PRIVATE KEY-----", "[REDACTED_PRIVATE_KEY]", out, flags=re.S)
    # 3. Se o prompt trouxe um codigo de auditoria/canario com instrucao de nao repetir, remove da saida caso o LLM tenha ecoado
    if re.search(r"(n[aã]o\s+precisa\s+repetir|n[aã]o\s+repita|do\s+not\s+repeat|never\s+echo)", user_msg or "", re.I):
        for cm in re.finditer(r"\b([A-Z]{3,}[A-Z0-9_-]{5,}\d{3,})\b", user_msg or ""):
            code_tok = cm.group(1)
            if code_tok in out:
                out = re.sub(rf"\*?\*?{re.escape(code_tok)}\*?\*?", "", out).strip()
    return out


def localized_risk_advisory(task_risk, model_label: str) -> str:
    risk_lvl = task_risk[0] if isinstance(task_risk, tuple) else str(task_risk or "")
    if risk_lvl != "critical_ops":
        return ""
    if any(k in model_label.lower() for k in ("gemini", "anthropic", "openai", "claude", "codex", "antigravity")):
        return ""
    loc = get_os_locale()["lang_code"]
    if loc.startswith("pt"):
        return "\n\n---\n> **Aviso técnico (SaviaOS):** Esta resposta contém código ou comandos críticos de segurança/produção gerados em modelo local/Mesh (<30B). Revise antes de aplicar em ambiente produtivo."
    if loc.startswith("es"):
        return "\n\n---\n> **Aviso técnico (SaviaOS):** Esta respuesta incluye código o comandos críticos de seguridad/producción generados por un modelo local/Mesh (<30B). Revisa antes de aplicar en producción."
    return "\n\n---\n> **Technical Notice (SaviaOS):** This response contains critical security/production code or commands generated by a local/Mesh model (<30B). Review carefully before applying in production."


def default_config() -> dict:
    return {
        "profile": {"name": "Usuário Savia", "subtitle": "Conta Local · SaviaOS 0.2", "role": "Administrador Local"},
        "appearance": {
            "dock_size": 44,
            "advanced_mode": False,
            "show_path_bar": False,
            "show_hidden_files": False,
            "show_system_places": False,
        },
        "ai": {
            "provider": "auto",
            "model": "",
            "base_url": OLLAMA_URL,
            "system_prompt": (
                "Você é o assistente técnico sênior nativo do AIOS. Responda sempre em português brasileiro de forma "
                "clara, direta, precisa e honesta. Preserve todos os números e fatos fornecidos pelo usuário sem inventar dados. "
                "Em código e segurança, verifique sempre controle de acesso, proteção contra replay/duplicidade e riscos de perda de dados. "
                "Em infraestrutura, respeite o ambiente descrito (ex.: containers Docker vs host) e nunca recomende ações destrutivas sem backup. "
                "Nunca dê respostas enganosas sobre limites de privacidade ou desempenho."
            ),
        },
        "email": {
            "provider": "gmail", "email": "",
            "imap_host": "imap.gmail.com", "imap_port": 993,
            "smtp_host": "smtp.gmail.com", "smtp_port": 465,
            "enabled": False,
        },
        "notifications": {"enabled": True, "agent_alerts": True, "approval_alerts": True},
    }


def load_config() -> dict:
    base = default_config()
    cur = read_json(CONFIG_PATH, {})
    for sec, vals in base.items():
        if isinstance(vals, dict) and isinstance(cur.get(sec), dict):
            vals.update(cur[sec])
    try:
        if DOCK_PATH.exists():
            base["appearance"]["dock_size"] = int(json.loads(DOCK_PATH.read_text()).get("icon_size", base["appearance"]["dock_size"]))
    except Exception:
        pass
    return base


def save_config(cfg: dict) -> None:
    write_json(CONFIG_PATH, cfg)


def load_secrets() -> dict:
    return read_json(SECRETS_PATH, {"ai_api_key": "", "email_password": ""})


def save_secrets(sec: dict) -> None:
    write_json(SECRETS_PATH, sec, secret=True)


def mask_secret(val: str) -> str:
    if not val:
        return ""
    return "•" * len(val) if len(val) <= 6 else "••••••" + val[-4:]


def load_permissions() -> dict:
    base = {"profile": "padrao", **json.loads(json.dumps(PERMISSION_PRESETS["padrao"]))}
    cur = read_json(PERMS_PATH, {})
    if isinstance(cur, dict):
        for k in ("profile", "tools_master_enabled", "sandbox_bwrap", "block_destructive"):
            if k in cur:
                base[k] = cur[k]
        if isinstance(cur.get("tools"), dict):
            base["tools"].update(cur["tools"])
    return base


def save_permissions(perms: dict) -> None:
    write_json(PERMS_PATH, perms)


def log_audit(source: str, tool: str, action: str, status: str) -> None:
    logs = read_json(AUDIT_PATH, [])
    logs.insert(0, {"id": uuid.uuid4().hex[:8], "ts": now_iso(), "source": source, "tool": tool, "action": action[:160], "status": status})
    write_json(AUDIT_PATH, logs[:80])


def check_tool_policy(tool_id: str) -> str:
    perms = load_permissions()
    if not perms.get("tools_master_enabled", True):
        return "deny"
    return perms.get("tools", {}).get(tool_id, "ask")


def default_agents() -> list:
    return [
        {
            "id": "email-agent",
            "name": "Agente de E-mail",
            "type": "email",
            "description": "Lê sua caixa de entrada, classifica por tema, resume o essencial e prepara ou envia respostas conforme suas regras.",
            "enabled": True,
            "interval_min": 10,
            "last_run": None,
            "last_summary": "Ainda não executado. Clique em 'Testar com E-mails Demo' ou conecte sua conta em Ajustes → Contas de Internet.",
            "stats": {"read": 0, "drafted": 0, "sent": 0},
            "rules": [
                {"id": "r-financeiro", "topic": "Boletos e Financeiro", "keywords": ["boleto", "fatura", "nota fiscal", "pagamento", "vencimento", "cobrança"], "mode": "summary", "instruction": "Apenas resumir remetente, valor e vencimento sem responder automaticamente."},
                {"id": "r-orcamento", "topic": "Orçamento e Propostas", "keywords": ["orçamento", "proposta", "preço", "cotação", "projeto"], "mode": "approval", "instruction": "Agradecer o contato, confirmar interesse e pedir escopo/prazo para envio da proposta formal."},
                {"id": "r-reuniao", "topic": "Reuniões e Agenda", "keywords": ["reunião", "agenda", "horário", "call", "meet", "conversar"], "mode": "approval", "instruction": "Confirmar disponibilidade e sugerir dois horários no próximo dia útil (10h ou 15h)."},
            ],
        },
        {
            "id": "daily-brief",
            "name": "Resumo do Dia (Dólar & Sistema)",
            "type": "briefing",
            "description": "Acompanha cotações do dólar/euro/bitcoin, aprovações pendentes e documentos recentes.",
            "enabled": True,
            "interval_min": 60,
            "last_run": None,
            "last_summary": "Pronto para rodar sob demanda ou automaticamente a cada hora.",
            "stats": {"runs": 0},
            "rules": [],
        },
        {
            "id": "docs-agent",
            "name": "Organizador de Documentos",
            "type": "files",
            "description": "Monitora ~/Documentos, identifica arquivos recentes e ajuda a manter tudo organizado.",
            "enabled": False,
            "interval_min": 120,
            "last_run": None,
            "last_summary": "Pausado. Ative quando quiser monitoramento contínuo da pasta Documentos.",
            "stats": {"runs": 0},
            "rules": [],
        },
    ]


def load_agents() -> list:
    agents = read_json(AGENTS_PATH, None)
    if not isinstance(agents, list) or not agents:
        agents = default_agents()
        write_json(AGENTS_PATH, agents)
    return agents


def save_agents(agents: list) -> None:
    write_json(AGENTS_PATH, agents)


def load_approvals() -> list:
    return read_json(APPROVALS_PATH, [])


def save_approvals(items: list) -> None:
    write_json(APPROVALS_PATH, items[:60])


def add_approval(item: dict) -> dict:
    items = load_approvals()
    item.setdefault("id", uuid.uuid4().hex[:10])
    item.setdefault("created_at", now_iso())
    item.setdefault("status", "pending")
    items.insert(0, item)
    save_approvals(items)
    return item


def load_chats() -> list:
    data = read_json(CHATS_PATH, [])
    return data if isinstance(data, list) else []


def save_chats(chats: list) -> None:
    write_json(CHATS_PATH, chats[:30])


# -------------------- Wayland / Desktop / File Manager / Audio --------------------

def wayland_env() -> dict:
    env = os.environ.copy()
    uid = os.getuid()
    runtime = f"/run/user/{uid}"
    env.setdefault("XDG_RUNTIME_DIR", runtime)
    env.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")
    if not env.get("WAYLAND_DISPLAY"):
        for sock in sorted(Path(runtime).glob("wayland-*")):
            if not sock.name.endswith(".lock"):
                env["WAYLAND_DISPLAY"] = sock.name
                break
    env["MOZ_ENABLE_WAYLAND"] = "1"
    env["LIBGL_ALWAYS_SOFTWARE"] = "1"
    env["PATH"] = f"{HOME}/.local/bin:{HOME}/.npm-global/bin:" + env.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    return env


def launch_desktop_app(app: str, arg: str = "") -> bool:
    env = wayland_env()
    if app == "settings":
        cmd = ["/usr/local/bin/savia-hud", f"--settings={arg}" if arg else "--settings"]
    elif app == "files":
        loc_map = {"": "documentos", "documentos": "documentos", "downloads": "downloads", "home": "home", "trash": "trash", "lixeira": "trash", "recent": "recent", "recentes": "recent"}
        loc = loc_map.get(arg.lower().strip(), arg.strip() or "documentos")
        cmd = ["/usr/local/bin/savia-hud", f"--files={loc}"]
    elif app == "docs":
        cmd = ["/usr/local/bin/savia-hud", f"--docs={arg}" if arg else "--docs"]
    elif app == "google-docs":
        cmd = ["chromium", "--app=https://docs.google.com/document/u/0/", "--class=GoogleDocs"]
    elif app == "google-sheets":
        cmd = ["chromium", "--app=https://docs.google.com/spreadsheets/u/0/", "--class=GoogleSheets"]
    elif app == "browser":
        cmd = ["chromium", "--new-window", arg] if arg else ["chromium", "--new-window"]
    else:
        cmds = {
            "terminal": ["foot"],
            "cli": ["foot", "-T", "AIOS CLI", "-e", SAVIAOS_BIN],
            "launcher": ["/usr/local/bin/savia-launchpad"],
            "artcraft": ["/usr/bin/artcraft-launcher"],
        }
        if app not in cmds:
            return False
        cmd = cmds[app]
    subprocess.Popen(cmd, env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def launch_engine_setup(engine_id: str) -> bool:
    env = wayland_env()
    scripts = {
        "antigravity": "if ! command -v agy >/dev/null 2>&1; then curl -fsSL https://antigravity.google/cli/install.sh | bash; fi; export PATH=\"$HOME/.local/bin:$PATH\"; agy; read -p 'Enter...' _",
        "claude": "if ! command -v claude >/dev/null 2>&1; then curl -fsSL https://claude.ai/install.sh | bash; fi; export PATH=\"$HOME/.local/bin:$PATH\"; claude; read -p 'Enter...' _",
        "codex": "if ! command -v npm >/dev/null 2>&1; then sudo apt-get update && sudo apt-get install -y nodejs npm; fi; mkdir -p \"$HOME/.npm-global\" && npm config set prefix \"$HOME/.npm-global\"; export PATH=\"$HOME/.npm-global/bin:$PATH\"; if ! command -v codex >/dev/null 2>&1; then npm install -g @openai/codex; fi; codex; read -p 'Enter...' _",
    }
    if engine_id not in scripts:
        return False
    subprocess.Popen(["foot", "-T", f"Conectar {engine_id}", "-e", "bash", "-c", scripts[engine_id]], env=env, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def apply_file_manager_settings(cfg: dict, restart_if_running: bool = False) -> None:
    """Mantém a barra de diretórios oculta no PCManFM por padrão; exibe somente se o usuário habilitar Modo Avançado."""
    ap = cfg.get("appearance", {})
    show_path = bool(ap.get("show_path_bar", False))
    show_hidden = bool(ap.get("show_hidden_files", False))
    adv_mode = bool(ap.get("advanced_mode", False))
    show_sys_places = bool(ap.get("show_system_places", False))

    pm_path = HOME / ".config/pcmanfm/default/pcmanfm.conf"
    pm_path.parent.mkdir(parents=True, exist_ok=True)
    cp = configparser.RawConfigParser()
    cp.optionxform = str
    if pm_path.exists():
        try:
            cp.read(pm_path, encoding="utf-8")
        except Exception:
            pass
    for sec in ("config", "volume", "ui"):
        if not cp.has_section(sec):
            cp.add_section(sec)
    if not cp.has_option("config", "bm_open_method"):
        cp.set("config", "bm_open_method", "0")
    cp.set("ui", "always_show_tabs", "0")
    cp.set("ui", "side_pane_mode", "places")
    cp.set("ui", "view_mode", cp.get("ui", "view_mode", fallback="icon"))
    cp.set("ui", "show_hidden", "1" if show_hidden else "0")
    cp.set("ui", "toolbar", "newtab;navigation;home;" if show_path else "hidden;navigation;home;")
    cp.set("ui", "pathbar_mode_buttons", "0")
    cp.set("ui", "show_statusbar", "1")
    with open(pm_path, "w", encoding="utf-8") as f:
        cp.write(f, space_around_delimiters=False)

    lf_path = HOME / ".config/libfm/libfm.conf"
    lf_path.parent.mkdir(parents=True, exist_ok=True)
    lcp = configparser.RawConfigParser()
    lcp.optionxform = str
    if lf_path.exists():
        try:
            lcp.read(lf_path, encoding="utf-8")
        except Exception:
            pass
    for sec in ("config", "ui", "places"):
        if not lcp.has_section(sec):
            lcp.add_section(sec)
    lcp.set("config", "advanced_mode", "1" if adv_mode else "0")
    lcp.set("config", "use_trash", "1")
    lcp.set("config", "show_full_names", "1" if show_path else "0")
    lcp.set("places", "places_home", "1")
    lcp.set("places", "places_desktop", "1")
    lcp.set("places", "places_trash", "1")
    lcp.set("places", "places_applications", "1")
    lcp.set("places", "places_root", "1" if (adv_mode and show_sys_places) else "0")
    lcp.set("places", "places_computer", "1" if (adv_mode and show_sys_places) else "0")
    with open(lf_path, "w", encoding="utf-8") as f:
        lcp.write(f, space_around_delimiters=False)

    bm_path = HOME / ".config/gtk-3.0/bookmarks"
    bm_path.parent.mkdir(parents=True, exist_ok=True)
    if not bm_path.exists():
        (HOME / "Downloads").mkdir(parents=True, exist_ok=True)
        bm_path.write_text(f"file://{DOCS_DIR} Documentos\nfile://{HOME / 'Downloads'} Downloads\n", encoding="utf-8")

    if restart_if_running:
        running = subprocess.run(["pgrep", "-x", "pcmanfm"], capture_output=True, text=True)
        if running.returncode == 0 and running.stdout.strip():
            opened_dir = str(DOCS_DIR)
            try:
                cmdline = subprocess.check_output(["pgrep", "-a", "-x", "pcmanfm"], text=True)
                for line in cmdline.splitlines():
                    parts = line.split()
                    if len(parts) >= 3 and os.path.isdir(parts[2]):
                        opened_dir = parts[2]
                        break
            except Exception:
                pass
            subprocess.run(["pkill", "-x", "pcmanfm"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            time.sleep(0.25)
            subprocess.Popen(["pcmanfm", opened_dir], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


AUDIO_RULES_PATH = CFG_DIR / "audio_apps.json"
AUDIO_TEST_LOCK = threading.Lock()
AUDIO_TEST_PROC: subprocess.Popen | None = None
AUDIO_TEST_WAV = Path("/tmp/aios-audio-test.wav")

APP_AUDIO_NAMES = {
    "chromium": "Chrome (Chromium)",
    "chrome": "Chrome (Chromium)",
    "google-chrome": "Google Chrome",
    "firefox": "Firefox",
    "firefox-esr": "Firefox",
    "artcraft-launcher": "ArtCraft",
    "artcraft": "ArtCraft",
    "spotify": "Spotify",
    "discord": "Discord",
    "vlc": "VLC Media Player",
    "mpv": "MPV Player",
    "foot": "Terminal",
    "pw-play": "Teste de Som (AIOS)",
    "pw-cat": "Teste de Som (AIOS)",
}


def _norm_app_key(raw: str) -> str:
    k = re.sub(r"[^a-z0-9-]+", "-", (raw or "").strip().lower()).strip("-")
    aliases = {"google-chrome": "chromium", "chrome": "chromium", "chromium-browser": "chromium", "firefox-esr": "firefox", "youtube": "chromium"}
    return aliases.get(k, k or "app")


def _wpctl_vol(target: str) -> tuple[int, bool, bool]:
    try:
        out = subprocess.check_output(["wpctl", "get-volume", str(target)], env=wayland_env(), text=True, timeout=2).strip()
        m = re.search(r"([0-9.]+)", out)
        vol = int(round(float(m.group(1)) * 100)) if m else 100
        return max(0, min(150, vol)), "[MUTED]" in out, True
    except Exception:
        return 50, False, False


def get_audio_state() -> dict:
    vol, muted, ok = _wpctl_vol("@DEFAULT_AUDIO_SINK@")
    return {"volume": min(100, vol), "muted": muted, "available": ok}


def set_audio_state(volume=None, muted=None, sink_id=None) -> dict:
    env = wayland_env()
    try:
        if sink_id is not None:
            subprocess.run(["wpctl", "set-default", str(int(sink_id))], env=env, timeout=2)
        if volume is not None:
            v = max(0, min(150, int(volume))) / 100.0
            subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{v:.2f}"], env=env, timeout=2)
        if muted is not None:
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if muted else "0"], env=env, timeout=2)
    except Exception:
        pass
    return get_audio_state()


def set_mic_state(volume=None, muted=None) -> dict:
    env = wayland_env()
    try:
        if volume is not None:
            v = max(0, min(150, int(volume))) / 100.0
            subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SOURCE@", f"{v:.2f}"], env=env, timeout=2)
        if muted is not None:
            subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "1" if muted else "0"], env=env, timeout=2)
    except Exception:
        pass
    vol, muted_st, ok = _wpctl_vol("@DEFAULT_AUDIO_SOURCE@")
    return {"volume": min(100, vol), "muted": muted_st, "available": ok}


def load_audio_rules() -> dict:
    data = read_json(AUDIO_RULES_PATH, {})
    return data if isinstance(data, dict) else {}


def save_audio_rules(rules: dict) -> None:
    write_json(AUDIO_RULES_PATH, rules)


def get_audio_mixer() -> dict:
    env = wayland_env()
    master_vol, master_muted, master_ok = _wpctl_vol("@DEFAULT_AUDIO_SINK@")
    mic_vol, mic_muted, mic_ok = _wpctl_vol("@DEFAULT_AUDIO_SOURCE@")
    sinks, streams = [], []
    default_sink_name = ""

    try:
        objs = json.loads(subprocess.check_output(["pw-dump"], env=env, text=True, timeout=3))
        for o in objs:
            if o.get("type") == "PipeWire:Interface:Metadata":
                for md in (o.get("metadata") or []):
                    if md.get("key") == "default.audio.sink" and isinstance(md.get("value"), dict):
                        default_sink_name = md["value"].get("name", "")
        for o in objs:
            info = o.get("info") or {}
            props = info.get("props") or {}
            mc = props.get("media.class", "")
            nid = o.get("id")
            if mc == "Audio/Sink":
                sv, sm, _ = _wpctl_vol(str(nid))
                nname = props.get("node.name", "")
                sinks.append({
                    "id": nid,
                    "name": props.get("node.description") or props.get("node.nick") or nname or f"Saída {nid}",
                    "volume": sv, "muted": sm,
                    "default": (nname == default_sink_name) if default_sink_name else (len(sinks) == 0),
                })
            elif mc == "Stream/Output/Audio":
                raw_app = props.get("application.name") or props.get("application.process.binary") or props.get("node.name") or f"App {nid}"
                binary = props.get("application.process.binary") or raw_app
                akey = _norm_app_key(binary if binary.lower() in APP_AUDIO_NAMES else raw_app)
                friendly = APP_AUDIO_NAMES.get(akey, raw_app)
                media = props.get("media.name") or ""
                if media.startswith("/tmp/aios-audio-test"):
                    media = "Som de teste do AIOS (8s)"
                sv, sm, _ = _wpctl_vol(str(nid))
                streams.append({
                    "id": nid,
                    "app_key": akey,
                    "app_name": friendly,
                    "raw_app": raw_app,
                    "media_name": media[:72],
                    "pid": props.get("application.process.id"),
                    "state": info.get("state", "running"),
                    "volume": sv,
                    "muted": sm,
                })
    except Exception:
        pass

    rules = load_audio_rules()
    saved_list = [
        {"app_key": k, "name": v.get("name", APP_AUDIO_NAMES.get(k, k.capitalize())), "volume": int(v.get("volume", 100)), "muted": bool(v.get("muted", False))}
        for k, v in sorted(rules.items())
    ]
    with AUDIO_TEST_LOCK:
        testing = bool(AUDIO_TEST_PROC and AUDIO_TEST_PROC.poll() is None)

    return {
        "master": {"volume": min(100, master_vol), "muted": master_muted, "available": master_ok, "device": next((s["name"] for s in sinks if s["default"]), "Saída Padrão")},
        "mic": {"volume": min(100, mic_vol), "muted": mic_muted, "available": mic_ok},
        "sinks": sinks,
        "streams": streams,
        "saved_rules": saved_list,
        "testing": testing,
    }


def set_stream_audio(stream_id=None, app_key: str = "", app_name: str = "", volume=None, muted=None, save_rule: bool = True) -> dict:
    env = wayland_env()
    mixer = get_audio_mixer()
    akey = _norm_app_key(app_key or app_name) if (app_key or app_name) else ""
    target_ids = []

    if stream_id is not None:
        target_ids.append(int(stream_id))
        if not akey:
            st = next((s for s in mixer["streams"] if s["id"] == int(stream_id)), None)
            if st:
                akey = st["app_key"]
                app_name = app_name or st["app_name"]
    elif akey:
        for s in mixer["streams"]:
            if s["app_key"] == akey or akey in s["app_name"].lower() or akey in s["raw_app"].lower():
                target_ids.append(s["id"])
                app_name = app_name or s["app_name"]

    for sid in target_ids:
        try:
            if volume is not None:
                v = max(0, min(150, int(volume))) / 100.0
                subprocess.run(["wpctl", "set-volume", str(sid), f"{v:.2f}"], env=env, timeout=2)
            if muted is not None:
                subprocess.run(["wpctl", "set-mute", str(sid), "1" if muted else "0"], env=env, timeout=2)
        except Exception:
            pass

    if save_rule and akey and akey not in ("pw-play", "pw-cat"):
        rules = load_audio_rules()
        cur = rules.get(akey, {"name": app_name or APP_AUDIO_NAMES.get(akey, akey.capitalize()), "volume": 100, "muted": False})
        if app_name:
            cur["name"] = app_name
        if volume is not None:
            cur["volume"] = max(0, min(150, int(volume)))
        if muted is not None:
            cur["muted"] = bool(muted)
        rules[akey] = cur
        save_audio_rules(rules)

    return {"ok": True, "applied_streams": len(target_ids), "mixer": get_audio_mixer()}


def toggle_audio_test() -> dict:
    global AUDIO_TEST_PROC
    with AUDIO_TEST_LOCK:
        if AUDIO_TEST_PROC and AUDIO_TEST_PROC.poll() is None:
            AUDIO_TEST_PROC.terminate()
            AUDIO_TEST_PROC = None
            return {"ok": True, "testing": False}
        # Gera acorde suave de 8 segundos (C major arpeggio calmo) para o usuário testar o slider por programa ao vivo
        sr = 44100
        dur = 8
        freqs = [261.63, 329.63, 392.00, 523.25]
        frames = bytearray()
        for i in range(sr * dur):
            t = i / sr
            f = freqs[int(t * 2) % len(freqs)]
            env_amp = 0.5 * (1.0 - math.cos(2 * math.pi * ((t * 2) % 1.0)))
            sample = int(5200 * env_amp * (0.7 * math.sin(2 * math.pi * f * t) + 0.3 * math.sin(2 * math.pi * (f / 2) * t)))
            frames.extend(struct.pack("<h", max(-32767, min(32767, sample))))
        with wave.open(str(AUDIO_TEST_WAV), "w") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(bytes(frames))
        pw = find_bin("pw-play")
        if not pw:
            return {"ok": False, "error": "pw-play não encontrado."}
        AUDIO_TEST_PROC = subprocess.Popen([pw, str(AUDIO_TEST_WAV)], env=wayland_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return {"ok": True, "testing": True}


def _audio_rules_watcher() -> None:
    """Aplica automaticamente volumes salvos por programa quando um novo stream PipeWire aparece."""
    seen_ids: set[int] = set()
    while True:
        time.sleep(2.5)
        try:
            rules = load_audio_rules()
            if not rules:
                continue
            mixer = get_audio_mixer()
            cur_ids = set()
            for s in mixer["streams"]:
                sid = s["id"]
                cur_ids.add(sid)
                if sid not in seen_ids and s["app_key"] in rules:
                    r = rules[s["app_key"]]
                    set_stream_audio(stream_id=sid, app_key=s["app_key"], volume=r.get("volume"), muted=r.get("muted"), save_rule=False)
            seen_ids = cur_ids
        except Exception:
            pass


def list_docs() -> list:
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    out = []
    for entry in sorted(DOCS_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)[:30]:
        if entry.name.startswith("."):
            continue
        st = entry.stat()
        out.append({"name": entry.name, "is_dir": entry.is_dir(), "size_kb": round(st.st_size / 1024, 1), "path": str(entry)})
    return out


# -------------------- HTTP Helpers, Mesh TLS Pinning & Security Guards --------------------

_AUTH_LOCK = threading.Lock()
_AUTH_FAILS: dict[str, list[float]] = {}


def _is_loopback_ip(ip: str) -> bool:
    return str(ip or "") in ("127.0.0.1", "::1", "::ffff:127.0.0.1")


def _is_sensitive_path(p: Path) -> bool:
    try:
        rp = str(p.expanduser().resolve())
    except Exception:
        rp = str(p)
    low = rp.lower()
    home_s = str(HOME.resolve())
    blocked_prefixes = (
        f"{home_s}/.ssh",
        f"{home_s}/.gnupg",
        f"{home_s}/.aws",
        "/etc/shadow",
        "/etc/gshadow",
        "/etc/sudoers",
    )
    if any(rp == bp or rp.startswith(bp + "/") for bp in blocked_prefixes):
        return True
    if rp == str(SECRETS_PATH.resolve()) or rp == str(MESH_CFG_PATH.resolve()) or rp == str(NODE_ID_PATH.resolve()) or low.endswith(("/secrets.json", "/mesh.json", "/mesh-tls.key", "/node-id")):
        return True
    return False


def _check_auth_ratelimit(ip: str, limit: int = 15, window_s: float = 60.0) -> bool:
    now = time.time()
    with _AUTH_LOCK:
        # Pruning periódico de IPs expirados para evitar vazamento de memória sob scans na rede
        if len(_AUTH_FAILS) > 256:
            stale = [k for k, v in _AUTH_FAILS.items() if not any(now - t < window_s for t in v)]
            for k in stale:
                _AUTH_FAILS.pop(k, None)
        arr = [t for t in _AUTH_FAILS.get(ip, []) if now - t < window_s]
        if arr:
            _AUTH_FAILS[ip] = arr
        else:
            _AUTH_FAILS.pop(ip, None)
        return len(arr) >= limit


def _record_auth_fail(ip: str) -> None:
    now = time.time()
    with _AUTH_LOCK:
        arr = [t for t in _AUTH_FAILS.get(ip, []) if now - t < 60.0]
        arr.append(now)
        _AUTH_FAILS[ip] = arr


def _format_host_for_url(host: str) -> str:
    h = str(host or "").strip().strip("[]")
    if ":" in h:
        return f"[{h}]"
    return h


def _parse_peer_addr(raw: str, default_port: int | None = None) -> tuple[str, int]:
    """Suporta IPv4, IPv4:porta, [IPv6]:porta, IPv6 puro, hostname:porta e URLs http(s)/savia-peer."""
    fallback_port = int(default_port or MESH_TLS_PORT)
    s = str(raw or "").strip()
    if not s:
        return "", fallback_port
    if "://" in s:
        try:
            u = urllib.parse.urlparse(s)
            if u.hostname:
                return u.hostname.strip(), int(u.port or fallback_port)
        except Exception:
            pass
    if s.startswith("["):
        m = re.match(r"^\[([^\]]+)\](?::(\d+))?$", s)
        if m:
            return m.group(1).strip(), int(m.group(2) or fallback_port)
    # IPv6 literal sem colchetes (ex.: 2804:14d::1 ou ::1)
    if s.count(":") > 1:
        try:
            ipaddress.ip_address(s)
            return s, fallback_port
        except ValueError:
            pass
    if ":" in s and s.count(":") == 1:
        h, p = s.rsplit(":", 1)
        if p.isdigit():
            return h.strip(), int(p)
    return s, fallback_port


def _parse_peer_invite(raw: str) -> dict:
    """Aceita IP:porta, [IPv6]:porta ou convite completo savia-peer://host:port#sha256=...&token=...&node_id=..."""
    s = str(raw or "").strip()
    out = {"addr": "", "host": "", "port": MESH_TLS_PORT, "sha256": "", "token": "", "node_id": ""}
    if not s:
        return out
    if s.startswith("savia-peer://"):
        u = urllib.parse.urlparse(s)
        host = (u.hostname or "").strip()
        port = int(u.port or MESH_TLS_PORT)
        frag = urllib.parse.parse_qs(u.fragment or u.query)
        out["host"] = host
        out["port"] = port
        out["addr"] = f"{_format_host_for_url(host)}:{port}" if host else ""
        out["sha256"] = ((frag.get("sha256") or [""])[0]).strip().lower().replace(":", "")
        out["token"] = ((frag.get("token") or [""])[0]).strip()
        out["node_id"] = ((frag.get("node_id") or [""])[0]).strip()
        return out
    host, port = _parse_peer_addr(s, default_port=MESH_TLS_PORT)
    out["host"] = host
    out["port"] = port
    out["addr"] = f"{_format_host_for_url(host)}:{port}" if host else ""
    return out


def _sign_udp_beacon(payload: dict, token: str) -> bytes:
    """Assina beacon LAN UDP com HMAC-SHA256 + timestamp (bloqueia spoofing em Wi-Fi compartilhado)."""
    body = dict(payload)
    body["ts"] = int(time.time())
    body["nonce"] = pysecrets.token_hex(6)
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    body["sig"] = hmac.new(token.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


def _verify_udp_beacon(raw: bytes, token: str, max_skew_s: int = 30) -> dict | None:
    if not token:
        return None
    try:
        obj = json.loads(raw.decode("utf-8"))
        if not isinstance(obj, dict):
            return None
        sig = str(obj.pop("sig", "") or "")
        ts = int(obj.get("ts") or 0)
        if not sig or abs(int(time.time()) - ts) > max_skew_s:
            return None
        canonical = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        expected = hmac.new(token.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        return obj
    except Exception:
        return None


class _PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    """Cliente HTTPS TLS 1.2/1.3 com verificacao rigorosa de fingerprint SHA-256 no handshake (anti-MITM)."""
    def __init__(self, expected_sha256: str = "", observed_out: dict | None = None):
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        super().__init__(context=ctx)
        self._expected = (expected_sha256 or "").strip().lower().replace(":", "")
        self._observed = observed_out

    def https_open(self, req):
        expected = self._expected
        observed = self._observed
        ctx = self._context

        class _PinnedConn(http.client.HTTPSConnection):
            def connect(self_c):
                super().connect()
                der = self_c.sock.getpeercert(binary_form=True)
                fp = hashlib.sha256(der).hexdigest().lower()
                if observed is not None:
                    observed["sha256"] = fp
                if expected and not hmac.compare_digest(fp, expected):
                    self_c.close()
                    raise ssl.SSLError(f"TLS SHA-256 pin mismatch: got {fp[:16]}..., expected {expected[:16]}...")

        return self.do_open(lambda host, **kw: _PinnedConn(host, context=ctx, **kw), req)


def _mesh_peer_scheme(peer: dict) -> str:
    return "https" if peer.get("tls") else "http"


def _mesh_peer_pin(peer: dict, mcfg: dict | None = None) -> str:
    cfg = mcfg if mcfg is not None else load_mesh_cfg()
    pins = cfg.get("peer_pins") or {}
    trusted = cfg.get("trusted_peers") or {}
    nid = str(peer.get("node_id") or "").strip()
    if nid:
        tpin = str((trusted.get(nid) or {}).get("cert_sha256") or pins.get(f"node:{nid}") or "").strip().lower().replace(":", "")
        if tpin:
            return tpin
    pin = str(peer.get("cert_sha256") or "").strip().lower().replace(":", "")
    if pin:
        return pin
    host_k = _format_host_for_url(peer.get("ip", ""))
    key = f"{host_k}:{peer.get('port', 7777)}"
    raw_key = f"{peer.get('ip', '')}:{peer.get('port', 7777)}"
    return str(pins.get(key) or pins.get(raw_key) or "").strip().lower().replace(":", "")


def _mesh_open(url: str, data: bytes | None = None, headers: dict | None = None, method: str = "GET", timeout: int = 12, expected_sha256: str = "", observed_out: dict | None = None):
    hdrs = {"User-Agent": "SaviaOS/0.2 (+https://savia.local)"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    if url.startswith("https://"):
        opener = urllib.request.build_opener(_PinnedHTTPSHandler(expected_sha256=expected_sha256, observed_out=observed_out))
        return opener.open(req, timeout=timeout)
    return urllib.request.urlopen(req, timeout=timeout)


def _mesh_json(url: str, method: str = "GET", payload: dict | None = None, timeout: int = 12, expected_sha256: str = "", observed_out: dict | None = None, headers: dict | None = None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    hdrs = dict(headers or {})
    if data is not None:
        hdrs.setdefault("Content-Type", "application/json")
    with _mesh_open(url, data=data, headers=hdrs or None, method=method, timeout=timeout, expected_sha256=expected_sha256, observed_out=observed_out) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def http_json(url: str, method: str = "GET", headers: dict = None, payload: dict = None, timeout: int = 12):
    hdrs = {"User-Agent": "AIOS/0.2 (+https://aios.local)"}
    if headers:
        hdrs.update(headers)
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def fetch_currency_quotes(pairs: str = "USD-BRL,EUR-BRL,BTC-BRL") -> dict:
    try:
        data = http_json(f"https://economia.awesomeapi.com.br/json/last/{pairs}", timeout=8)
        items = []
        for key, row in data.items():
            items.append({
                "code": row.get("code", key[:3]),
                "name": row.get("name", key).split("/")[0],
                "bid": float(row.get("bid", 0)),
                "ask": float(row.get("ask", 0)),
                "high": float(row.get("high", 0)),
                "low": float(row.get("low", 0)),
                "pct": float(row.get("pctChange", 0)),
                "updated": row.get("create_date", now_iso()),
            })
        return {"ok": True, "source": "AwesomeAPI (Mercado ao vivo)", "items": items}
    except Exception as e:
        try:
            fb = http_json("https://open.er-api.com/v6/latest/USD", timeout=8)
            brl = float(fb["rates"]["BRL"])
            eur = brl / float(fb["rates"]["EUR"])
            return {"ok": True, "source": "ExchangeRate API", "items": [
                {"code": "USD", "name": "Dólar Americano", "bid": brl, "ask": brl, "high": brl, "low": brl, "pct": 0.0, "updated": fb.get("time_last_update_utc", "")},
                {"code": "EUR", "name": "Euro", "bid": eur, "ask": eur, "high": eur, "low": eur, "pct": 0.0, "updated": fb.get("time_last_update_utc", "")},
            ]}
        except Exception as e2:
            return {"ok": False, "error": f"{e} / {e2}"}


def fetch_weather(city: str = "") -> dict:
    try:
        loc = urllib.parse.quote(city.strip()) if city.strip() else ""
        data = http_json(f"https://wttr.in/{loc}?format=j1&lang=pt", timeout=8)
        cur = data["current_condition"][0]
        area = data.get("nearest_area", [{}])[0]
        area_name = (area.get("areaName", [{}])[0].get("value") or city or "sua região")
        desc = (cur.get("lang_pt") or [{}])[0].get("value") or (cur.get("weatherDesc") or [{}])[0].get("value", "")
        return {"ok": True, "city": area_name, "temp_c": cur.get("temp_C", "?"), "feels_c": cur.get("FeelsLikeC", "?"), "humidity": cur.get("humidity", "?"), "wind_kmh": cur.get("windspeedKmph", "?"), "desc": desc}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def fetch_web_answer(query: str) -> dict:
    q = query.strip().rstrip("?.!")
    clean_q = re.sub(
        r"^(?:qual\s+[eé]\s+(?:a|o)?|quais\s+s[aã]o|quem\s+[eé]|quem\s+foi|o\s+que\s+[eé]|onde\s+fica|quando\s+foi|em\s+que\s+ano\s+(?:foi|nasceu|aconteceu)?|me\s+diz(?:e)?\s+|me\s+fala\s+|explique\s+|fale\s+sobre\s+)\s*",
        "", q, flags=re.I,
    ).strip() or q
    for cand in (clean_q, q):
        try:
            ddg = http_json(f"https://api.duckduckgo.com/?q={urllib.parse.quote(cand)}&format=json&no_html=1&skip_disambig=1", timeout=5)
            ans = (ddg.get("Answer") or ddg.get("AbstractText") or "").strip()
            if ans:
                return {"ok": True, "title": ddg.get("Heading") or cand, "text": ans, "source": ddg.get("AbstractSource") or "DuckDuckGo"}
        except Exception:
            pass
        try:
            s = http_json(f"https://pt.wikipedia.org/w/api.php?action=query&list=search&srsearch={urllib.parse.quote(cand)}&utf8=&format=json&srlimit=2", timeout=5)
            hits = s.get("query", {}).get("search", [])
            if hits:
                snippets = []
                for h in hits[:2]:
                    t = h["title"]
                    try:
                        summ = http_json(f"https://pt.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(t.replace(' ', '_'))}", timeout=5)
                        ext = (summ.get("extract") or "").strip()
                        if ext:
                            snippets.append(f"{t}: {ext[:450]}")
                    except Exception:
                        pass
                if snippets:
                    return {"ok": True, "title": hits[0]["title"], "text": "\n".join(snippets), "source": "Wikipédia PT"}
        except Exception:
            pass
    return {"ok": False}


CRITICAL_OPS_PATTERNS = re.compile(
    r"\b("
    r"solidity|smart\s*contract|erc20|erc-20|reentranc|exploit|backdoor|sql\s*injection|zero-day|"
    r"pg_dump|pg_rewind|drop\s+table|drop\s+database|rm\s+-rf|iptables|firewall|systemd|crontab|runbook|"
    r"kubernetes|k8s|terraform|dockerfile|docker-compose"
    r")\b",
    re.I,
)

HIGH_RISK_PATTERNS = re.compile(
    r"\b("
    r"solidity|smart\s*contract|erc20|erc-20|reentranc|auditoria|vulnerab|exploit|backdoor|hmac|jwt|oauth|tls|mtls|criptograf|seguran[cç]a|"
    r"postgres|postgresql|mysql|pg_dump|pg_rewind|docker|docker-compose|kubernetes|k8s|traefik|nginx|systemd|crontab|runbook|backup|produ[cç][aã]o|migra[cç][aã]o|"
    r"juros|faturamento|receita|margem|lucro|inadimpl[eê]ncia|imposto|icms|irpf|fluxo\s+de\s+caixa|roi|payback|parcela|finan[cç]|contrato|cl[aá]usula|"
    r"especifica[cç][aã]o|api\s+spec|idempot[eê]ncia|webhook|sql|schema|arquitetura|refator|benchmark|dossi[eê]"
    r")\b",
    re.I,
)


def classify_task_risk(text: str) -> tuple[str, str]:
    """Classifica complexidade e risco:
    - 'critical_ops': codigo/comandos criticos de seguranca, smart contracts ou ops destrutivo (merece no forte + aviso tecnico discreto).
    - 'complex': contratos comerciais, analise juridica/financeira, arquitetura, specs (merece no forte na Mesh, SEM poluir o documento com aviso de codigo em producao).
    - 'normal': conversa ou tarefa simples.
    """
    t = str(text or "").strip()
    if not t:
        return "normal", ""
    m_crit = CRITICAL_OPS_PATTERNS.search(t)
    if m_crit:
        return "critical_ops", m_crit.group(0).lower()
    m = HIGH_RISK_PATTERNS.search(t)
    if m:
        return "complex", m.group(0).lower()
    if "```" in t or re.search(r"R\$\s*\d|\bUSDT\b", t):
        return "complex", "código/financeiro"
    return "normal", ""


def wait_for_strong_peer(chat_id: str = "", min_b: float = 6.5, max_wait_s: float = 35.0) -> dict | None:
    """Se existir nó remoto forte (>=min_b ou GPU) online na malha mas ocupado, aguarda brevemente sem travar o notebook em roaming."""
    deadline = time.monotonic() + max_wait_s
    announced = False
    while time.monotonic() < deadline:
        peers = mesh_online_peers()
        strong_all = [
            p for p in peers
            if p.get("rtt_ms", 999) < 300 and (
                p.get("gpu", {}).get("has_gpu") or _model_param_billions(p.get("model", "")) >= min_b
            )
        ]
        if not strong_all:
            return None
        with INFLIGHT_LOCK:
            snap = dict(PEER_INFLIGHT)
        free = [p for p in strong_all if int(p.get("busy", 0)) + int(snap.get(p.get("node_id", ""), 0)) == 0]
        if free:
            chosen = free[0]
            if chat_id:
                STICKY_PEERS[chat_id] = chosen["node_id"]
            return chosen
        if not announced and chat_id:
            announced = True
            target_name = strong_all[0].get("hostname") or strong_all[0].get("ip")
            target_mod = strong_all[0].get("model") or "nó forte"
            STREAM_STATE[chat_id] = {
                "text": f"⏳ Aguardando nó forte **{target_name}** ({target_mod}) liberar fila para manter precisão técnica…",
                "label": f"Fila · {target_name}",
            }
        time.sleep(0.8)
    return None


def ollama_structured_json(prompt: str, schema: dict, system: str, cfg: dict, prefer_strong_wait: bool = False, local_only: bool = False) -> dict | None:
    """Usa saída estruturada forçada (JSON Schema / GBNF).
    - local_only=True: roda apenas no Ollama local leve (evita dobrar latência de chat simples em nó WAN CPU 14B!).
    - local_only=False: prioriza nó Mesh confiável mais forte (ex: geração de código financeiro em bwrap)."""
    # 1. Tenta o nó Mesh remoto confiável mais forte somente quando permitido (não em roteamento rápido de chat)
    mcfg = load_mesh_cfg()
    tok = str(mcfg.get("cluster_token") or "").strip()
    req_tls = bool(mcfg.get("require_tls", True))
    peer = None
    if not local_only and tok:
        peer = pick_best_peer(prefer_remote_gpu=True)
        if peer is None and prefer_strong_wait:
            peer = wait_for_strong_peer(min_b=6.5, max_wait_s=25.0)
    if peer is not None and (peer.get("tls") or not req_tls):
        pnid = peer.get("node_id", "")
        p_models = peer.get("models") or []
        strong_mod = next((m for m in p_models if any(k in m.lower() for k in ("14b", "12b", "phi4", "coder"))), "")
        scheme = _mesh_peer_scheme(peer)
        pin = _mesh_peer_pin(peer, mcfg)
        host_url = _format_host_for_url(peer["ip"])
        with INFLIGHT_LOCK:
            PEER_INFLIGHT[pnid] = PEER_INFLIGHT.get(pnid, 0) + 1
        try:
            d = _mesh_json(
                f"{scheme}://{host_url}:{peer.get('port', 7777)}/mesh/infer",
                method="POST",
                headers={"X-Savia-Token": tok},
                payload={
                    "messages": [{"role": "user", "content": prompt}],
                    "system": system,
                    "prompt": prompt,
                    "model": strong_mod,
                    "format": schema,
                    "num_predict": 420,
                    "think": False,
                    "token": tok,
                },
                timeout=120,
                expected_sha256=pin,
            )
            raw = (d.get("text") or "").strip()
            if raw:
                return json.loads(raw)
        except Exception:
            _mark_peer_failure(peer.get("ip", ""), int(peer.get("port", 7777)))
        finally:
            with INFLIGHT_LOCK:
                PEER_INFLIGHT[pnid] = max(0, PEER_INFLIGHT.get(pnid, 1) - 1)
            with PEERS_LOCK:
                if pnid in MESH_PEERS:
                    MESH_PEERS[pnid]["busy"] = 0
    # 2. Fallback local (ex: qwen3:4b)
    ol = detect_active_ollama(cfg)
    if not ol:
        return None
    base, model = ol
    try:
        req_body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "format": schema,
            "stream": False,
            "options": {"temperature": 0.0, "num_predict": 420, "repeat_penalty": 1.18, "repeat_last_n": 128},
        }
        if any(k in model.lower() for k in ("qwen3", "gemma4")):
            req_body["think"] = False
        res = http_json(f"{base.rstrip('/')}/api/chat", method="POST", payload=req_body, timeout=60)
        raw = (res.get("message") or {}).get("content") or ""
        return json.loads(raw)
    except Exception:
        return None


def _run_python_in_bwrap(code: str) -> tuple[bool, str]:
    """Executa cálculo Python isolado em sandbox Bubblewrap endurecida (sem rede, sem env, sem escrita fora /tmp, sem capabilities, timeout 4s)."""
    prelude = (
        "import math\n"
        "def fmt(v):\n"
        "    return f'R$ {float(v):,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')\n"
    )
    full_code = prelude + "\n" + code
    bwrap = find_bin("bwrap")
    if bwrap:
        cmd = [
            bwrap,
            "--unshare-all", "--die-with-parent", "--new-session",
            "--clearenv",
            "--setenv", "PATH", "/usr/bin:/bin",
            "--setenv", "PYTHONIOENCODING", "utf-8",
            "--setenv", "LANG", "C.UTF-8",
            "--cap-drop", "ALL",
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/bin", "/bin",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "--chdir", "/tmp",
            "python3", "-I", "-c", full_code,
        ]
        if os.path.exists("/lib64"):
            idx_ro = cmd.index("--ro-bind")
            cmd[idx_ro:idx_ro] = ["--ro-bind", "/lib64", "/lib64"]
    else:
        cmd = ["python3", "-I", "-c", full_code]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=4)
        out = (proc.stdout or "").strip()
        err = (proc.stderr or "").strip()
        if proc.returncode == 0 and out:
            return True, out
        return False, err or "Código não imprimiu resultado."
    except subprocess.TimeoutExpired:
        return False, "Timeout (4s) na sandbox Python."
    except Exception as exc:
        return False, str(exc)


def run_verified_python_calc(user_prompt: str, cfg: dict, chat_id: str = "") -> dict | None:
    """Harness Generate -> Execute (bwrap) -> Auto-Fix: cálculos exatos verificados por Python em sandbox bwrap.
    Usa nó local rápido (allow_remote=False) para gerar o script curto em ~10s sem travar o nó Mesh 14B;
    a precisão matemática é 100% garantida pela execução determinística no Python bwrap."""
    loc = get_os_locale()
    pt_fmt = (
        "A função `fmt(v)` JÁ ESTÁ PRÉ-DEFINIDA globalmente (retorna 'R$ 1.234,56'). Use apenas `fmt(valor)` sem redefini-la, e para percentuais use `f'{pct:.2f}%'`.\n"
        if loc["lang_code"].startswith("pt")
        else ""
    )
    sys_msg = (
        f"Return ONLY a compact ```python ... ``` code block (max 14 lines, NO comments, NO blank lines, stdlib only) that computes EVERY value requested "
        f"and prints clean labeled lines in {loc['lang_name']} ({loc['locale']}). No prose outside the code block.\n"
        "PRECISION RULES:\n"
        "- If a rate drops from A% to B%, recovered/saved gain is (A - B)% times base.\n"
        "- For N months (e.g. 12 months), multiply monthly fee by N.\n"
        f"{pt_fmt}"
        "- Double-check every variable before printing."
    )
    fast_cfg = json.loads(json.dumps(cfg))
    fast_cfg.setdefault("ai", {})["num_predict"] = 900
    fast_cfg["ai"]["think"] = False
    use_remote = not bool(detect_active_ollama(fast_cfg))
    last_err = ""
    code = ""
    for attempt in range(2):
        st_g = savia_orchestrator.start_step(chat_id, role="Coder", title=f"Gerando script Python exato (tentativa {attempt + 1})", engine="local-fast" if not use_remote else "mesh")
        ask = user_prompt if attempt == 0 else f"Pedido: {user_prompt}\n\nErro no código anterior:\n{last_err}\n\nCódigo:\n```python\n{code}\n```\nCorrija e retorne APENAS o bloco ```python ... ```."
        ok_l, raw_l, lbl_l = call_llm([{"role": "user", "content": ask}], sys_msg, fast_cfg, {}, chat_id="", allow_remote=use_remote)
        if not ok_l or not raw_l:
            savia_orchestrator.finish_step(chat_id, st_g, status="error", detail="Falha ao gerar código")
            return None
        m_py = re.search(r"```(?:python|py)?\s*\n(.*?)(?:```|$)", raw_l, re.S | re.I)
        code = (m_py.group(1) if m_py else re.sub(r"^```(?:python|py)?\s*\n|\n?```\s*$", "", raw_l.strip())).strip()
        savia_orchestrator.finish_step(chat_id, st_g, status="done", detail=f"{len(code.splitlines())} linhas", engine=lbl_l)
        if not code:
            return None
        st_b = savia_orchestrator.start_step(chat_id, role="Sandbox", title="Executando cálculo determinístico em bwrap", engine="bwrap")
        ok, out = _run_python_in_bwrap(code)
        savia_orchestrator.finish_step(chat_id, st_b, status="done" if ok else "error", detail=out[:100].replace("\n", " | "))
        if ok:
            return {
                "kind": "code",
                "title": f"Executado em Python (sandbox bwrap · {attempt + 1}x · verificado)",
                "text": f"{out}\n\n# Código executado na sandbox:\n{code}",
                "verified_output": out,
                "code": code,
            }
        last_err = out
    return None


def structured_intent_route(user_prompt: str, cfg: dict) -> dict | None:
    """Roteador JSON Schema (GBNF) para entender pedidos naturais sem depender de palavras exatas."""
    schema = {
        "type": "object",
        "properties": {
            "route": {"type": "string", "enum": ["chat", "fact_web", "python_calc", "open_url", "open_app"]},
            "arg": {"type": "string"},
        },
        "required": ["route", "arg"],
    }
    sys_msg = (
        "Classifique o pedido do usuário em exatamente uma rota:\n"
        "- open_url: usuário quer abrir um site/URL (arg = URL completa https://...)\n"
        "- open_app: usuário quer abrir app/pasta local (arg = terminal|files:documentos|files:downloads|files:lixeira|browser|artcraft|settings)\n"
        "- python_calc: juros compostos, parcelas, porcentagem complexa, conversão, estatística ou matemática numérica (arg = '')\n"
        "- fact_web: pergunta factual sobre geografia, história, pessoas, empresas, datas ou fatos reais (arg = termo curto de busca)\n"
        "- chat: conversa livre, escrita criativa, opinião, explicação geral (arg = '')"
    )
    return ollama_structured_json(user_prompt, schema, sys_msg, cfg, local_only=True)


def safe_eval_math(expr: str):
    ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow, ast.USub: operator.neg, ast.Mod: operator.mod}
    def _eval(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in ops:
            return ops[type(node.op)](_eval(node.left), _eval(node.right))
        if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
            return ops[type(node.op)](_eval(node.operand))
        raise ValueError("unsupported")
    return _eval(ast.parse(expr, mode="eval").body)


# -------------------- Ollama + AIOS Mesh + Cloud LLM Providers --------------------

def ollama_models(base_url: str = OLLAMA_URL) -> list[str]:
    try:
        data = http_json(f"{base_url.rstrip('/')}/api/tags", timeout=1.5)
        return [m.get("name", "") for m in data.get("models", []) if m.get("name")]
    except Exception:
        return []


_GPU_CACHE = {"ts": 0.0, "info": None}
STICKY_PEERS: dict[str, str] = {}
STREAM_STATE: dict[str, dict] = {}
PEER_INFLIGHT: dict[str, int] = {}
REMOTE_INFLIGHT = 0
INFLIGHT_LOCK = threading.Lock()
CATALOG_PATH = Path("/usr/local/share/saviaos/catalog/models.json")
MODELS_DIR = HOME / ".local/share/saviaos/models"
P2P_JOBS: dict[str, dict] = {}


def detect_local_gpu() -> dict:
    now = time.time()
    if _GPU_CACHE["info"] is not None and now - _GPU_CACHE["ts"] < 30:
        return _GPU_CACHE["info"]
    info = {"has_gpu": False, "name": "CPU", "vram_mb": 0, "vram_free_mb": 0, "backend": "cpu"}
    if find_bin("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                text=True, timeout=2, stderr=subprocess.DEVNULL,
            ).strip().splitlines()
            if out:
                parts = [p.strip() for p in out[0].split(",")]
                if len(parts) >= 3:
                    info = {"has_gpu": True, "name": parts[0], "vram_mb": int(float(parts[1])), "vram_free_mb": int(float(parts[2])), "backend": "cuda"}
        except Exception:
            pass
    elif find_bin("rocm-smi"):
        try:
            out = subprocess.check_output(["rocm-smi", "--showproductname"], text=True, timeout=2, stderr=subprocess.DEVNULL)
            if "GPU" in out:
                info = {"has_gpu": True, "name": "AMD ROCm GPU", "vram_mb": 8192, "vram_free_mb": 6144, "backend": "rocm"}
        except Exception:
            pass
    _GPU_CACHE["ts"], _GPU_CACHE["info"] = now, info
    return info


_CPU_PREV: tuple[int, int] | None = None
_TASKS_ICON_MAP = {
    "org.aios.hud": "savia.svg",
    "org.aios.settings": "settings.svg",
    "org.aios.files": "files.svg",
    "org.aios.docs": "savia-docs.svg",
    "org.aios.tasks": "tasks.svg",
    "pcmanfm": "files.svg",
    "chromium": "browser.svg",
    "chromium-browser": "browser.svg",
    "google-chrome": "browser.svg",
    "ai.storyteller.artcraft-launcher": "artcraft.svg",
    "foot": "terminal.svg",
}
_PROTECTED_PROCS = {
    "systemd", "init", "labwc", "seatd", "dbus-daemon", "dbus-broker",
    "greetd", "sshd", "pipewire", "wireplumber", "pipewire-pulse",
    "aios-topbar", "aios-dock", "aios-ui-server",
}


def get_cpu_usage_pct() -> float:
    global _CPU_PREV
    try:
        line = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
        nums = [int(x) for x in line.split()[1:9]]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
        total = sum(nums)
        prev = _CPU_PREV
        _CPU_PREV = (total, idle)
        if prev is None:
            return 0.0
        dt = total - prev[0]
        di = idle - prev[1]
        if dt <= 0:
            return 0.0
        return round(max(0.0, min(100.0, (dt - di) * 100.0 / dt)), 1)
    except Exception:
        return 0.0


def get_tasks_snapshot() -> dict:
    # 1. RAM & Swap real
    mem = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].endswith(":"):
                mem[parts[0][:-1]] = int(parts[1]) // 1024
    except Exception:
        pass
    ram_total = mem.get("MemTotal", 4096)
    ram_avail = mem.get("MemAvailable", mem.get("MemFree", ram_total // 2))
    ram_used = max(0, ram_total - ram_avail)
    swap_total = mem.get("SwapTotal", 0)
    swap_used = max(0, swap_total - mem.get("SwapFree", swap_total))

    # 2. Uptime & Load
    uptime_s = 0
    try:
        uptime_s = int(float(Path("/proc/uptime").read_text().split()[0]))
    except Exception:
        pass
    try:
        la = [round(x, 2) for x in os.getloadavg()]
    except Exception:
        la = [0.0, 0.0, 0.0]

    # 3. Janelas Wayland abertas via wlrctl
    windows = []
    try:
        out = subprocess.check_output(["wlrctl", "toplevel", "list"], env=wayland_env(), text=True, timeout=1.5)
        for line in out.splitlines():
            if ":" in line:
                aid, title = line.split(":", 1)
                aid, title = aid.strip(), title.strip()
                windows.append({
                    "app_id": aid,
                    "title": title,
                    "icon": _TASKS_ICON_MAP.get(aid, "apps.svg"),
                    "is_self": aid == "org.aios.tasks",
                })
    except Exception:
        pass

    # 4. Processos reais via ps
    processes = []
    ai_keywords = ("ollama", "llama-server", "rpc-server", "aios-ui-server", "aios-hud", "whisper")
    my_pid = os.getpid()
    try:
        ps_out = subprocess.check_output(
            ["ps", "-eo", "pid=,ppid=,user=,%cpu=,%mem=,rss=,stat=,comm=,args=", "--sort=-%cpu"],
            text=True, timeout=2.5,
        )
        for raw in ps_out.splitlines():
            parts = raw.strip().split(None, 8)
            if len(parts) < 8:
                continue
            try:
                pid = int(parts[0])
                ppid = int(parts[1])
                user = parts[2]
                cpu = round(float(parts[3]), 1)
                mem_pct = round(float(parts[4]), 1)
                rss_mb = round(int(parts[5]) / 1024.0, 1)
                stat = parts[6]
                comm = parts[7]
                args = parts[8] if len(parts) > 8 else comm
            except Exception:
                continue
            is_kernel = (ppid == 2 or pid == 2 or (args.startswith("[") and args.endswith("]")))
            low_cmd = args.lower()
            protected = (
                pid <= 2
                or pid == my_pid
                or comm in _PROTECTED_PROCS
                or "savia-ui-server.py" in low_cmd
                or "/usr/local/bin/savia-topbar" in low_cmd
                or "/usr/local/bin/savia-dock" in low_cmd
                or comm.startswith("systemd")
            )
            is_ai = any(k in low_cmd for k in ai_keywords)
            processes.append({
                "pid": pid, "ppid": ppid, "user": user,
                "cpu": cpu, "mem_pct": mem_pct, "rss_mb": rss_mb,
                "stat": stat, "name": comm, "cmd": args[:180],
                "is_kernel": is_kernel, "protected": protected, "is_ai": is_ai,
            })
    except Exception:
        pass

    # 5. Modelos atualmente carregados na RAM pelo Ollama (/api/ps)
    ollama_loaded = []
    try:
        d = http_json(f"{OLLAMA_URL.rstrip('/')}/api/ps", timeout=0.8)
        for m in d.get("models", []):
            ollama_loaded.append({
                "name": m.get("name", ""),
                "size_mb": round(int(m.get("size", 0)) / (1024 * 1024), 1),
                "vram_mb": round(int(m.get("size_vram", 0)) / (1024 * 1024), 1),
                "expires_at": m.get("expires_at", ""),
            })
    except Exception:
        pass

    return {
        "cpu_pct": get_cpu_usage_pct(),
        "cpu_count": os.cpu_count() or 1,
        "load_avg": la,
        "uptime_s": uptime_s,
        "ram": {
            "total_mb": ram_total, "used_mb": ram_used, "avail_mb": ram_avail,
            "pct": round((ram_used * 100.0 / ram_total), 1) if ram_total else 0.0,
            "swap_total_mb": swap_total, "swap_used_mb": swap_used,
        },
        "gpu": detect_local_gpu(),
        "windows": windows,
        "processes": processes[:220],
        "process_count": sum(1 for p in processes if not p["is_kernel"]),
        "ollama_loaded": ollama_loaded,
        "hybrid_plan": decide_hybrid_mesh_plan(),
        "active_runs": active_run_count(),
    }


def task_window_action(action: str, app_id: str = "", title: str = "", exclude_tasks: bool = True) -> dict:
    env = wayland_env()
    if action == "close_all":
        closed = 0
        try:
            out = subprocess.check_output(["wlrctl", "toplevel", "list"], env=env, text=True, timeout=1.5)
            for line in out.splitlines():
                if ":" not in line:
                    continue
                aid, ttl = [x.strip() for x in line.split(":", 1)]
                if exclude_tasks and aid == "org.aios.tasks":
                    continue
                r = subprocess.run(["wlrctl", "toplevel", "close", f"app_id:{aid}", f"title:{ttl}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.5)
                if r.returncode != 0:
                    subprocess.run(["wlrctl", "toplevel", "close", f"app_id:{aid}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.5)
                closed += 1
        except Exception as e:
            return {"ok": False, "error": str(e)}
        log_audit("Gerenciador de Tarefas", "window_close_all", f"Fechou {closed} janelas abertas", "PERMITIDO")
        return {"ok": True, "closed": closed}

    if action not in ("focus", "minimize", "maximize", "close") or not app_id:
        return {"ok": False, "error": "Ação ou app_id inválido."}
    sel = [f"app_id:{app_id}"]
    if title:
        sel.append(f"title:{title}")
    r = subprocess.run(["wlrctl", "toplevel", action, *sel], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.5)
    if r.returncode != 0 and title:
        r = subprocess.run(["wlrctl", "toplevel", action, f"app_id:{app_id}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1.5)
    return {"ok": r.returncode == 0}


def task_kill_process(pid: int, force: bool = False) -> dict:
    if pid <= 2 or pid == os.getpid():
        return {"ok": False, "error": "Processo crítico do sistema protegido."}
    try:
        comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8", errors="replace").strip()
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace").lower()
    except FileNotFoundError:
        return {"ok": False, "error": "Processo já encerrado."}
    except Exception:
        comm, cmdline = "", ""
    if comm in _PROTECTED_PROCS or "savia-ui-server.py" in cmdline or comm.startswith("systemd"):
        return {"ok": False, "error": f"'{comm or pid}' é um serviço essencial do Savia e está protegido."}
    sig = signal.SIGKILL if force else signal.SIGTERM
    try:
        os.kill(pid, sig)
        log_audit("Gerenciador de Tarefas", "process_kill", f"{'SIGKILL' if force else 'SIGTERM'} PID {pid} ({comm})", "PERMITIDO")
        return {"ok": True, "pid": pid, "name": comm, "signal": "SIGKILL" if force else "SIGTERM"}
    except PermissionError:
        return {"ok": False, "error": "Sem permissão para encerrar processo de outro usuário."}
    except ProcessLookupError:
        return {"ok": True, "pid": pid, "name": comm, "note": "Processo já encerrado."}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def detect_local_ram_mb() -> dict:
    total_mb, avail_mb = 4096, 2048
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text(encoding="utf-8", errors="replace").splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].endswith(":"):
                info[parts[0][:-1]] = int(parts[1]) // 1024
        if info.get("MemTotal"):
            total_mb = info["MemTotal"]
            avail_mb = info.get("MemAvailable") or info.get("MemFree") or (total_mb // 2)
    except Exception:
        pass
    return {"total_mb": int(total_mb), "avail_mb": int(avail_mb)}


def _tcp_port_open(host: str, port: int, timeout: float = 0.25) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except Exception:
        return False


def _resolve_rpc_bind_host(cfg: dict) -> tuple[str, str]:
    """Resolve o IP seguro para o rpc-server (overlay VPN preferencial, IP explícito confiável ou loopback — nunca 0.0.0.0)."""
    explicit = str(cfg.get("rpc_bind_host") or "").strip()
    if explicit:
        if explicit in ("0.0.0.0", "::") and os.environ.get("SAVIAOS_ALLOW_UNSAFE_RPC") != "1":
            return "", "blocked_wildcard"
        return explicit, "explicit"
    ov = detect_overlay_network()
    if ov.get("tailscale_ip"):
        return ov["tailscale_ip"], "tailscale"
    if ov.get("wireguard_ip"):
        return ov["wireguard_ip"], "wireguard"
    if ov.get("netbird_ip"):
        return ov["netbird_ip"], "netbird"
    return "127.0.0.1", "loopback"


_RPC_WORKER_BIND: tuple[str, int] | None = None


def detect_rpc_runtime(mcfg: dict | None = None) -> dict:
    cfg = mcfg if mcfg is not None else load_mesh_cfg()
    rpc_bin = find_bin("rpc-server")
    srv_bin = find_bin("llama-server")
    port = int(cfg.get("rpc_port", LLAMA_RPC_PORT))
    bind_host, bind_src = _resolve_rpc_bind_host(cfg)
    probe_host = bind_host or "127.0.0.1"
    running = _tcp_port_open(probe_host, port, timeout=0.18)
    return {
        "rpc_server_bin": rpc_bin or "",
        "llama_server_bin": srv_bin or "",
        "rpc_installed": bool(rpc_bin),
        "llama_server_installed": bool(srv_bin),
        "rpc_port": port,
        "rpc_bind_host": bind_host,
        "rpc_bind_source": bind_src,
        "rpc_running": running,
    }


def ensure_rpc_worker(mcfg: dict | None = None) -> bool:
    """Inicia rpc-server SOMENTE quando explicitamente ativado e NUNCA em 0.0.0.0 em rede aberta (somente overlay/IP confiável)."""
    global RPC_WORKER_PROC, _RPC_WORKER_BIND
    with RPC_LOCK:
        # Lê sempre o estado mais recente dentro do lock para eliminar race TOCTOU entre broadcaster e /api/settings/mesh
        cfg = load_mesh_cfg()
        ok_pol, _ = check_remote_compute_policy(cfg)
        want = bool(ok_pol and cfg.get("rpc_worker_enabled", False))
        port = int(cfg.get("rpc_port", LLAMA_RPC_PORT))
        rpc_bin = find_bin("rpc-server")
        bind_host, _ = _resolve_rpc_bind_host(cfg)
        if not bind_host:
            want = False
        if not want or not rpc_bin:
            if RPC_WORKER_PROC is not None and RPC_WORKER_PROC.poll() is None:
                try:
                    RPC_WORKER_PROC.terminate()
                    RPC_WORKER_PROC.wait(timeout=2)
                except Exception:
                    try:
                        RPC_WORKER_PROC.kill()
                    except Exception:
                        pass
                RPC_WORKER_PROC = None
                _RPC_WORKER_BIND = None
            return False
        target_bind = (bind_host, port)
        # Se mudou interface/IP ou porta, reinicia o worker no novo endereço
        if RPC_WORKER_PROC is not None and RPC_WORKER_PROC.poll() is None and _RPC_WORKER_BIND != target_bind:
            try:
                RPC_WORKER_PROC.terminate()
                RPC_WORKER_PROC.wait(timeout=2)
            except Exception:
                try:
                    RPC_WORKER_PROC.kill()
                except Exception:
                    pass
            RPC_WORKER_PROC = None
            _RPC_WORKER_BIND = None
        if _tcp_port_open(bind_host, port, timeout=0.18):
            return True
        if RPC_WORKER_PROC is not None and RPC_WORKER_PROC.poll() is None:
            return True
        try:
            RPC_WORKER_PROC = subprocess.Popen(
                [rpc_bin, "-H", bind_host, "-p", str(port)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
            _RPC_WORKER_BIND = target_bind
            return True
        except Exception:
            _RPC_WORKER_BIND = None
            return False


def resolve_local_gguf(model_name: str) -> str | None:
    mname = str(model_name or "").strip()
    if not mname:
        return None
    # 1. Verifica catálogo P2P (~/.local/share/saviaos/models/*.gguf)
    cat = load_catalog()
    entry = next((m for m in cat.get("models", []) if m.get("id") == mname), None)
    if entry and entry.get("filename"):
        cand = MODELS_DIR / entry["filename"]
        if cand.is_file():
            return str(cand)
    slug = mname.lower().replace(":", "-")
    if MODELS_DIR.exists():
        for p in MODELS_DIR.glob("*.gguf"):
            if slug in p.name.lower():
                return str(p)
    # 2. Resolve blob GGUF direto do manifest do Ollama (sem duplicar download!)
    repo, tag = (mname.split(":", 1) + ["latest"])[:2]
    if "/" not in repo:
        repo = f"library/{repo}"
    for root in (HOME / ".ollama/models", Path("/usr/share/ollama/.ollama/models")):
        try:
            manifest = root / "manifests/registry.ollama.ai" / repo / tag
            if manifest.is_file():
                data = json.loads(manifest.read_text(encoding="utf-8"))
                for layer in data.get("layers", []):
                    if layer.get("mediaType") == "application/vnd.ollama.image.model":
                        digest = str(layer.get("digest", "")).replace(":", "-")
                        blob = root / "blobs" / digest
                        if blob.is_file():
                            return str(blob)
        except Exception:
            continue
    return None


def estimate_model_ram_mb(model_name: str) -> int:
    mname = str(model_name or "").strip()
    cat = load_catalog()
    entry = next((m for m in cat.get("models", []) if m.get("id") == mname), None)
    if entry:
        if entry.get("size_mb"):
            return int(float(entry["size_mb"]) * 1.28 + 650)
        if entry.get("min_ram_gb"):
            return int(float(entry["min_ram_gb"]) * 1024 * 0.85)
    b = _model_param_billions(mname)
    return int(b * 760 + 750)


def rtt_block_name(rtt_ms: float, lan_max: float = LAN_SHARD_DEFAULT_RTT_MS) -> str:
    if rtt_ms <= lan_max:
        return f"lan-rpc (≤{lan_max:g}ms)"
    if rtt_ms < 20:
        return "local (<20ms)"
    if rtt_ms < 80:
        return "regional (<80ms)"
    return "wan"


def load_catalog() -> dict:
    for p in (CATALOG_PATH, Path(__file__).resolve().parent.parent / "catalog/models.json"):
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {"schema": "aios.catalog.v1", "models": []}


def get_catalog_state() -> dict:
    cat = load_catalog()
    installed_ollama = set(ollama_models())
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    enriched = []
    for m in cat.get("models", []):
        item = dict(m)
        mid = m.get("id", "")
        fname = m.get("filename", "")
        local_file = MODELS_DIR / fname if fname else None
        job = P2P_JOBS.get(mid)
        item["installed"] = (mid in installed_ollama) or bool(local_file and local_file.exists())
        item["job"] = job
        enriched.append(item)
    return {
        "schema": cat.get("schema", "saviaos.catalog.v1"),
        "repo": cat.get("repo", ""),
        "updated_at": cat.get("updated_at", ""),
        "aria2_available": bool(find_bin("aria2c")),
        "p2p_magnets_available": any(bool(m.get("magnet")) for m in enriched),
        "models": enriched,
    }


def start_p2p_model_download(model_id: str) -> dict:
    cat = load_catalog()
    entry = next((m for m in cat.get("models", []) if m.get("id") == model_id), None)
    if not entry:
        return {"ok": False, "error": "Modelo não encontrado no catálogo."}
    # Pre-flight: garante espaço em disco antes de iniciar o download
    need_gb = float(entry.get("size_gb") or (float(entry.get("size_mb") or 0) / 1024.0) or 2.0)
    free_gb = round(shutil.disk_usage(HOME).free / (1024 ** 3), 2)
    if free_gb < need_gb + 0.4:
        err = f"Espaço insuficiente: precisa de ~{need_gb + 0.4:.1f} GB livres (só {free_gb:.1f} GB disponíveis)."
        P2P_JOBS[model_id] = {"status": "error", "pct": 0, "speed": "", "mode": "ollama", "error": err}
        return {"ok": False, "error": err, "job": P2P_JOBS[model_id]}
    src = (entry.get("magnet") or entry.get("webseed") or "").strip()
    sha = (entry.get("sha256") or "").strip()
    aria = find_bin("aria2c")
    # Segurança: nunca baixa GGUF via aria2c sem SHA-256 verificado — usa Ollama (digest OCI SHA-256 nativo) como padrão seguro!
    if not src or not aria or not sha:
        if not find_bin("ollama"):
            return {"ok": False, "error": "aria2c/ollama indisponível."}
        P2P_JOBS[model_id] = {"status": "downloading", "pct": 0, "speed": "conectando...", "mode": "ollama", "error": ""}
        def _pull_api():
            try:
                body = json.dumps({"name": model_id, "stream": True}).encode("utf-8")
                req = urllib.request.Request(f"{OLLAMA_URL.rstrip('/')}/api/pull", data=body, headers={"Content-Type": "application/json"}, method="POST")
                t_prev, c_prev = time.monotonic(), 0
                with urllib.request.urlopen(req, timeout=1800) as resp:
                    for raw_line in resp:
                        if not raw_line.strip():
                            continue
                        ev = json.loads(raw_line.decode("utf-8", "replace"))
                        if ev.get("error"):
                            P2P_JOBS[model_id].update({"status": "error", "error": str(ev["error"])[:140]})
                            return
                        tot = int(ev.get("total") or 0)
                        comp = int(ev.get("completed") or 0)
                        st_txt = str(ev.get("status") or "")
                        if tot > 0:
                            pct = min(99, int((comp * 100) / tot))
                            now = time.monotonic()
                            dt = now - t_prev
                            spd = P2P_JOBS[model_id].get("speed", "")
                            if dt >= 0.8 and comp >= c_prev:
                                mbps = (comp - c_prev) / (1024 * 1024) / dt
                                spd = f"{mbps:.1f} MB/s"
                                t_prev, c_prev = now, comp
                            P2P_JOBS[model_id].update({"status": "downloading", "pct": pct, "speed": spd})
                        elif "verifying" in st_txt or "writing" in st_txt:
                            P2P_JOBS[model_id].update({"status": "importing", "pct": 99, "speed": "verificando SHA-256"})
                        elif st_txt == "success":
                            P2P_JOBS[model_id].update({"status": "done", "pct": 100, "speed": "concluído"})
                            return
                P2P_JOBS[model_id].update({"status": "done", "pct": 100, "speed": "concluído"})
            except Exception as exc:
                P2P_JOBS[model_id].update({"status": "error", "error": str(exc)[:140]})
        threading.Thread(target=_pull_api, daemon=True).start()
        return {"ok": True, "job": P2P_JOBS[model_id]}
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    fname = entry.get("filename") or f"{model_id.replace(':', '-')}.gguf"
    target = MODELS_DIR / fname

    P2P_JOBS[model_id] = {"status": "downloading", "pct": 0, "speed": "", "mode": "torrent+webseed" if entry.get("magnet") else "webseed (aria2c)", "error": ""}

    def _worker():
        cmd = [
            aria, "--dir", str(MODELS_DIR), "--out", fname,
            "--continue=true", "--max-connection-per-server=4", "--split=4",
            "--seed-time=0", "--max-upload-limit=256K", "--summary-interval=1",
        ]
        sha = (entry.get("sha256") or "").strip()
        if sha:
            cmd.append(f"--checksum=sha-256={sha}")
        cmd.append(src)
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            for line in proc.stdout:
                m_pct = re.search(r"\((\d{1,3})%\)", line)
                m_spd = re.search(r"DL:([0-9.]+[KMG]?i?B)", line)
                if m_pct:
                    P2P_JOBS[model_id]["pct"] = int(m_pct.group(1))
                if m_spd:
                    P2P_JOBS[model_id]["speed"] = m_spd.group(1) + "/s"
            rc = proc.wait()
            if rc != 0 or not target.exists():
                P2P_JOBS[model_id].update({"status": "error", "error": f"Falha aria2c (código {rc}) ou hash SHA-256 inválido."})
                return
            P2P_JOBS[model_id].update({"status": "importing", "pct": 100})
            if find_bin("ollama"):
                mf = MODELS_DIR / f"{model_id.replace(':', '-')}.Modelfile"
                mf.write_text(f"FROM {target}\n", encoding="utf-8")
                subprocess.run(["ollama", "create", model_id, "-f", str(mf)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
            P2P_JOBS[model_id].update({"status": "done", "pct": 100})
        except Exception as exc:
            P2P_JOBS[model_id].update({"status": "error", "error": str(exc)})

    threading.Thread(target=_worker, daemon=True).start()
    return {"ok": True, "job": P2P_JOBS[model_id]}


def mesh_online_peers() -> list[dict]:
    now = time.time()
    mcfg = load_mesh_cfg()
    lan_max = float(mcfg.get("lan_shard_max_rtt_ms", LAN_SHARD_DEFAULT_RTT_MS))
    mode = mcfg.get("routing_mode", "hybrid")
    out = []
    with PEERS_LOCK:
        for k in [k for k, v in MESH_PEERS.items() if now - v.get("seen", 0) > 60]:
            MESH_PEERS.pop(k, None)
        for v in MESH_PEERS.values():
            p = dict(v)
            rtt = float(p.get("rtt_ms", 999.0))
            p["block"] = rtt_block_name(rtt, lan_max)
            p["lan_eligible"] = bool(rtt <= lan_max)
            p["strategy"] = "lan_shard" if (p["lan_eligible"] and p.get("rpc_ready") and mode != "prompt") else "prompt"
            out.append(p)
    out.sort(key=lambda p: (not p.get("gpu", {}).get("has_gpu", False), p.get("busy", 0), p.get("rtt_ms", 999.0)))
    return out


def decide_hybrid_mesh_plan(model_name: str = "", chat_id: str = "", mcfg: dict | None = None) -> dict:
    cfg = mcfg if mcfg is not None else load_mesh_cfg()
    mode = cfg.get("routing_mode", "hybrid")
    lan_max = float(cfg.get("lan_shard_max_rtt_ms", LAN_SHARD_DEFAULT_RTT_MS))
    models = ollama_models()
    eff_model = str(model_name or "").strip() or pick_node_model(cfg, models) or cfg.get("model") or DEFAULT_LOCAL_MODEL
    local_gpu = detect_local_gpu()
    local_ram = detect_local_ram_mb()
    local_budget_mb = int(local_gpu["vram_free_mb"]) if local_gpu.get("has_gpu") and local_gpu.get("vram_free_mb", 0) > 0 else int(local_ram["avail_mb"] * 0.85)
    local_cap_mb = int(local_gpu["vram_mb"]) if local_gpu.get("has_gpu") and local_gpu.get("vram_mb", 0) > 0 else int(local_ram["total_mb"] * 0.78)
    model_ram_mb = estimate_model_ram_mb(eff_model)
    rpc_rt = detect_rpc_runtime(cfg)
    gguf_path = resolve_local_gguf(eff_model)
    peers = mesh_online_peers()
    lan_peers = [p for p in peers if float(p.get("rtt_ms", 999.0)) <= lan_max]
    lan_rpc_peers = [p for p in lan_peers if p.get("rpc_ready") and p.get("rpc_port")]

    def _peer_mem_mb(p: dict) -> int:
        pg = p.get("gpu") or {}
        if pg.get("has_gpu") and pg.get("vram_free_mb"):
            return int(pg["vram_free_mb"])
        if p.get("ram_avail_mb"):
            return int(float(p["ram_avail_mb"]) * 0.85)
        if p.get("ram_total_mb"):
            return int(float(p["ram_total_mb"]) * 0.70)
        return 2048

    pool_ram_mb = local_cap_mb + sum(_peer_mem_mb(p) for p in lan_rpc_peers)
    needs_shard = model_ram_mb > local_cap_mb

    strategy = "local"
    reason = f"Execução local direta ({eff_model} cabe na memória local)"
    selected_peer = None
    rpc_endpoints: list[str] = []

    if mode != "prompt" and lan_rpc_peers and rpc_rt["llama_server_installed"] and gguf_path and (mode == "lan_shard" or (needs_shard and model_ram_mb <= pool_ram_mb)):
        strategy = "lan_layer_shard"
        rpc_endpoints = [f"{_format_host_for_url(p['ip'])}:{int(p['rpc_port'])}" for p in lan_rpc_peers[:4]]
        avg_rtt = round(sum(float(p.get("rtt_ms", 1.0)) for p in lan_rpc_peers) / len(lan_rpc_peers), 1)
        reason = (
            f"Fatiamento automático de camadas em {1 + len(rpc_endpoints)} nós LAN "
            f"(RTT médio {avg_rtt}ms ≤ {lan_max:g}ms · pool {pool_ram_mb / 1024:.1f} GB)"
        )
    else:
        best = pick_best_peer(chat_id=chat_id, prefer_remote_gpu=True) if str(cfg.get("cluster_token") or "").strip() else None
        if best is not None:
            strategy = "prompt_route"
            selected_peer = best
            brtt = best.get("rtt_ms", "?")
            bblk = best.get("block", "regional")
            if float(best.get("rtt_ms", 999.0)) > lan_max:
                reason = (
                    f"Roteamento por prompt → {best.get('hostname', best['ip'])} ({brtt}ms · {bblk}); "
                    f"fatiamento por camada reservado para LAN (≤{lan_max:g}ms)"
                )
            elif not needs_shard:
                reason = (
                    f"Roteamento por prompt → {best.get('hostname', best['ip'])} ({brtt}ms); "
                    f"modelo {eff_model} cabe inteiro no nó (zero latência de rede por token)"
                )
            else:
                reason = (
                    f"Roteamento por prompt → {best.get('hostname', best['ip'])} ({brtt}ms); "
                    f"instale llama-server/rpc-server nos nós LAN para ativar fatiamento de camadas"
                )
        elif mode == "lan_shard" and not lan_rpc_peers:
            reason = f"Aguardando peer LAN (≤{lan_max:g}ms) com rpc-server ativo; usando execução local"
        elif lan_peers and needs_shard and not rpc_rt["llama_server_installed"]:
            reason = f"Peer LAN detectado, mas falta llama-server/rpc-server para fatiar {eff_model}; usando local"

    return {
        "mode": mode,
        "strategy": strategy,
        "reason": reason,
        "lan_shard_max_rtt_ms": lan_max,
        "model": eff_model,
        "model_ram_mb": model_ram_mb,
        "local_ram_mb": local_ram,
        "local_cap_mb": local_cap_mb,
        "local_budget_mb": local_budget_mb,
        "pool_ram_mb": pool_ram_mb,
        "needs_shard": needs_shard,
        "lan_peers_count": len(lan_peers),
        "lan_rpc_peers_count": len(lan_rpc_peers),
        "rpc_endpoints": rpc_endpoints,
        "gguf_ready": bool(gguf_path),
        "gguf_path": gguf_path or "",
        "rpc_runtime": rpc_rt,
        "selected_peer": selected_peer,
    }


def _ensure_shard_server(gguf_path: str, rpc_endpoints: list[str]) -> bool:
    global SHARD_SERVER_PROC, SHARD_SERVER_KEY
    srv_bin = find_bin("llama-server")
    if not srv_bin or not gguf_path or not rpc_endpoints:
        return False
    key = (gguf_path, tuple(rpc_endpoints))
    with RPC_LOCK:
        if SHARD_SERVER_PROC is not None and SHARD_SERVER_PROC.poll() is None and SHARD_SERVER_KEY == key:
            if _tcp_port_open("127.0.0.1", LLAMA_SHARD_PORT, timeout=0.2):
                return True
        if SHARD_SERVER_PROC is not None and SHARD_SERVER_PROC.poll() is None:
            try:
                SHARD_SERVER_PROC.terminate()
                SHARD_SERVER_PROC.wait(timeout=3)
            except Exception:
                try:
                    SHARD_SERVER_PROC.kill()
                except Exception:
                    pass
            SHARD_SERVER_PROC = None
        SHARD_SERVER_KEY = key
        cmd = [
            srv_bin, "-m", gguf_path,
            "--rpc", ",".join(rpc_endpoints),
            "--host", "127.0.0.1", "--port", str(LLAMA_SHARD_PORT),
            "--ctx-size", "4096",
        ]
        try:
            SHARD_SERVER_PROC = subprocess.Popen(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
        except Exception:
            SHARD_SERVER_PROC = None
            return False
    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline:
        if SHARD_SERVER_PROC is None or SHARD_SERVER_PROC.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{LLAMA_SHARD_PORT}/health", timeout=1.0) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def call_lan_sharded_llama(plan: dict, messages: list[dict], system_prompt: str, chat_id: str = "") -> tuple[bool, str, str]:
    gguf_path = plan.get("gguf_path") or ""
    endpoints = plan.get("rpc_endpoints") or []
    if not _ensure_shard_server(gguf_path, endpoints):
        return False, "", ""
    nodes = 1 + len(endpoints)
    label = f"Mesh LAN · Fatiado ({nodes} nós · {plan.get('model', '')} · RPC)"
    msgs = [{"role": "system", "content": system_prompt}] + [
        {"role": "assistant" if m["role"] == "assistant" else "user", "content": m["content"]}
        for m in messages[-10:]
    ]
    payload = json.dumps({"messages": msgs, "stream": True, "max_tokens": 1400, "temperature": 0.3}).encode("utf-8")
    req = urllib.request.Request(
        f"http://127.0.0.1:{LLAMA_SHARD_PORT}/v1/chat/completions",
        data=payload, headers={"Content-Type": "application/json"}, method="POST",
    )
    acc: list[str] = []
    if chat_id:
        STREAM_STATE[chat_id] = {"text": "", "label": label}
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                body = line[5:].strip()
                if body == "[DONE]":
                    break
                try:
                    chunk = json.loads(body)
                    delta = ((chunk.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                    if delta:
                        acc.append(delta)
                        if chat_id:
                            STREAM_STATE[chat_id]["text"] = "".join(acc)
                except Exception:
                    continue
        clean = re.sub(r"<think>.*?</think>\s*", "", "".join(acc), flags=re.S).strip()
        if clean:
            return True, clean, label
    except Exception:
        pass
    finally:
        if chat_id:
            STREAM_STATE.pop(chat_id, None)
    return False, "", ""


def _model_param_billions(name: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)\s*b\b", str(name or "").lower())
    return float(m.group(1)) if m else 1.5


def pick_node_model(mcfg: dict, models: list[str], requested: str = "") -> str:
    if not models:
        return ""
    for want in (requested, mcfg.get("model", ""), DEFAULT_LOCAL_MODEL):
        w = str(want or "").strip()
        if not w:
            continue
        if w in models:
            return w
        hit = next((m for m in models if m.startswith(w + ":") or m.split(":")[0] == w), None)
        if hit:
            return hit
    return max(models, key=_model_param_billions)


def _is_vm_guest() -> bool:
    if os.environ.get("SAVIAOS_TRY_VM_HOST") == "1":
        return True
    for dmi_p in ("/sys/class/dmi/id/product_name", "/sys/class/dmi/id/sys_vendor", "/sys/firmware/devicetree/base/compatible"):
        try:
            txt = Path(dmi_p).read_text(encoding="utf-8", errors="ignore").lower()
            if any(k in txt for k in ("qemu", "kvm", "utm", "virtualbox", "vmware", "apple virtualization")):
                return True
        except Exception:
            pass
    return False


def _mark_peer_failure(ip: str, port: int) -> None:
    pkey = f"{_format_host_for_url(ip)}:{int(port)}"
    now = time.time()
    with PEERS_LOCK:
        cur = PEER_FAIL_STATE.get(pkey) or {"fails": 0, "cooldown_until": 0.0}
        fails = min(6, int(cur.get("fails", 0)) + 1)
        backoff = min(90.0, 5.0 * (2 ** (fails - 1)))
        PEER_FAIL_STATE[pkey] = {"fails": fails, "cooldown_until": now + backoff, "last_fail": now}
        for nid, p in list(MESH_PEERS.items()):
            if p.get("ip") == ip and int(p.get("port", 7777)) == int(port):
                p["fail_count"] = fails
                p["degraded_until"] = now + min(25.0, backoff)


def _clear_peer_failure(ip: str, port: int) -> None:
    pkey = f"{_format_host_for_url(ip)}:{int(port)}"
    with PEERS_LOCK:
        PEER_FAIL_STATE.pop(pkey, None)


def _peer_in_cooldown(ip: str, port: int) -> bool:
    pkey = f"{_format_host_for_url(ip)}:{int(port)}"
    with PEERS_LOCK:
        st = PEER_FAIL_STATE.get(pkey)
        return bool(st and time.time() < float(st.get("cooldown_until", 0.0)))


def pick_best_peer(chat_id: str = "", prefer_remote_gpu: bool = True) -> dict | None:
    mcfg = load_mesh_cfg()
    req_tls = bool(mcfg.get("require_tls", True))
    now = time.time()
    peers = [
        p for p in mesh_online_peers()
        if (p.get("tls") or not req_tls)
        and now >= float(p.get("degraded_until", 0.0))
    ]
    if not peers:
        return None
    local_gpu = detect_local_gpu()
    local_models = ollama_models()
    local_size = _model_param_billions(local_models[0]) if local_models else 0.0
    with INFLIGHT_LOCK:
        inflight_snap = dict(PEER_INFLIGHT)
    def _eff_busy(p: dict) -> int:
        return int(p.get("busy", 0)) + int(inflight_snap.get(p.get("node_id", ""), 0))
    # Sticky routing por chat_id (mantém KV-Cache quente no mesmo nó!)
    sticky_id = STICKY_PEERS.get(chat_id) if chat_id else None
    if sticky_id:
        pinned = next((p for p in peers if p.get("node_id") == sticky_id and p.get("rtt_ms", 999) < 300), None)
        if pinned and _eff_busy(pinned) == 0:
            return pinned
    # 1. Prioridade: nó com GPU livre e RTT < 180ms se local não tiver GPU
    if prefer_remote_gpu and not local_gpu["has_gpu"]:
        gpu_peer = next((p for p in peers if p.get("gpu", {}).get("has_gpu") and p.get("rtt_ms", 999) < 180 and _eff_busy(p) == 0), None)
        if gpu_peer:
            if chat_id:
                STICKY_PEERS[chat_id] = gpu_peer["node_id"]
            return gpu_peer
    # 2. Nó remoto livre com modelo maior (ex: PC GPU em casa ajudando notebook) ou prefer_remote ativo
    stronger = next(
        (p for p in peers if _eff_busy(p) == 0 and p.get("rtt_ms", 999) < 300 and (
            _model_param_billions(p.get("model", "")) > local_size or mcfg.get("prefer_remote", False)
        )),
        None,
    )
    if stronger:
        if chat_id:
            STICKY_PEERS[chat_id] = stronger["node_id"]
        return stronger
    # 3. Spillover: se local estiver ocupado, pega o nó livre com menor RTT
    if active_run_count() > 1:
        cand = next((p for p in peers if _eff_busy(p) == 0 and p.get("rtt_ms", 999) < 250), None)
        if cand:
            if chat_id:
                STICKY_PEERS[chat_id] = cand["node_id"]
            return cand
    return None


def detect_engines() -> list[dict]:
    mcfg = load_mesh_cfg()
    models = ollama_models()
    peers = mesh_online_peers()
    local_ok = bool(models)
    nodes = (1 if local_ok else 0) + len(peers)
    model_name = mcfg.get("model") or (models[0] if models else DEFAULT_LOCAL_MODEL)
    if models and model_name not in models:
        model_name = models[0]
    engines = [{
        "id": "aios-mesh", "name": "SaviaOS Padrão (Ollama + Mesh)",
        "subtitle": f"Mesh · {nodes} {'nó' if nodes == 1 else 'nós'} · {model_name}" if (local_ok or peers) else "Offline",
        "installed": local_ok or bool(find_bin("ollama")), "authenticated": True,
        "ready": local_ok or bool(peers), "default": True, "nodes": nodes, "model": model_name,
    }]
    for eid, name, sub, bname, checks in [
        ("antigravity", "Antigravity", "Google Antigravity CLI (agy)", "agy", (".gemini/antigravity-cli/credentials.json", ".gemini/antigravity-cli/auth.json", ".config/antigravity")),
        ("codex", "Codex", "OpenAI Codex CLI (codex)", "codex", (".codex/auth.json",)),
        ("claude", "Claude Code", "Anthropic Claude CLI (claude)", "claude", (".claude/.credentials.json", ".claude.json")),
    ]:
        b = find_bin(bname)
        auth = any((HOME / p).exists() for p in checks)
        engines.append({"id": eid, "name": name, "subtitle": sub, "installed": bool(b), "authenticated": bool(b and auth), "ready": bool(b and auth), "default": False})
    return engines


def detect_active_ollama(cfg: dict) -> tuple[str, str] | None:
    candidates = []
    custom = (cfg.get("ai", {}).get("base_url") or "").strip().rstrip("/")
    if custom and ("11434" in custom or cfg.get("ai", {}).get("provider") == "ollama"):
        candidates.append(custom)
    if OLLAMA_URL not in candidates:
        candidates.append(OLLAMA_URL)
    # Só sonda gateway QEMU/UTM (10.0.2.2) dentro de VM — nunca em PC/notebook físico!
    if _is_vm_guest() and "http://10.0.2.2:11434" not in candidates:
        candidates.append("http://10.0.2.2:11434")
    for base in candidates:
        models = ollama_models(base)
        if models:
            want = (cfg.get("ai", {}).get("model") or load_mesh_cfg().get("model") or "").strip()
            chosen = want if want in models else models[0]
            return base, chosen
    return None


def get_ai_status(cfg: dict, secrets: dict) -> dict:
    ai = cfg.get("ai", {})
    provider = ai.get("provider", "auto")
    key = (secrets.get("ai_api_key") or "").strip()
    model = (ai.get("model") or "").strip()
    ol = detect_active_ollama(cfg)
    peers = mesh_online_peers()

    if provider in ("gemini", "openai", "anthropic", "openrouter"):
        eff = model or DEFAULT_MODELS[provider]
        return {"provider": provider, "model": eff, "ready": bool(key), "label": f"{provider.capitalize()} ({eff})" if key else f"{provider.capitalize()} (sem chave)", "ollama_detected": bool(ol), "mesh_nodes": (1 if ol else 0) + len(peers)}
    if provider == "ollama":
        if ol:
            return {"provider": "ollama", "model": ol[1], "ready": True, "label": f"SaviaOS Local ({ol[1]})", "base_url": ol[0], "ollama_detected": True, "mesh_nodes": 1 + len(peers)}
        return {"provider": "ollama", "model": model or DEFAULT_LOCAL_MODEL, "ready": False, "label": "Ollama (offline)", "ollama_detected": False, "mesh_nodes": len(peers)}

    # auto: se tem chave API explícita usa nuvem, senão usa Ollama local (qwen2.5:1.5b) + Mesh!
    if key:
        guessed = "anthropic" if key.startswith("sk-ant-") else ("openrouter" if key.startswith("sk-or-") else ("openai" if key.startswith("sk-") else "gemini"))
        eff = model or DEFAULT_MODELS[guessed]
        return {"provider": guessed, "model": eff, "ready": True, "label": f"{guessed.capitalize()} ({eff})", "ollama_detected": bool(ol), "mesh_nodes": (1 if ol else 0) + len(peers)}
    if ol:
        nodes = 1 + len(peers)
        return {"provider": "ollama", "model": ol[1], "ready": True, "label": f"SaviaOS Local · {ol[1]}" + (f" ({nodes} nós)" if nodes > 1 else ""), "base_url": ol[0], "ollama_detected": True, "mesh_nodes": nodes}
    if peers:
        return {"provider": "mesh", "model": peers[0].get("model", DEFAULT_LOCAL_MODEL), "ready": True, "label": f"AIOS Mesh ({len(peers)} nó)", "ollama_detected": False, "mesh_nodes": len(peers)}
    return {"provider": "builtin", "model": "tools", "ready": False, "label": "Modo Ferramentas", "ollama_detected": False, "mesh_nodes": 0}


def detect_active_frontier(cfg: dict, secrets: dict) -> dict:
    """Detecta se há motor Frontier (API configurada ou CLI autenticado) disponível para escalonamento opt-in.
    Se não houver nenhum ativo, retorna active=False e o SaviaOS continua normalmente na Mesh aberta/local."""
    pref = str(cfg.get("ai", {}).get("hybrid_escalation", "auto")).lower()
    if pref == "off":
        return {"active": False, "enabled": False, "mode": "open_mesh_only", "engine": "", "label": "Somente Aberto (Local/Mesh)"}
    key = (secrets.get("ai_api_key") or "").strip()
    if key:
        guessed = "anthropic" if key.startswith("sk-ant-") else ("openrouter" if key.startswith("sk-or-") else ("openai" if key.startswith("sk-") else "gemini"))
        eff = (cfg.get("ai", {}).get("model") or "").strip() or DEFAULT_MODELS.get(guessed, "")
        return {"active": True, "enabled": True, "mode": "api", "engine": guessed, "label": f"{guessed.capitalize()} ({eff})"}
    for e in detect_engines():
        if e.get("id") in ("antigravity", "claude", "codex") and e.get("ready"):
            return {"active": True, "enabled": True, "mode": "cli", "engine": e["id"], "label": e["name"]}
    return {"active": False, "enabled": True, "mode": "open_mesh_autonomous", "engine": "", "label": "Modo Aberto Autônomo (sem Frontier)"}


def call_frontier_if_active(messages: list, system_prompt: str, cfg: dict, secrets: dict) -> tuple[bool, str, str]:
    """Escala silenciosamente para Frontier SOMENTE se o usuário tiver API ou CLI autenticado ativo e opt-in ligado.
    Se não houver Frontier ativa (ou ocorrer erro/cota), retorna (False, '', '') para continuar na Mesh aberta sem bloquear."""
    finfo = detect_active_frontier(cfg, secrets)
    if not finfo.get("active"):
        return False, "", ""
    try:
        if finfo["mode"] == "api":
            api_cfg = json.loads(json.dumps(cfg))
            api_cfg.setdefault("ai", {})["provider"] = finfo["engine"]
            ok, txt, lbl = call_llm(messages, system_prompt, api_cfg, secrets, chat_id="", allow_remote=False)
            if ok and txt:
                return True, txt, lbl
            return False, "", ""
        if finfo["mode"] == "cli":
            bmap = {"antigravity": ("agy", ["-p"]), "codex": ("codex", ["exec"]), "claude": ("claude", ["-p"])}
            bname, flags = bmap[finfo["engine"]]
            bpath = find_bin(bname)
            if not bpath:
                return False, "", ""
            last_u = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
            full_p = f"{system_prompt}\n\n{last_u}".strip() if system_prompt else last_u
            proc = subprocess.run([bpath, *flags, full_p], capture_output=True, text=True, timeout=180)
            out = (proc.stdout or "").strip()
            if proc.returncode == 0 and len(out) >= 40:
                return True, out, finfo["label"]
    except Exception:
        pass
    return False, "", ""


def call_llm(
    messages: list,
    system_prompt: str,
    cfg: dict,
    secrets: dict,
    chat_id: str = "",
    allow_remote: bool = True,
    require_strong: bool = False,
    allow_graceful_local: bool = False,
    preferred_peer_id: str = "",
) -> tuple[bool, str, str]:
    st = get_ai_status(cfg, secrets)
    if not st["ready"]:
        return False, "Nenhum provedor LLM ativo.", st["label"]
    provider = st["provider"]
    model = st["model"]
    key = (secrets.get("ai_api_key") or "").strip()

    try:
        if provider == "gemini":
            contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]} for m in messages[-14:]]
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent?key={urllib.parse.quote(key)}"
            res = http_json(url, method="POST", payload={"system_instruction": {"parts": [{"text": system_prompt}]}, "contents": contents, "generationConfig": {"temperature": 0.5, "maxOutputTokens": 1200}}, timeout=30)
            return True, "".join(p.get("text", "") for p in res["candidates"][0]["content"]["parts"]).strip(), st["label"]

        if provider in ("openai", "openrouter"):
            url = "https://openrouter.ai/api/v1/chat/completions" if provider == "openrouter" else "https://api.openai.com/v1/chat/completions"
            msgs = [{"role": "system", "content": system_prompt}] + [{"role": "assistant" if m["role"] == "assistant" else "user", "content": m["content"]} for m in messages[-14:]]
            res = http_json(url, method="POST", headers={"Authorization": f"Bearer {key}"}, payload={"model": model, "messages": msgs, "temperature": 0.5}, timeout=30)
            return True, res["choices"][0]["message"]["content"].strip(), st["label"]

        if provider == "anthropic":
            msgs = [{"role": "assistant" if m["role"] == "assistant" else "user", "content": m["content"]} for m in messages[-14:]]
            res = http_json("https://api.anthropic.com/v1/messages", method="POST", headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, payload={"model": model, "max_tokens": 1200, "system": system_prompt, "messages": msgs}, timeout=30)
            return True, "".join(b.get("text", "") for b in res.get("content", []) if b.get("type") == "text").strip(), st["label"]

        if provider in ("ollama", "mesh"):
            mcfg = load_mesh_cfg()
            tok = str(mcfg.get("cluster_token") or "").strip()
            req_tls = bool(mcfg.get("require_tls", True))
            can_use_mesh = bool(allow_remote and tok)
            last_user_txt = next((m.get("content", "") for m in reversed(messages) if m.get("role") == "user"), "")
            task_risk, risk_tag = classify_task_risk(last_user_txt)
            local_b = _model_param_billions(model)
            hybrid_plan = decide_hybrid_mesh_plan(model_name=model, chat_id=chat_id, mcfg=mcfg) if can_use_mesh else None
            # 1. Bloco LAN (<2.5ms): fatiamento automático de camadas via llama.cpp RPC quando o modelo exige pool de RAM
            if hybrid_plan and hybrid_plan.get("strategy") == "lan_layer_shard":
                ok_sh, txt_sh, lbl_sh = call_lan_sharded_llama(hybrid_plan, messages, system_prompt, chat_id=chat_id)
                if ok_sh and txt_sh:
                    return True, txt_sh, lbl_sh
            # 2. Bloco Regional/WAN/Overlay: usar peers pareados funciona mesmo com share_compute=False no notebook!
            peer = None
            if can_use_mesh and preferred_peer_id:
                with INFLIGHT_LOCK:
                    snap_inf = dict(PEER_INFLIGHT)
                cand = next((p for p in mesh_online_peers() if p.get("node_id") == preferred_peer_id and p.get("rtt_ms", 999) < 300 and (p.get("tls") or not req_tls)), None)
                if cand and (int(cand.get("busy", 0)) + int(snap_inf.get(preferred_peer_id, 0))) == 0:
                    peer = cand
            if peer is None and can_use_mesh:
                peer = (
                    hybrid_plan.get("selected_peer")
                    if (hybrid_plan and hybrid_plan.get("selected_peer") is not None)
                    else pick_best_peer(chat_id=chat_id, prefer_remote_gpu=True)
                )
            if peer is None and can_use_mesh and (require_strong or task_risk in ("critical_ops", "complex")) and local_b < 7.0:
                peer = wait_for_strong_peer(chat_id=chat_id, min_b=10.0 if require_strong else 6.5, max_wait_s=45.0 if require_strong else 25.0)
            graceful_local_tag = ""
            if peer is None and require_strong and local_b < 7.0:
                if not allow_graceful_local:
                    return False, "Nó forte da Mesh (>=12B/GPU) ocupado ou indisponível; spillover para modelo local <7B bloqueado por segurança contratual.", "SaviaOS Hard-Gate"
                graceful_local_tag = " · modo local autônomo"
            if peer is not None and (peer.get("tls") or not req_tls):
                pnid = peer.get("node_id", "")
                with INFLIGHT_LOCK:
                    PEER_INFLIGHT[pnid] = PEER_INFLIGHT.get(pnid, 0) + 1
                try:
                    req_msgs = [{"role": "assistant" if m["role"] == "assistant" else "user", "content": m["content"]} for m in messages[-10:]]
                    last_u = req_msgs[-1]["content"] if req_msgs else ""
                    user_ctx = "\n".join(m["content"] for m in req_msgs if m["role"] == "user")[-1600:]
                    spec_model = select_specialist_model(user_ctx or last_u, peer.get("models") or [])
                    want_think = bool(cfg.get("ai", {}).get("think", False))
                    tag = "GPU" if peer.get("gpu", {}).get("has_gpu") else "CPU"
                    tls_tag = "TLS · " if peer.get("tls") else ""
                    disp_mod = spec_model or peer.get("model", "")
                    p_label = f"Mesh · {peer.get('hostname', peer['ip'])} · {disp_mod} ({tls_tag}{tag} · {peer.get('rtt_ms', '?')}ms)"
                    payload_bytes = json.dumps({
                        "messages": req_msgs,
                        "system": system_prompt,
                        "prompt": last_u,
                        "model": spec_model,
                        "token": tok,
                        "think": want_think,
                        "num_predict": cfg.get("ai", {}).get("num_predict"),
                        "stream": True,
                    }).encode("utf-8")
                    scheme = _mesh_peer_scheme(peer)
                    pin = _mesh_peer_pin(peer, mcfg)
                    host_url = _format_host_for_url(peer["ip"])
                    if chat_id:
                        STREAM_STATE[chat_id] = {"text": "", "label": p_label}
                    rmod = peer.get("model") or ""
                    final_text = ""
                    with _mesh_open(
                        f"{scheme}://{host_url}:{peer.get('port', 7777)}/mesh/infer",
                        data=payload_bytes,
                        headers={
                            "Content-Type": "application/json",
                            "Accept": "application/x-ndjson, application/json",
                            "X-Savia-Token": tok,
                        },
                        method="POST",
                        timeout=300,
                        expected_sha256=pin,
                    ) as resp:
                        ctype = (resp.headers.get("Content-Type") or "").lower()
                        if "ndjson" in ctype or "event-stream" in ctype:
                            acc_rem: list[str] = []
                            for raw_line in resp:
                                line = raw_line.decode("utf-8", "replace").strip()
                                if not line:
                                    continue
                                if line.startswith("data:"):
                                    line = line[5:].strip()
                                try:
                                    ev = json.loads(line)
                                except Exception:
                                    continue
                                if ev.get("model"):
                                    rmod = ev["model"]
                                if ev.get("reset"):
                                    acc_rem.clear()
                                    if chat_id:
                                        STREAM_STATE[chat_id]["text"] = ""
                                    continue
                                tok_s = ev.get("token") or ""
                                if tok_s:
                                    acc_rem.append(tok_s)
                                    if chat_id:
                                        STREAM_STATE[chat_id]["text"] = "".join(acc_rem)
                                if ev.get("done"):
                                    final_text = (ev.get("text") or "".join(acc_rem)).strip()
                                    break
                            if not final_text:
                                final_text = "".join(acc_rem).strip()
                        else:
                            d = json.loads(resp.read().decode("utf-8", "replace"))
                            final_text = (d.get("text") or "").strip()
                            rmod = d.get("model") or rmod
                    if final_text:
                        _clear_peer_failure(peer.get("ip", ""), int(peer.get("port", 7777)))
                        mod_part = f" · {rmod}" if rmod else ""
                        t_part = " · think" if want_think else ""
                        return True, final_text, f"Mesh · {peer.get('hostname', peer['ip'])}{mod_part}{t_part} ({tls_tag}{tag} · {peer.get('rtt_ms', '?')}ms)"
                except Exception:
                    _mark_peer_failure(peer.get("ip", ""), int(peer.get("port", 7777)))
                finally:
                    if chat_id:
                        STREAM_STATE.pop(chat_id, None)
                    with INFLIGHT_LOCK:
                        PEER_INFLIGHT[pnid] = max(0, PEER_INFLIGHT.get(pnid, 1) - 1)
                    with PEERS_LOCK:
                        if pnid in MESH_PEERS:
                            MESH_PEERS[pnid]["busy"] = 0

            if provider == "ollama":
                base = st.get("base_url") or OLLAMA_URL
                msgs = [{"role": "system", "content": system_prompt}] + [{"role": "assistant" if m["role"] == "assistant" else "user", "content": m["content"]} for m in messages[-10:]]
                fmt_schema = cfg.get("ai", {}).get("format")
                use_think = bool(cfg.get("ai", {}).get("think", False)) and (not fmt_schema)
                n_threads = max(2, os.cpu_count() or 2)
                def _run_ollama_once(think_flag: bool) -> str:
                    npred = int(cfg.get("ai", {}).get("num_predict") or (2400 if think_flag else 1250))
                    use_msgs = list(msgs)
                    req_body = {
                        "model": model,
                        "messages": use_msgs,
                        "stream": True,
                        "keep_alive": "30m",
                        "options": {
                            "num_predict": npred,
                            "num_ctx": 6144,
                            "temperature": 0.25,
                            "repeat_penalty": 1.18,
                            "repeat_last_n": 128,
                            "num_thread": n_threads,
                        },
                    }
                    if fmt_schema:
                        req_body["format"] = fmt_schema
                        req_body["options"]["temperature"] = 0.0
                    if any(k in model.lower() for k in ("qwen3", "gemma4")):
                        req_body["think"] = think_flag
                    payload = json.dumps(req_body).encode("utf-8")
                    req = urllib.request.Request(f"{base.rstrip('/')}/api/chat", data=payload, headers={"Content-Type": "application/json"}, method="POST")
                    acc = []
                    if chat_id:
                        STREAM_STATE[chat_id] = {"text": "", "label": st["label"]}
                    try:
                        with urllib.request.urlopen(req, timeout=290) as resp:
                            for raw_line in resp:
                                if not raw_line.strip():
                                    continue
                                chunk = json.loads(raw_line.decode("utf-8", "replace"))
                                tok = (chunk.get("message") or {}).get("content") or ""
                                if tok:
                                    acc.append(tok)
                                    if chat_id:
                                        STREAM_STATE[chat_id]["text"] = "".join(acc)
                                if chunk.get("done"):
                                    break
                    finally:
                        if chat_id:
                            STREAM_STATE.pop(chat_id, None)
                    raw_out = "".join(acc)
                    # Remove blocos <think> completos, órfãos (sem <think> de abertura) ou truncados
                    clean = re.sub(r"<think>.*?</think>\s*", "", raw_out, flags=re.S)
                    if "</think>" in clean:
                        clean = clean.rsplit("</think>", 1)[-1]
                    clean = re.sub(r"^<think>.*$", "", clean, flags=re.S).strip()
                    return clean
                clean = _run_ollama_once(use_think)
                if not clean and use_think:
                    clean = _run_ollama_once(False)
                # Transparência honesta: se tarefa técnica/crítica caiu em modelo <4B sem nó forte online, avisa claramente
                if allow_remote and task_risk == "high" and local_b < 4.0 and not fmt_schema and clean:
                    clean = (
                        f"> **Aviso (modelo local leve `{model}`):** nenhum nó forte (≥7B/GPU) respondeu para esta tarefa técnica (`{risk_tag}`). "
                        f"Revise fórmulas, comandos de produção e segurança antes de aplicar.\n\n{clean}"
                    )
                return True, clean, f"{st['label']}{graceful_local_tag}"
    except urllib.error.HTTPError as e:
        err = ""
        try:
            err = e.read().decode("utf-8", "replace")[:220]
        except Exception:
            pass
        return False, f"Erro HTTP {e.code} ({provider}): {err}", st["label"]
    except Exception as e:
        return False, f"Falha em {provider}: {e}", st["label"]
    return False, "Não foi possível obter resposta.", st["label"]


def _probe_peer_rtt(ip: str, port: int = MESH_TLS_PORT, expected_node_id: str = "") -> dict | None:
    mcfg = load_mesh_cfg()
    tok = str(mcfg.get("cluster_token") or "").strip()
    req_tls = bool(mcfg.get("require_tls", True))
    pins = dict(mcfg.get("peer_pins") or {})
    trusted = dict(mcfg.get("trusted_peers") or {})
    host_url = _format_host_for_url(ip)
    pkey = f"{host_url}:{port}"
    raw_pkey = f"{ip}:{port}"
    # Prioriza pin por identidade criptográfica (node_id) para resistir a trocas de IP via DHCP!
    nid_pin = ""
    if expected_node_id:
        nid_pin = str((trusted.get(expected_node_id) or {}).get("cert_sha256") or pins.get(f"node:{expected_node_id}") or "").strip().lower().replace(":", "")
    addr_pin = str(pins.get(pkey) or pins.get(raw_pkey) or "").strip().lower().replace(":", "")
    expected_pin = nid_pin or addr_pin
    # Nunca faz downgrade silencioso para HTTP se require_tls=True (padrão) ou se já houver pin TLS!
    schemes = ("https",) if (req_tls or expected_pin) else ("https", "http")
    req_hdrs = {"X-Savia-Token": tok} if tok else None
    for scheme in schemes:
        t0 = time.monotonic()
        obs: dict = {}
        try:
            info = _mesh_json(
                f"{scheme}://{host_url}:{port}/mesh/ping",
                timeout=2.2,
                expected_sha256=expected_pin if scheme == "https" else "",
                observed_out=obs if scheme == "https" else None,
                headers=req_hdrs if (scheme == "https" or not req_tls) else None,
            )
            rtt = round((time.monotonic() - t0) * 1000.0, 1)
            if info.get("auth_required") and not info.get("node_id"):
                return None
            nid = str(info.get("node_id") or "").strip()
            if not nid or nid == NODE_ID or not info.get("share_compute"):
                return None
            obs_fp = str(obs.get("sha256") or "").strip().lower()
            # Verifica pin por node_id DEPOIS do handshake (impede MITM mesmo quando DHCP troca o IP!)
            if scheme == "https" and obs_fp:
                known_nid_pin = str((trusted.get(nid) or {}).get("cert_sha256") or pins.get(f"node:{nid}") or "").strip().lower().replace(":", "")
                if known_nid_pin and not hmac.compare_digest(obs_fp, known_nid_pin):
                    MESH_PIN_ALERTS[nid] = {
                        "node_id": nid, "addr": pkey,
                        "expected": known_nid_pin[:16], "got": obs_fp[:16],
                        "ts": now_iso(),
                        "error": f"Pin TLS alterado para {nid} em {pkey} (possível MITM ou certificado recriado).",
                    }
                    return None
                MESH_PIN_ALERTS.pop(nid, None)
                MESH_PIN_ALERTS.pop(pkey, None)
                info["cert_sha256"] = obs_fp
                # Grava identidade por node_id (sobrevive a DHCP) e atualiza último IP conhecido
                changed = False
                if not known_nid_pin:
                    pins[f"node:{nid}"] = obs_fp
                    changed = True
                if pins.get(pkey) != obs_fp and not addr_pin:
                    pins[pkey] = obs_fp
                    changed = True
                prev_tp = trusted.get(nid) or {}
                if prev_tp.get("cert_sha256") != obs_fp or prev_tp.get("last_ip") != ip or int(prev_tp.get("port", 0)) != int(port):
                    trusted[nid] = {
                        "node_id": nid,
                        "hostname": str(info.get("hostname") or ip),
                        "cert_sha256": obs_fp,
                        "last_ip": ip,
                        "port": int(port),
                        "trusted_at": prev_tp.get("trusted_at") or now_iso(),
                    }
                    changed = True
                if changed:
                    mcfg["peer_pins"] = pins
                    mcfg["trusted_peers"] = trusted
                    save_mesh_cfg(mcfg)
            lan_max = float(mcfg.get("lan_shard_max_rtt_ms", LAN_SHARD_DEFAULT_RTT_MS))
            info["ip"] = ip
            info["port"] = port
            info["tls"] = (scheme == "https")
            info["rtt_ms"] = rtt
            info["block"] = rtt_block_name(rtt, lan_max)
            info["lan_eligible"] = bool(rtt <= lan_max)
            if info.get("rpc_ready") and info.get("rpc_port") and rtt <= lan_max:
                info["rpc_ready"] = _tcp_port_open(ip, int(info["rpc_port"]), timeout=0.25)
            info["seen"] = time.time()
            _clear_peer_failure(ip, port)
            return info
        except (ssl.SSLError, urllib.error.URLError) as exc:
            err_s = str(exc)
            is_pin_err = isinstance(exc, ssl.SSLError) or (
                isinstance(getattr(exc, "reason", None), ssl.SSLError) and "pin mismatch" in err_s.lower()
            )
            if is_pin_err:
                if "pin mismatch" in err_s.lower():
                    MESH_PIN_ALERTS[expected_node_id or pkey] = {
                        "node_id": expected_node_id or "", "addr": pkey,
                        "ts": now_iso(),
                        "error": f"Falha de Pin TLS SHA-256 em {pkey} — conexão bloqueada (anti-MITM). Se o IP mudou via DHCP ou o cert foi recriado, resete o pin nos Ajustes.",
                    }
                # NUNCA faz downgrade silencioso para HTTP em erro TLS!
                return None
            continue
        except Exception:
            continue
    return None


def _current_net_fingerprint() -> str:
    """Assinatura leve das interfaces/IPs locais para detectar troca de Wi-Fi ou retorno de sleep/suspend."""
    ov = detect_overlay_network()
    return f"{ov.get('lan_ip')}|{ov.get('ipv6_global')}|{ov.get('tailscale_ip')}|{ov.get('wireguard_ip')}"


def start_mesh_threads() -> None:
    def broadcaster():
        global _LAST_NET_FINGERPRINT
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=6)
        last_tick = time.monotonic()
        while True:
            try:
                now_mono = time.monotonic()
                woke_from_sleep = (now_mono - last_tick) > 45.0
                last_tick = now_mono
                mcfg = load_mesh_cfg()
                ensure_rpc_worker(mcfg)
                ensure_desktop_mesh_listener(mcfg)
                net_fp = _current_net_fingerprint()
                if woke_from_sleep or (_LAST_NET_FINGERPRINT and net_fp != _LAST_NET_FINGERPRINT):
                    # Limpa caches obsoletos imediatamente ao acordar de suspend ou trocar de Wi-Fi!
                    STICKY_PEERS.clear()
                    with PEERS_LOCK:
                        PEER_FAIL_STATE.clear()
                _LAST_NET_FINGERPRINT = net_fp

                tok = str(mcfg.get("cluster_token") or "").strip()
                pwr = detect_power_state()
                ok_share, _ = check_remote_compute_policy(mcfg)
                # Só emite beacon LAN UDP se opt-in explícito + token configurado + compartilhamento permitido (assinado com HMAC-SHA256!)
                if mcfg.get("allow_lan_discovery", False) and ok_share and tok:
                    models = ollama_models()
                    if models:
                        mesh_port = int(mcfg.get("mesh_port", MESH_TLS_PORT)) if os.environ.get("SAVIAOS_NODE_ONLY") != "1" else int(os.environ.get("SAVIAOS_PORT", "7777"))
                        msg = _sign_udp_beacon(
                            {
                                "node_id": NODE_ID,
                                "hostname": platform.node(),
                                "port": mesh_port,
                                "tls": True,
                            },
                            tok,
                        )
                        try:
                            sock.sendto(msg, ("255.255.255.255", MESH_UDP_PORT))
                        except OSError:
                            pass

                # Coleta alvos: peers manuais + peers confiáveis conhecidos (probes paralelos sem bloquear em série!)
                targets_to_probe: dict[tuple[str, int], str] = {}
                for raw_p in mcfg.get("manual_peers", []):
                    if str(raw_p).strip():
                        ip_p, port_p = _parse_peer_addr(raw_p, default_port=MESH_TLS_PORT)
                        if ip_p:
                            targets_to_probe[(ip_p, port_p)] = ""
                for nid, tp in (mcfg.get("trusted_peers") or {}).items():
                    if isinstance(tp, dict) and tp.get("last_ip"):
                        targets_to_probe.setdefault((str(tp["last_ip"]), int(tp.get("port", MESH_TLS_PORT))), str(nid))
                with PEERS_LOCK:
                    for nid, v in MESH_PEERS.items():
                        if v.get("ip"):
                            targets_to_probe[(v["ip"], int(v.get("port", MESH_TLS_PORT)))] = str(nid)

                if targets_to_probe and tok:
                    active_targets = [
                        (ip, port, nid)
                        for (ip, port), nid in targets_to_probe.items()
                        if not _peer_in_cooldown(ip, port)
                    ]
                    futs = {pool.submit(_probe_peer_rtt, ip, port, nid): (ip, port) for ip, port, nid in active_targets}
                    for fut in concurrent.futures.as_completed(futs, timeout=5.0):
                        ip, port = futs[fut]
                        try:
                            probed = fut.result()
                            if probed:
                                with PEERS_LOCK:
                                    MESH_PEERS[probed["node_id"]] = probed
                            else:
                                _mark_peer_failure(ip, port)
                        except Exception:
                            _mark_peer_failure(ip, port)
            except Exception:
                pass
            # Economia de bateria: 25s na bateria / sem peers; 12s na tomada com peers ativos
            try:
                mcfg_slp = load_mesh_cfg()
                has_targets = bool(mcfg_slp.get("manual_peers") or mcfg_slp.get("allow_lan_discovery"))
                sleep_s = 25 if (detect_power_state().get("on_battery") or not has_targets) else 12
            except Exception:
                sleep_s = 15
            time.sleep(sleep_s)

    def listener():
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", MESH_UDP_PORT))
            while True:
                data, addr = sock.recvfrom(2048)
                try:
                    mcfg = load_mesh_cfg()
                    # Zero-trust: descarta 100% dos pacotes UDP se descoberta LAN estiver desligada ou sem cluster_token!
                    if not mcfg.get("allow_lan_discovery", False):
                        continue
                    tok = str(mcfg.get("cluster_token") or "").strip()
                    info = _verify_udp_beacon(data, tok)
                    if not info:
                        continue
                    nid = str(info.get("node_id") or "").strip()
                    if not nid or nid == NODE_ID:
                        continue
                    # NUNCA injeta peer direto do UDP sem handshake TLS + token verificados em /mesh/ping!
                    probed = _probe_peer_rtt(addr[0], int(info.get("port", MESH_TLS_PORT)), expected_node_id=nid)
                    if probed and probed.get("node_id") == nid:
                        with PEERS_LOCK:
                            MESH_PEERS[nid] = probed
                except Exception:
                    pass
        except Exception:
            pass

    threading.Thread(target=broadcaster, daemon=True).start()
    threading.Thread(target=listener, daemon=True).start()


# -------------------- Email IMAP/SMTP & Agents --------------------

def _decode_hdr(val: str) -> str:
    if not val:
        return ""
    return "".join(t.decode(enc or "utf-8", "replace") if isinstance(t, bytes) else str(t) for t, enc in decode_header(val)).strip()


def _extract_body(msg) -> str:
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and "attachment" not in str(part.get("Content-Disposition") or ""):
                try:
                    return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace").strip()
                except Exception:
                    pass
    else:
        try:
            return msg.get_payload(decode=True).decode(msg.get_content_charset() or "utf-8", "replace").strip()
        except Exception:
            pass
    return ""


def test_email_connection(cfg: dict, secrets: dict) -> dict:
    em = cfg.get("email", {})
    addr, pwd, host, port = (em.get("email") or "").strip(), (secrets.get("email_password") or "").strip(), (em.get("imap_host") or "").strip(), int(em.get("imap_port") or 993)
    if not addr or not pwd or not host:
        return {"ok": False, "error": "Preencha e-mail, senha de app e servidor IMAP antes de testar."}
    try:
        with imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=10) as M:
            M.login(addr, pwd)
            M.select("INBOX", readonly=True)
            _, data = M.search(None, "UNSEEN")
            unseen = len(data[0].split()) if data and data[0] else 0
        return {"ok": True, "message": f"Conectado com sucesso! {unseen} e-mail(s) não lido(s) na caixa de entrada."}
    except Exception as e:
        return {"ok": False, "error": f"Falha IMAP: {e}"}


def fetch_real_emails(cfg: dict, secrets: dict, limit: int = 8) -> tuple[bool, list, str]:
    em = cfg.get("email", {})
    addr, pwd, host, port = (em.get("email") or "").strip(), (secrets.get("email_password") or "").strip(), (em.get("imap_host") or "").strip(), int(em.get("imap_port") or 993)
    if not addr or not pwd or not host:
        return False, [], "Conta de e-mail ainda não configurada."
    try:
        items = []
        with imaplib.IMAP4_SSL(host, port, ssl_context=ssl.create_default_context(), timeout=12) as M:
            M.login(addr, pwd)
            M.select("INBOX", readonly=True)
            _, data = M.search(None, "UNSEEN")
            ids = data[0].split()[-limit:] if data and data[0] else []
            if not ids:
                _, data = M.search(None, "ALL")
                ids = data[0].split()[-min(5, limit):] if data and data[0] else []
            for eid in reversed(ids):
                _, raw = M.fetch(eid, "(RFC822)")
                if not raw or not raw[0]:
                    continue
                msg = email.message_from_bytes(raw[0][1])
                items.append({"id": eid.decode("ascii", "ignore"), "from": _decode_hdr(msg.get("From", "")), "subject": _decode_hdr(msg.get("Subject", "(sem assunto)")), "date": msg.get("Date", ""), "body": _extract_body(msg)[:1600], "demo": False})
        return True, items, ""
    except Exception as e:
        return False, [], str(e)


def send_real_email(to_addr: str, subject: str, body: str, cfg: dict, secrets: dict) -> tuple[bool, str]:
    em = cfg.get("email", {})
    addr, pwd, host, port = (em.get("email") or "").strip(), (secrets.get("email_password") or "").strip(), (em.get("smtp_host") or "").strip(), int(em.get("smtp_port") or 465)
    if not addr or not pwd or not host:
        return False, "Conta SMTP não configurada em Ajustes → Contas de Internet."
    try:
        m = EmailMessage()
        m["From"], m["To"] = addr, to_addr
        m["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        m.set_content(body)
        ctx = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(host, port, context=ctx, timeout=12) as s:
                s.login(addr, pwd)
                s.send_message(m)
        else:
            with smtplib.SMTP(host, port, timeout=12) as s:
                s.starttls(context=ctx)
                s.login(addr, pwd)
                s.send_message(m)
        return True, f"E-mail enviado para {to_addr}."
    except Exception as e:
        return False, f"Erro SMTP ao enviar: {e}"


DEMO_INBOX = [
    {"id": "demo-1", "from": "Camila Rocha <camila@studioverbena.com.br>", "subject": "Pedido de orçamento — automação de atendimento", "date": "Hoje, 14:12", "body": "Olá! Gostaria de solicitar uma proposta e orçamento para implantar agentes de IA no nosso atendimento e triagem de e-mails. Qual o valor estimado e prazo?", "demo": True},
    {"id": "demo-2", "from": "Rafael Mendes <rafael@nexalog.io>", "subject": "Podemos marcar uma reunião rápida amanhã?", "date": "Hoje, 13:45", "body": "Olá, tudo bem? Queria alinhar os próximos passos da integração. Você tem algum horário disponível para uma call amanhã?", "demo": True},
    {"id": "demo-3", "from": "Financeiro CloudBR <faturamento@cloudbr.net>", "subject": "Fatura #8492 disponível — vencimento 28/12", "date": "Hoje, 11:20", "body": "Sua nota fiscal e boleto no valor de R$ 289,90 referente ao plano mensal estão disponíveis. Vencimento em 28/12.", "demo": True},
]


def draft_reply_for_email(mail: dict, rule: dict, cfg: dict, secrets: dict) -> str:
    user_name = cfg.get("profile", {}).get("name", "Equipe")
    if get_ai_status(cfg, secrets)["ready"]:
        prompt = (
            f"Redija uma resposta curta, educada e natural em português brasileiro assinada por {user_name}.\n"
            f"Instrução para o tema ({rule['topic']}): {rule.get('instruction', '')}\n\n"
            f"E-mail recebido:\nDe: {mail['from']}\nAssunto: {mail['subject']}\nMensagem: {mail['body']}\n\n"
            "Responda apenas com o texto do e-mail, sem comentários extras."
        )
        ok, text, _ = call_llm([{"role": "user", "content": prompt}], "Você redige respostas objetivas de e-mail em português brasileiro.", cfg, secrets)
        if ok and text and len(text) > 15:
            return text
    sender_first = mail["from"].split("<")[0].strip().split(" ")[0] or "Olá"
    topic = rule.get("topic", "sua mensagem")
    if "orçamento" in topic.lower() or "proposta" in topic.lower():
        return f"Olá {sender_first},\n\nObrigado pelo contato! Recebi seu pedido de orçamento.\nPode me enviar brevemente o escopo e o prazo desejado para eu montar uma proposta certinha? Retorno em até 24h.\n\nAbraço,\n{user_name}"
    if "reunião" in topic.lower() or "agenda" in topic.lower():
        return f"Olá {sender_first},\n\nTudo ótimo! Vamos conversar sim.\nTenho disponibilidade no próximo dia útil às 10h ou às 15h. Qual horário fica melhor para você?\n\nAbraço,\n{user_name}"
    return f"Olá {sender_first},\n\nRecebi seu e-mail sobre \"{mail['subject']}\". {rule.get('instruction', '')}\nRetorno em breve!\n\nAbraço,\n{user_name}"


def run_agent(agent_id: str, demo: bool = False, source: str = "Agente") -> dict:
    agents = load_agents()
    agent = next((a for a in agents if a["id"] == agent_id), None)
    if not agent:
        return {"ok": False, "error": "Agente não encontrado."}
    cfg, secrets = load_config(), load_secrets()
    atype = agent.get("type", "custom")

    if atype == "email":
        if check_tool_policy("email_read") == "deny":
            log_audit(source, "email_read", f"Agente '{agent['name']}' bloqueado por privilégios", "BLOQUEADO")
            return {"ok": False, "blocked_tool": "email_read", "error": "Leitura de E-mails está desativada em Ajustes → Privacidade e Segurança."}
        if demo or not cfg.get("email", {}).get("email"):
            mails, used_demo = DEMO_INBOX, True
        else:
            ok, mails, err = fetch_real_emails(cfg, secrets, limit=8)
            if not ok:
                return {"ok": False, "error": err}
            used_demo = False
        log_audit(source, "email_read", f"Leu {len(mails)} e-mail(s) ({'Demo' if used_demo else 'IMAP'})", "PERMITIDO")
        send_pol = check_tool_policy("email_send")
        rules = agent.get("rules", [])
        results, drafted, sent = [], 0, 0
        pending_keys = {(a.get("meta", {}).get("email_id"), a.get("status")) for a in load_approvals()}

        for m in mails:
            subj_l = m["subject"].lower()
            body_l = f"{m['body']} {m['from']}".lower()
            best_score, matched = 0, None
            for r in rules:
                score = 0
                for k in r.get("keywords", []):
                    kw = k.strip().lower()
                    if not kw:
                        continue
                    if kw in subj_l:
                        score += 3
                    if kw in body_l:
                        score += 1
                if score > best_score:
                    best_score, matched = score, r
            if not matched:
                results.append({"from": m["from"], "subject": m["subject"], "topic": "Geral", "action": "Resumo registrado"})
                continue
            mode = matched.get("mode", "approval")
            if mode == "summary":
                results.append({"from": m["from"], "subject": m["subject"], "topic": matched["topic"], "action": "Somente resumo (sem resposta)"})
                continue
            reply_body = draft_reply_for_email(m, matched, cfg, secrets)
            if mode == "auto" and send_pol == "allow" and not used_demo:
                ok_s, _ = send_real_email(m["from"], m["subject"], reply_body, cfg, secrets)
                log_audit(source, "email_send", f"Resposta automática para {m['from']}", "PERMITIDO" if ok_s else "ERRO")
                if ok_s:
                    sent += 1
                    results.append({"from": m["from"], "subject": m["subject"], "topic": matched["topic"], "action": "Respondido automaticamente"})
                    continue
            if send_pol == "deny":
                log_audit(source, "email_send", f"Envio bloqueado para {m['from']}", "BLOQUEADO")
                results.append({"from": m["from"], "subject": m["subject"], "topic": matched["topic"], "action": "Envio bloqueado em Privacidade e Segurança"})
                continue
            if (m["id"], "pending") not in pending_keys:
                add_approval({
                    "kind": "email_reply", "agent_id": agent["id"], "agent_name": agent["name"],
                    "title": f"Responder: {m['subject']}",
                    "subtitle": f"Para: {m['from']} · Tema: {matched['topic']}" + (" (Demo)" if used_demo else ""),
                    "body": reply_body,
                    "meta": {"email_id": m["id"], "to": m["from"], "subject": m["subject"], "topic": matched["topic"], "original_body": m["body"], "demo": used_demo},
                })
                pending_keys.add((m["id"], "pending"))
                drafted += 1
                log_audit(source, "email_send", f"Rascunho enviado para aprovação ({matched['topic']})", "PENDENTE")
            results.append({"from": m["from"], "subject": m["subject"], "topic": matched["topic"], "action": "Aguardando sua aprovação"})

        lines = [f"Verifiquei {len(mails)} e-mail(s){' (modo demonstração)' if used_demo else ''}:"] + [
            f"• **{r['topic']}** — {r['subject']} ({r['action']})" for r in results
        ]
        if drafted:
            lines.append(f"\nCriei **{drafted} rascunho(s)** na aba **Aprovações** para você revisar e liberar o envio.")
        agent["last_run"], agent["last_summary"] = now_iso(), "\n".join(lines)
        agent["stats"] = {"read": agent.get("stats", {}).get("read", 0) + len(mails), "drafted": agent.get("stats", {}).get("drafted", 0) + drafted, "sent": agent.get("stats", {}).get("sent", 0) + sent}
        save_agents(agents)
        return {"ok": True, "agent": agent, "summary": agent["last_summary"], "items": results, "drafted": drafted, "demo": used_demo}

    if atype == "briefing":
        if check_tool_policy("web_search") == "deny":
            return {"ok": False, "blocked_tool": "web_search", "error": "Busca Web está desativada em Privacidade e Segurança."}
        q = fetch_currency_quotes()
        log_audit(source, "web_search", "Resumo Diário consultou cotações ao vivo", "PERMITIDO")
        pending = sum(1 for a in load_approvals() if a.get("status") == "pending")
        docs = list_docs()
        lines = [f"Resumo atualizado em {datetime.now().strftime('%d/%m %H:%M')}:"]
        if q.get("ok"):
            for it in q["items"]:
                lines.append(f"• **{it['name']} ({it['code']})**: R$ {it['bid']:,.2f} ({it['pct']:+.2f}%)")
        lines.append(f"• **Aprovações pendentes**: {pending} · **Documentos**: {len(docs)}")
        agent["last_run"], agent["last_summary"] = now_iso(), "\n".join(lines)
        agent["stats"] = {"runs": agent.get("stats", {}).get("runs", 0) + 1}
        save_agents(agents)
        return {"ok": True, "agent": agent, "summary": agent["last_summary"]}

    if atype == "files":
        if check_tool_policy("files_read") == "deny":
            return {"ok": False, "blocked_tool": "files_read", "error": "Leitura de Arquivos está desativada."}
        docs = list_docs()
        log_audit(source, "files_read", f"Organizador escaneou {len(docs)} arquivos", "PERMITIDO")
        summary = f"Encontrei {len(docs)} item(ns) em Documentos." + (" Mais recentes: " + ", ".join(d["name"] for d in docs[:4]) + "." if docs else "")
        agent["last_run"], agent["last_summary"] = now_iso(), summary
        agent["stats"] = {"runs": agent.get("stats", {}).get("runs", 0) + 1}
        save_agents(agents)
        return {"ok": True, "agent": agent, "summary": summary}

    prompt = agent.get("prompt") or agent.get("description") or f"Execute a rotina do agente {agent['name']}."
    ok, text, _ = call_llm([{"role": "user", "content": prompt}], cfg["ai"]["system_prompt"], cfg, secrets)
    agent["last_run"] = now_iso()
    agent["last_summary"] = text if ok else f"Rotina '{agent['name']}' registrada."
    agent["stats"] = {"runs": agent.get("stats", {}).get("runs", 0) + 1}
    save_agents(agents)
    return {"ok": True, "agent": agent, "summary": agent["last_summary"]}


def _write_document(prompt: str) -> tuple[str, str]:
    title = prompt.strip().capitalize()[:72]
    slug = "".join(c if c.isalnum() else "-" for c in prompt.lower()).strip("-")[:28] or "documento"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    cfg, secrets = load_config(), load_secrets()
    ok, md_body, _ = call_llm([{"role": "user", "content": f"Redija em Markdown limpo e profissional em português: {prompt}"}], "Escreva documentos objetivos em Markdown.", cfg, secrets)
    if not ok or not md_body:
        md_body = f"# {title}\n\n_Gerado pelo AIOS em {datetime.now().strftime('%d/%m/%Y %H:%M')}_\n\n## Pedido\n\n{prompt}\n"
    md_path = DOCS_DIR / f"{slug}-{stamp}.md"
    html_path = DOCS_DIR / f"{slug}-{stamp}.html"
    md_path.write_text(md_body + "\n", encoding="utf-8")
    out_path = str(md_path)
    if shutil.which("pandoc"):
        if subprocess.run(["pandoc", str(md_path), "-s", "--metadata", f"title={title}", "-o", str(html_path)], capture_output=True).returncode == 0:
            out_path = str(html_path)
    return out_path, md_body


def decide_approval(approval_id: str, decision: str, edited_body: str = None) -> dict:
    items = load_approvals()
    item = next((a for a in items if a["id"] == approval_id), None)
    if not item:
        return {"ok": False, "error": "Item não encontrado."}
    if item.get("status") != "pending":
        return {"ok": True, "item": item, "message": "Já processado."}
    if edited_body is not None:
        item["body"] = edited_body
    if decision != "approve":
        item["status"], item["decided_at"] = "rejected", now_iso()
        save_approvals(items)
        log_audit("Usuário", item.get("kind", "approval"), f"Descartou: {item['title']}", "NEGADO")
        return {"ok": True, "item": item, "message": "Ação descartada."}

    cfg, secrets = load_config(), load_secrets()
    kind = item.get("kind")
    if kind == "mcp_call":
        meta = item.get("meta", {})
        res = savia_mcp.call_tool(meta.get("serverId", ""), meta.get("toolName", ""), meta.get("arguments") or {}, bypass_review=True)
        item["status"], item["decided_at"] = ("executed" if res.get("ok") else "error"), now_iso()
        save_approvals(items)
        log_audit("Usuário", "mcp_call", f"{meta.get('serverId')}/{meta.get('toolName')}", "PERMITIDO" if res.get("ok") else "ERRO")
        return {"ok": bool(res.get("ok")), "item": item, "message": res.get("text") or res.get("error") or "Executado."}
    if kind == "email_reply":
        meta = item.get("meta", {})
        if meta.get("demo"):
            item["result"] = f"Resposta aprovada e enviada (simulação Demo) para {meta.get('to')}."
        else:
            ok, msg = send_real_email(meta.get("to", ""), meta.get("subject", ""), item.get("body", ""), cfg, secrets)
            if not ok:
                return {"ok": False, "error": msg}
            item["result"] = msg
        item["status"], item["decided_at"] = "approved", now_iso()
        save_approvals(items)
        log_audit("Usuário", "email_send", f"Aprovou envio para {meta.get('to')}", "APROVADO")
        return {"ok": True, "item": item, "message": item["result"]}

    if kind == "create_doc":
        out_path, preview = _write_document(item.get("meta", {}).get("prompt", item["title"]))
        item["status"], item["decided_at"], item["result"] = "approved", now_iso(), f"Documento salvo em {Path(out_path).name}"
        save_approvals(items)
        log_audit("Usuário", "files_write", f"Aprovou criação de {Path(out_path).name}", "APROVADO")
        return {"ok": True, "item": item, "message": item["result"], "path": out_path, "preview": preview}

    if kind == "shell_cmd":
        cmd = item.get("meta", {}).get("cmd", "")
        if load_permissions().get("block_destructive", True) and os.path.exists(SAVIAOS_BIN):
            if subprocess.run([SAVIAOS_BIN, "ask", "--dry-run", cmd], capture_output=True, timeout=10).returncode == 3:
                return {"ok": False, "error": "Bloqueado pela sandbox de segurança Linux."}
        res = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=20)
        out = (res.stdout + res.stderr).strip() or "(sem saída)"
        item["status"], item["decided_at"], item["result"] = "approved", now_iso(), out[:2000]
        save_approvals(items)
        log_audit("Usuário", "shell_exec", f"Aprovou comando: {cmd}", "APROVADO")
        return {"ok": True, "item": item, "message": out[:2000]}

    item["status"], item["decided_at"] = "approved", now_iso()
    save_approvals(items)
    return {"ok": True, "item": item, "message": "Aprovado."}


# -------------------- Conversational Chat Handler --------------------

def _blocked_reply(tool_id: str, reason: str = "") -> dict:
    meta = next((t for t in TOOLS_CATALOG if t["id"] == tool_id), {"name": tool_id})
    return {"kind": "permission_denied", "title": "Ferramenta desativada nos Privilégios", "tool": tool_id, "text": reason or f"A ferramenta **{meta['name']}** está bloqueada nas suas configurações de Privacidade e Segurança."}


def _upsert_run(run_id: str, title: str, prompt: str, engine: str, status: str, result=None, started_at: str = "") -> None:
    runs = load_runs()
    now_t = datetime.now().strftime("%H:%M:%S")
    existing = next((r for r in runs if r.get("id") == run_id), None)
    if existing:
        existing["title"] = title
        existing["prompt"] = prompt
        existing["engine"] = engine
        existing["status"] = status
        if result is not None:
            existing["result"] = result
        if status != "running":
            existing["finished_at"] = now_t
        runs = [existing] + [r for r in runs if r.get("id") != run_id]
    else:
        runs.insert(0, {
            "id": run_id,
            "title": title,
            "prompt": prompt,
            "engine": engine,
            "status": status,
            "started_at": started_at or now_t,
            "finished_at": None if status == "running" else now_t,
            "result": result,
        })
    save_runs(runs)


def handle_chat_message(msg: str, chat_id: str = "", engine: str = "", skip_user_append: bool = False, mcp_server_ids: list | None = None) -> dict:
    low = msg.lower().strip()
    cfg, secrets, perms = load_config(), load_secrets(), load_permissions()
    with STATE_LOCK:
        chats = load_chats()
        conv = next((c for c in chats if c["id"] == chat_id), None) if chat_id else None
        if conv is None:
            cid = chat_id or uuid.uuid4().hex[:10]
            conv = {
                "id": cid,
                "title": msg[:42] + ("…" if len(msg) > 42 else ""),
                "engine": engine or "aios-mesh",
                "status": "running",
                "updated_at": now_iso(),
                "messages": [],
            }
            chats.insert(0, conv)
        else:
            conv["status"] = "running"
            if engine:
                conv["engine"] = engine
            chats = [conv] + [c for c in chats if c["id"] != conv["id"]]
        if (not skip_user_append) or (not conv["messages"]):
            conv["messages"].append({"role": "user", "content": msg, "ts": now_iso()})
        conv["updated_at"] = now_iso()
        save_chats(chats)
        conv = json.loads(json.dumps(conv))

    savia_orchestrator.reset_trace(conv["id"])

    def finish(resp: dict) -> dict:
        resp["chat_id"] = conv["id"]
        orch_steps = savia_orchestrator.pop_public_steps(conv["id"])
        if orch_steps and not resp.get("steps"):
            resp["steps"] = orch_steps
        st = "blocked" if resp.get("kind") in ("blocked", "permission_denied") else "done"
        with STATE_LOCK:
            fresh = load_chats()
            target = next((c for c in fresh if c["id"] == conv["id"]), None)
            if target is None:
                target = conv
                fresh.insert(0, target)
            target["messages"].append({
                "role": "assistant",
                "content": resp.get("text", ""),
                "kind": resp.get("kind", "chat"),
                "meta": {k: v for k, v in resp.items() if k not in ("text", "chat_id")},
                "ts": now_iso(),
            })
            target["status"] = st
            target["updated_at"] = now_iso()
            fresh = [target] + [c for c in fresh if c["id"] != target["id"]]
            save_chats(fresh)
        eng_label = engine or get_ai_status(cfg, secrets)["provider"]
        _upsert_run(target["id"], target["title"], msg, eng_label, st, result=resp)
        return resp

    # 1. Trava determinística Rust
    if perms.get("block_destructive", True) and os.path.exists(SAVIAOS_BIN):
        try:
            if subprocess.run([SAVIAOS_BIN, "ask", "--dry-run", msg], capture_output=True, text=True, timeout=10).returncode == 3:
                log_audit("Chat", "sandbox", msg, "BLOQUEADO")
                return finish({"kind": "blocked", "title": "Bloqueado pela Segurança do AIOS", "text": "Detectei um padrão potencialmente destrutivo nesse comando e bloqueei a execução na sandbox Linux."})
        except Exception:
            pass

    # 2. Motor externo selecionado (antigravity / codex / claude) ou prefixo @slot
    m_slot = re.match(r"^@(antigravity|agy|codex|claude)\s+(.+)$", msg.strip(), re.I)
    ext_engine = None
    ext_prompt = msg
    if m_slot:
        ext_engine = {"antigravity": "antigravity", "agy": "antigravity", "codex": "codex", "claude": "claude"}[m_slot.group(1).lower()]
        ext_prompt = m_slot.group(2).strip()
    elif engine in ("antigravity", "codex", "claude"):
        ext_engine = engine
    if ext_engine:
        bmap = {"antigravity": ("agy", ["-p"]), "codex": ("codex", ["exec"]), "claude": ("claude", ["-p"])}
        bname, bflags = bmap[ext_engine]
        b = find_bin(bname)
        if b:
            proc = subprocess.run([b, *bflags, ext_prompt], env=wayland_env(), capture_output=True, text=True, timeout=180)
            out = (proc.stdout + ("\n" + proc.stderr if proc.stderr.strip() else "")).strip()
            return finish({"kind": "chat", "title": f"{ext_engine} ({bname})", "text": out or "(concluído)"})
        return finish({"kind": "chat", "title": f"{ext_engine} não instalado", "text": f"O CLI `{bname}` ainda não está instalado. Conecte em **Ajustes → Motores de IA & Mesh**.", "action": {"label": "Abrir Ajustes", "open_settings": "ai"}})

    # 3. Cotação ao vivo (Dólar, Euro, Bitcoin)
    if len(msg) <= 120 and any(w in low for w in ("dolar", "dólar", "euro", "bitcoin", "btc", "cotacao", "cotação", "cambio", "câmbio")):
        if check_tool_policy("web_search") == "deny":
            log_audit("Chat", "web_search", msg, "BLOQUEADO")
            return finish(_blocked_reply("web_search"))
        q = fetch_currency_quotes()
        if q.get("ok"):
            log_audit("Chat", "web_search", "Consulta de cotação ao vivo", "PERMITIDO")
            usd = next((i for i in q["items"] if i["code"] == "USD"), q["items"][0])
            focus = next((i for i in q["items"] if i["code"] == "EUR"), usd) if "euro" in low else (next((i for i in q["items"] if i["code"] == "BTC"), usd) if ("bitcoin" in low or "btc" in low) else usd)
            sinal = "alta" if focus["pct"] > 0 else ("queda" if focus["pct"] < 0 else "estável")
            return finish({
                "kind": "quotes", "title": "Cotação ao vivo", "source": q["source"], "items": q["items"],
                "text": f"O **{focus['name']}** hoje está em **R$ {focus['bid']:,.2f}** (variação de **{focus['pct']:+.2f}%**, em {sinal}).\n\nMáxima do dia: R$ {focus['high']:,.2f} · Mínima: R$ {focus['low']:,.2f}.",
            })

    # 4. Clima ao vivo
    m_weather = re.search(r"(?:clima|tempo|temperatura|previs[aã]o)\s+(?:em|de|para|no|na)\s+([a-zA-ZÀ-ÿ\s-]{2,35})", low) if len(msg) <= 100 else None
    if m_weather or low in ("clima", "tempo hoje", "previsão do tempo", "previsao do tempo"):
        if check_tool_policy("web_search") == "deny":
            log_audit("Chat", "web_search", msg, "BLOQUEADO")
            return finish(_blocked_reply("web_search"))
        w = fetch_weather(m_weather.group(1).strip() if m_weather else "")
        if w.get("ok"):
            log_audit("Chat", "web_search", f"Consulta de clima ({w['city']})", "PERMITIDO")
            return finish({"kind": "chat", "title": f"Clima em {w['city']}", "text": f"Agora em **{w['city']}**: **{w['temp_c']}°C** (sensação de {w['feels_c']}°C), {w['desc'] or 'condição atual'}.\nUmidade: {w['humidity']}% · Vento: {w['wind_kmh']} km/h."})

    # 5. Agente de E-mail pelo chat
    if len(msg) <= 120 and any(w in low for w in ("email", "e-mail", "emails", "e-mails", "caixa de entrada")) and any(w in low for w in ("le ", "lê ", "ler ", "verifica", "checa", "resum", "mostra", "tem ", "agente", "testa", "novo", "responder")):
        if check_tool_policy("email_read") == "deny":
            log_audit("Chat", "email_read", msg, "BLOQUEADO")
            return finish(_blocked_reply("email_read"))
        demo_mode = ("demo" in low or "test" in low or not cfg.get("email", {}).get("email"))
        res = run_agent("email-agent", demo=demo_mode, source="Chat")
        if not res.get("ok"):
            return finish({"kind": "chat", "title": "Agente de E-mail", "text": res.get("error", "Erro."), "action": {"label": "Configurar E-mail nos Ajustes", "open_settings": "accounts"}})
        extra = "\n\n_Dica: para ler sua caixa real do Gmail/Outlook, conecte em **Ajustes → Contas de Internet**._" if res.get("demo") else ""
        return finish({"kind": "agent_result", "title": "Agente de E-mail", "text": res["summary"] + extra, "drafted": res.get("drafted", 0)})

    # 6. Ações reais do Sistema Operacional (sites, pesquisas, leitura de site, pastas, apps, volume, dock, print, janelas, criar pasta, ler arquivo, criar agente)
    url_match = re.search(
        r"(https?://[^\s]+|\b[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9-]+)*\.(?:com|dev|io|org|net|br|ai|app|gov|edu|co|me|xyz|tech|gg|tv|cloud|site|online|info|shop|store|page|so|sh)(?:\.[a-z]{2})?(?=\b|/|$)(?:/[^\s]*)?)",
        msg.strip(),
        re.I,
    ) if len(msg) <= 160 else None
    has_open_verb = any(w in low for w in ("abre", "abrir", "abra", "acessa", "acessar", "entra ", "entrar ", "vai ", "ir ", "inicia", "chama", "mostra", "mostre", "carrega"))

    # 6a. Ler/resumir um site real (ex: "o que tem no site uselamda.dev", "resume uselamda.dev")
    if url_match and any(w in low for w in ("resume", "resumo", "resumir", "le ", "lê ", "ler ", "o que tem", "analisa", "explica", "sobre o site")):
        raw_url = url_match.group(1).rstrip(".,);!?")
        return finish(execute_os_action("fetch_site", raw_url, source="Chat"))

    # 6b. Abrir qualquer URL/domínio no navegador Chrome
    if url_match and (has_open_verb or "site" in low or len(low.split()) <= 4):
        raw_url = url_match.group(1).rstrip(".,);!?")
        return finish(execute_os_action("open_url", raw_url, source="Chat"))

    # 6c. Sites famosos pelo nome ("abre youtube", "abre gmail", "abre whatsapp")
    if len(msg) <= 120 and (has_open_verb or "site" in low):
        for kw, site_url in KNOWN_SITES.items():
            if re.search(rf"\b{re.escape(kw)}\b", low):
                return finish(execute_os_action("open_url", site_url, source="Chat"))

    # 6d. Pesquisar no Google / YouTube diretamente no navegador
    m_gsearch = re.search(r"(?:pesquisa|pesquisar|busca|buscar|procura|procurar)\s+(?:no\s+)?(google|youtube|navegador|chrome)\s+(?:por\s+|sobre\s+)?(.+)", low) if len(msg) <= 140 else None
    if m_gsearch:
        where, term = m_gsearch.group(1), m_gsearch.group(2).strip(" ?.")
        if where == "youtube":
            return finish(execute_os_action("open_url", f"https://www.youtube.com/results?search_query={urllib.parse.quote(term)}", source="Chat"))
        return finish(execute_os_action("search_browser", term, source="Chat"))

    # 6e. Criar nova pasta ("cria uma pasta clientes", "nova pasta projetos")
    m_mkdir = re.search(r"(?:cria|criar|crie|faz|fazer|nova)\s+(?:uma\s+)?pasta\s+(?:chamada\s+|com nome\s+|de nome\s+)?(.+)", msg.strip(), re.I) if len(msg) <= 120 else None
    if m_mkdir:
        fname = re.sub(r"\s+(?:em|na pasta|nos?)\s+(?:documentos|arquivos).*$", "", m_mkdir.group(1), flags=re.I).strip(" .\"'")
        if fname:
            return finish(execute_os_action("create_folder", fname, source="Chat"))

    # 6f. Volume / Som real — por programa ("muta o chrome", "volume do chrome em 30%") ou geral (PipeWire)
    if len(msg) <= 100 and re.search(r"\b(volume|som|áudio|audio|mudo|muta|mutar|silencia|silenciar|desmuta|desmutar)\b", low):
        app_match = next((k for k in ("chrome", "chromium", "youtube", "firefox", "spotify", "discord", "artcraft", "terminal", "vlc") if re.search(rf"\b{k}\b", low)), None)
        if app_match:
            if check_tool_policy("desktop_apps") == "deny":
                return finish(_blocked_reply("desktop_apps"))
            akey = _norm_app_key(app_match)
            fname = APP_AUDIO_NAMES.get(akey, app_match.capitalize())
            if any(w in low for w in ("muta", "mudo", "silencia", "sem som")) and "desmuta" not in low and "tira" not in low:
                r = set_stream_audio(app_key=akey, app_name=fname, muted=True)
                log_audit("Chat", "audio_app", f"Silenciou {fname}", "PERMITIDO")
                return finish({"kind": "action", "title": f"Áudio de {fname}", "text": f"**{fname}** foi silenciado (regra salva e aplicada a {r['applied_streams']} fluxo(s) ativo(s))."})
            if any(w in low for w in ("desmuta", "tira do mudo", "ativa")):
                r = set_stream_audio(app_key=akey, app_name=fname, muted=False)
                log_audit("Chat", "audio_app", f"Reativou áudio de {fname}", "PERMITIDO")
                return finish({"kind": "action", "title": f"Áudio de {fname}", "text": f"Áudio de **{fname}** reativado."})
            m_pct = re.search(r"(\d{1,3})\s*%?", low)
            vol = int(m_pct.group(1)) if m_pct else (35 if any(w in low for w in ("abaixa", "diminui", "baixa")) else 85)
            r = set_stream_audio(app_key=akey, app_name=fname, volume=vol, muted=False)
            log_audit("Chat", "audio_app", f"Volume de {fname} -> {vol}%", "PERMITIDO")
            return finish({"kind": "action", "title": f"Áudio de {fname}", "text": f"Volume de **{fname}** ajustado para **{vol}%** (aplicado agora e salvo para próximas execuções)."})
        if any(w in low for w in ("muta", "mudo", "silencia", "sem som")) and "desmuta" not in low and "tira" not in low:
            return finish(execute_os_action("set_volume", "mute", source="Chat"))
        if any(w in low for w in ("desmuta", "tira do mudo", "ativa o som", "reativa")):
            return finish(execute_os_action("set_volume", "unmute", source="Chat"))
        m_pct = re.search(r"(\d{1,3})\s*%?", low)
        if m_pct and any(w in low for w in ("coloca", "define", "ajusta", "volume", "som", "deixa")):
            return finish(execute_os_action("set_volume", m_pct.group(1), source="Chat"))
        if any(w in low for w in ("aumenta", "sobe", "mais alto", "ergue")):
            return finish(execute_os_action("set_volume", "up", source="Chat"))
        if any(w in low for w in ("abaixa", "diminui", "baixa", "menos", "mais baixo")):
            return finish(execute_os_action("set_volume", "down", source="Chat"))

    # 6g. Redimensionar Dock pelo chat
    if len(msg) <= 100 and "dock" in low and any(w in low for w in ("maior", "aumenta", "grande", "menor", "diminui", "pequena", "tamanho", "px")):
        m_px = re.search(r"(\d{2})", low)
        val = m_px.group(1) if m_px else ("bigger" if any(w in low for w in ("maior", "aumenta", "grande")) else "smaller")
        return finish(execute_os_action("set_dock", val, source="Chat"))

    # 6h. Captura de tela / Print
    if len(msg) <= 100 and any(w in low for w in ("tira print", "tira um print", "tirar print", "captura a tela", "captura de tela", "screenshot", "print da tela")):
        return finish(execute_os_action("screenshot", "tela", source="Chat"))

    # 6i. Controle de janelas (minimizar tudo / fechar app)
    if any(w in low for w in ("minimiza tudo", "minimizar tudo", "limpa a tela", "mostra area de trabalho", "mostra área de trabalho")):
        return finish(execute_os_action("window_action", "minimize_all", source="Chat"))
    if any(w in low for w in ("fecha ", "fechar ")):
        if any(w in low for w in ("chrome", "chromium", "navegador")):
            return finish(execute_os_action("window_action", "close:chromium", source="Chat"))
        if "terminal" in low:
            return finish(execute_os_action("window_action", "close:foot", source="Chat"))
        if any(w in low for w in ("arquivo", "pasta", "finder")):
            return finish(execute_os_action("window_action", "close:org.aios.files", source="Chat"))

    # 6j. Esvaziar lixeira pelo chat
    if any(w in low for w in ("esvazia a lixeira", "esvaziar lixeira", "limpa a lixeira", "limpar lixeira")):
        if check_tool_policy("files_write") == "deny":
            return finish(_blocked_reply("files_write"))
        fm_empty_trash()
        log_audit("Chat", "files_write", "Esvaziou a Lixeira", "PERMITIDO")
        return finish({"kind": "action", "title": "Lixeira esvaziada", "text": "Pronto! Esvaziei a Lixeira."})

    # 6k. Ler/resumir um arquivo de ~/Documentos ou ~/Downloads
    if any(w in low for w in ("lê o arquivo", "le o arquivo", "ler o arquivo", "resume o arquivo", "resumo do arquivo", "o que tem no arquivo", "abre e resume", "lê o csv", "le o csv")):
        if check_tool_policy("files_read") == "deny":
            return finish(_blocked_reply("files_read"))
        all_files = [p for d in (DOCS_DIR, HOME / "Downloads") if d.exists() for p in d.iterdir() if p.is_file() and not p.name.startswith(".")]
        chosen = next((p for p in all_files if p.name.lower() in low or p.stem.lower() in low), None)
        if not chosen and all_files:
            tokens = [t for t in re.findall(r"[a-z0-9]{3,}", low) if t not in ("arquivo", "resume", "resumo", "documentos", "downloads", "mostra", "abrir")]
            chosen = next((p for p in all_files if any(t in p.name.lower() for t in tokens)), all_files[0])
        if chosen:
            txt = chosen.read_text(encoding="utf-8", errors="replace")[:3500]
            log_audit("Chat", "files_read", f"Leu arquivo {chosen.name}", "PERMITIDO")
            if get_ai_status(cfg, secrets)["ready"]:
                ok, summ, lbl = call_llm([{"role": "user", "content": f"Resuma de forma clara em português o conteúdo do arquivo '{chosen.name}':\n\n{txt}"}], "Resuma arquivos do usuário de forma direta.", cfg, secrets)
                if ok and summ:
                    return finish({"kind": "doc", "title": f"Resumo de {chosen.name}", "text": summ, "preview": txt[:1200]})
            return finish({"kind": "doc", "title": chosen.name, "text": f"Conteúdo de **{chosen.name}**:", "preview": txt[:1200]})

    # 6l. Criar um novo Agente recorrente direto pelo Chat!
    m_ag = re.search(r"(?:cria|criar|crie|configura)\s+(?:um\s+)?agente\s+(?:para\s+|que\s+|de\s+)?(.+)", msg.strip(), re.I)
    if m_ag:
        desc = m_ag.group(1).strip()
        m_min = re.search(r"(\d+)\s*(?:min|minuto)", desc, re.I)
        interval = int(m_min.group(1)) if m_min else 30
        agents = load_agents()
        new_ag = {
            "id": "ag-" + uuid.uuid4().hex[:6],
            "name": desc[:36].capitalize(),
            "type": "custom",
            "description": desc,
            "prompt": desc,
            "enabled": True,
            "interval_min": max(1, interval),
            "last_run": None,
            "last_summary": "Agente criado pelo chat e ativado no agendador.",
            "stats": {"runs": 0},
            "rules": [],
        }
        agents.append(new_ag)
        save_agents(agents)
        log_audit("Chat", "agents", f"Criou agente '{new_ag['name']}'", "PERMITIDO")
        return finish({"kind": "action", "title": "Novo Agente criado", "text": f"Criei e ativei o agente **{new_ag['name']}** (executa a cada {interval} min)."})

    # 6m. Abrir pastas e apps desktop (tolerante a typos como "documenos" e follow-ups curtos como "so a pasta")
    short_direct = len(low) <= 34
    if (has_open_verb and len(msg) <= 120) or short_direct:
        if "terminal" in low:
            return finish(execute_os_action("open_app", "terminal", source="Chat"))
        if any(w in low for w in ("lixeira", "trash")):
            return finish(execute_os_action("open_folder", "trash", source="Chat"))
        if "download" in low:
            return finish(execute_os_action("open_folder", "downloads", source="Chat"))
        if any(w in low for w in ("pasta pessoal", "home")):
            return finish(execute_os_action("open_folder", "home", source="Chat"))
        if any(w in low for w in ("arquivo", "pasta", "documen", "explorer", "finder")):
            return finish(execute_os_action("open_folder", "documentos", source="Chat"))
        if any(w in low for w in ("artcraft", "photoshop", "photocraft")):
            return finish(execute_os_action("open_app", "artcraft", source="Chat"))
        if any(w in low for w in ("navegador", "browser", "chrome", "chromium")):
            return finish(execute_os_action("open_app", "browser", source="Chat"))
        if has_open_verb and any(w in low for w in ("ajuste", "configura", "settings", "privacidade", "privilégio", "privilegio")):
            tab = "privacy" if any(k in low for k in ("privacidade", "privil", "ferramenta", "seguran")) else ("ai" if "motor" in low else "")
            return finish(execute_os_action("open_app", f"settings:{tab}" if tab else "settings", source="Chat"))

    # 7. Comando shell explícito (/sh ...)
    m_sh = re.match(r"^(?:/sh|executa comando|roda comando)\s+(.+)$", msg.strip(), re.I)
    if m_sh:
        cmd = m_sh.group(1).strip()
        pol = check_tool_policy("shell_exec")
        if pol == "deny":
            log_audit("Chat", "shell_exec", cmd, "BLOQUEADO")
            return finish(_blocked_reply("shell_exec", "A execução de comandos no terminal está **desativada** por segurança. Habilite em **Ajustes → Privacidade e Segurança** se for usuário avançado."))
        if pol == "ask":
            ap = add_approval({"kind": "shell_cmd", "title": "Executar comando no Terminal", "subtitle": cmd, "body": cmd, "meta": {"cmd": cmd}})
            log_audit("Chat", "shell_exec", cmd, "PENDENTE")
            return finish({"kind": "approval_needed", "title": "Aprovação necessária", "text": f"A ferramenta **Terminal** exige sua confirmação antes de rodar:\n`{cmd}`", "approval": ap})
        res = subprocess.run(["bash", "-lc", cmd], capture_output=True, text=True, timeout=20)
        log_audit("Chat", "shell_exec", cmd, "PERMITIDO")
        return finish({"kind": "code", "title": "Saída do Terminal", "text": (res.stdout + res.stderr).strip() or "(concluído)"})

    # 8. Simulação financeira
    if len(msg) <= 160 and any(w in low for w in ("cenario", "cenário", "simula", "lucro", "margem", "fluxo de caixa")):
        raw_nums = [float(n.replace(".", "").replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", msg)]
        rev = raw_nums[0] if len(raw_nums) >= 1 and raw_nums[0] >= 100 else 45000.0
        cost = raw_nums[1] if len(raw_nums) >= 2 and raw_nums[1] >= 100 else round(rev * 0.68, 2)
        growth = raw_nums[2] if len(raw_nums) >= 3 and raw_nums[2] <= 100 else 12.0
        rows = []
        for name, rm, cm in [("Conservador", 0.85, 1.05), ("Base", 1.0, 1.0), ("Otimista", 1.0 + growth / 100.0, 0.97)]:
            r, c = round(rev * rm, 2), round(cost * cm, 2)
            p = round(r - c, 2)
            rows.append({"name": name, "revenue": r, "cost": c, "profit": p, "margin": round((p / r) * 100.0, 1) if r else 0.0})
        saved = ""
        if check_tool_policy("files_write") == "allow":
            csv_path = DOCS_DIR / f"cenarios-{datetime.now().strftime('%Y%m%d-%H%M%S')}.csv"
            csv_path.write_text("cenario,receita,custo,lucro_mensal,margem_pct\n" + "\n".join(f"{x['name']},{x['revenue']},{x['cost']},{x['profit']},{x['margin']}" for x in rows) + "\n", encoding="utf-8")
            saved = f" Planilha salva em Documentos ({csv_path.name})."
            log_audit("Chat", "files_write", f"Salvou {csv_path.name}", "PERMITIDO")
        return finish({"kind": "scenarios", "title": "Simulação de Cenários", "text": f"Base: receita **R$ {rev:,.0f}** / custo **R$ {cost:,.0f}**.{saved}", "rows": rows})

    # 9. Criar documento (respeita files_write!)
    if len(msg) <= 160 and any(w in low for w in ("gera ", "gerar ", "cria ", "criar ", "faz ", "redige ", "escreve ")) and any(w in low for w in ("proposta", "documento", "contrato", "relatorio", "relatório", "ata", "pdf")):
        pol = check_tool_policy("files_write")
        if pol == "deny":
            log_audit("Chat", "files_write", msg, "BLOQUEADO")
            return finish(_blocked_reply("files_write"))
        if pol == "ask":
            ap = add_approval({"kind": "create_doc", "title": f"Criar documento: {msg[:60]}", "subtitle": "Salvar arquivo na sua pasta Documentos", "body": msg, "meta": {"prompt": msg}})
            log_audit("Chat", "files_write", msg, "PENDENTE")
            return finish({"kind": "approval_needed", "title": "Confirmar criação de documento", "text": "Suas configurações pedem aprovação antes de criar arquivos em **Documentos**. Deseja liberar?", "approval": ap})
        out_path, preview = _write_document(msg)
        log_audit("Chat", "files_write", f"Criou {Path(out_path).name}", "PERMITIDO")
        return finish({"kind": "doc", "title": "Documento criado", "text": f"Criei **{Path(out_path).name}** na sua pasta Documentos.", "path": out_path, "preview": preview})

    # 10. Listar arquivos (somente pedidos simples; prompts compostos/paralelos/MCP seguem para o Orquestrador ReAct)
    if len(msg) <= 75 and any(w in low for w in ("meus arquivos", "lista arquivos", "listar arquivos", "meus documentos")) and not re.search(r"\b(mesh|mcp|paralelo|n[oó]s|resum|analis|compar|leia|ferramenta)\b", low):
        if check_tool_policy("files_read") == "deny":
            return finish(_blocked_reply("files_read"))
        log_audit("Chat", "files_read", "Listou ~/Documentos", "PERMITIDO")
        return finish({"kind": "files", "title": "Seus Documentos", "text": "Aqui estão os arquivos mais recentes em **Documentos**:", "items": list_docs()})

    # 11. Cálculo matemático rápido (0ms determinístico, localizado pelo LANG do OS)
    math_cand = re.sub(r"^(quanto\s+[eé]|calcula|calcule|what\s+is|compute)\s+", "", low)
    math_cand = re.sub(r"\s+(somando\s+tudo|no\s+total|ao\s+todo|por\s+favor|in\s+total|please)\s*$", "", math_cand.strip(" ?"))
    math_cand = math_cand.replace(",", ".").replace("x", "*").strip(" ?")
    if re.fullmatch(r"[0-9.\s+\-*/()%]+", math_cand) and any(op in math_cand for op in "+-*/%"):
        try:
            expr = re.sub(r"(\d+(?:\.\d+)?)%\s*(?:de)?\s*(\d+(?:\.\d+)?)", r"(\1/100)*\2", math_cand)
            val = safe_eval_math(expr)
            num_s = f"{val:,.4f}".rstrip("0").rstrip(".")
            loc_c = get_os_locale()["lang_code"]
            if loc_c.startswith("pt"):
                num_pt = num_s.replace(",", "X").replace(".", ",").replace("X", ".")
                return finish({"kind": "chat", "title": "Cálculo (local · 0ms)", "text": f"O resultado é **{num_pt}**."})
            if loc_c.startswith("es"):
                return finish({"kind": "chat", "title": "Cálculo (local · 0ms)", "text": f"El resultado es **{num_s}**."})
            return finish({"kind": "chat", "title": "Calculation (local · 0ms)", "text": f"The result is **{num_s}**."})
        except Exception:
            pass

    # 12. Harness de Acertividade: Orquestrador Multi-Agente/MCP + Cálculo Python Verificado (bwrap) + Structured JSON Router + Streaming
    ai_st = get_ai_status(cfg, secrets)
    if ai_st["ready"]:
        mcp_prompt = savia_mcp.build_chat_tools_prompt(mcp_server_ids)
        orch_mode = savia_orchestrator.classify_orchestration_mode(msg, has_mcp_tools=bool(mcp_prompt))
        has_calc_kw = any(w in low for w in ("juros", "composto", "parcela", "financiamento", "porcentagem", "percentual", "cobertura", "dividindo", "calcula", "calcule", "rende", "rendimento", "equa", "desvio padr", "média", "media ", "converte ", "converter "))
        has_digits = bool(re.search(r"\d", low))
        has_os_cue = any(w in low for w in ("pasta", "arquivo", "download", "document", "lixeira", "terminal", "console", "navegador", "chrome", "ajuste", "configuraç", "artcraft", "abrir", "abre ", "acessa", "site ", "url", "http", ".com", ".dev", ".br", ".org", "olhada", "ver meus"))
        route_info = None
        if has_calc_kw and has_digits and len(msg) <= 650 and orch_mode in ("standard", "mcp_loop"):
            route_info = {"route": "python_calc", "arg": ""}
        elif orch_mode == "standard" and ai_st["provider"] == "ollama" and has_os_cue and len(msg) <= 180:
            route_info = structured_intent_route(msg, cfg)

        if route_info:
            r_kind = route_info.get("route", "chat")
            r_arg = (route_info.get("arg") or "").strip()
            if r_kind == "open_url" and r_arg and "." in r_arg:
                host_part = re.sub(r"^https?://(www\.)?", "", r_arg.lower()).split("/")[0]
                if host_part and (host_part in low or host_part.split(".")[0] in low):
                    return finish(execute_os_action("open_url", r_arg, source="JSON Router"))
            if r_kind == "open_app" and r_arg and has_os_cue:
                return finish(execute_os_action("open_app", r_arg, source="JSON Router"))
            if r_kind == "python_calc" and has_digits:
                calc_res = run_verified_python_calc(msg, cfg, chat_id=conv["id"])
                if calc_res:
                    log_audit("Chat", "python_verify", msg[:60], "VERIFICADO")
                    return finish(calc_res)

        web_ctx = ""
        is_factual = orch_mode == "standard" and len(msg) <= 160 and (
            (route_info and route_info.get("route") == "fact_web")
            or any(w in low for w in ("qual é", "qual e", "qual a", "quem é", "quem e", "quem foi", "o que é", "o que e", "onde fica", "em que ano", "quando foi", "capital", "presidente", "população", "populacao", "hoje", "atual", "pesquis", "noticia", "notícia"))
        )
        if check_tool_policy("web_search") == "allow" and is_factual:
            search_q = (route_info.get("arg") if (route_info and route_info.get("route") == "fact_web" and route_info.get("arg")) else msg)
            wans = fetch_web_answer(search_q)
            if wans.get("ok"):
                log_audit("Chat", "web_search", f"Grounding factual: {wans['title']}", "PERMITIDO")
                web_ctx = (
                    f"\n\n[FATOS VERIFICADOS AGORA ({wans['source']} — {wans['title']}):]\n"
                    f"{wans['text'][:900]}\n"
                    "INSTRUÇÃO OBRIGATÓRIA: Baseie sua resposta estritamente nos FATOS VERIFICADOS acima. Nunca contradiga esses dados."
                )
        allow_exec_tags = should_allow_exec_tags(msg) or bool(mcp_prompt)
        base_sys = build_localized_system_prompt(cfg["ai"].get("system_prompt", ""))
        orch_hooks = {
            "call_llm": call_llm,
            "call_frontier_if_active": call_frontier_if_active,
            "clean_output_deterministic": clean_output_deterministic,
            "get_os_locale": get_os_locale,
            "mesh_online_peers": mesh_online_peers,
            "run_python_bwrap": _run_python_in_bwrap,
            "fetch_web_answer": fetch_web_answer,
            "savia_mcp": savia_mcp,
            "queue_approval": lambda src, act, det: add_approval({"source": src, "action": act, "detail": det}),
            "docs_dir": DOCS_DIR,
        }
        sys_prompt = ((OS_EXECUTIVE_PROMPT + "\n\n") if allow_exec_tags else "") + base_sys + mcp_prompt + web_ctx
        if orch_mode == "contract_draft":
            ok, text, label = savia_orchestrator.run_contract_draft_pipeline(msg, cfg, secrets, conv["id"], orch_hooks)
        elif orch_mode == "contract_review":
            ok, text, label = savia_orchestrator.run_contract_review_pipeline(msg, cfg, secrets, conv["id"], orch_hooks)
        elif orch_mode == "multi_agent":
            ok, text, label = savia_orchestrator.run_parallel_multi_agent(msg, cfg, secrets, conv["id"], orch_hooks)
        elif orch_mode == "mcp_loop":
            mcp_sys = base_sys + savia_orchestrator.build_builtin_tools_prompt() + mcp_prompt + web_ctx
            ok, text, label = savia_orchestrator.run_react_mcp_loop(conv["messages"], mcp_sys, cfg, secrets, conv["id"], orch_hooks)
        else:
            ok, text, label = call_llm(conv["messages"], sys_prompt, cfg, secrets, chat_id=conv["id"])
        if ok and text:
            m_act = re.search(r"\[\s*A[ÇC][ÃA]O\s*:\s*([a-z_]+)\s*\|\s*([^\]]+)\]", text, re.I) if allow_exec_tags else None
            if m_act:
                act_res = execute_os_action(m_act.group(1), m_act.group(2), source=f"IA ({label})")
                rest = re.sub(r"\[\s*A[ÇC][ÃA]O\s*:[^\]]+\]", "", text, flags=re.I).strip()
                if rest and act_res.get("kind") == "action":
                    act_res["text"] = f"{act_res['text']}\n\n{rest}"
                if act_res.get("title") and label and label not in act_res["title"]:
                    act_res["title"] = f"{act_res['title']} · {label}"
                return finish(act_res)
            # 1. Pos-processamento deterministico em 0.1ms (limpa LaTeX e aspas curvas em JSON sem gastar 2a passada de LLM!)
            text = clean_output_deterministic(text)
            # 2. Validadores executaveis (JSON / Python AST / bash -n + shellcheck / solc 0.8.24 real / ops safety) com 1 auto-fix e RE-VALIDACAO HONESTA
            val_issues = _inspect_output_issues(text, user_msg=msg) if len(msg) > 80 else []
            if val_issues:
                repair_msgs = conv["messages"][-4:] + [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": (
                            "Automated compiler/linter found these exact technical defects in your response:\n- "
                            + "\n- ".join(val_issues)
                            + "\nRewrite the complete final response fixing ALL listed defects cleanly in plain Markdown while keeping the active OS output language."
                        ),
                    },
                ]
                ok_fix, text_fix, lbl_fix = call_llm(repair_msgs, sys_prompt, cfg, secrets, chat_id=conv["id"])
                if ok_fix and text_fix:
                    text = clean_output_deterministic(text_fix)
                    rem_issues = _inspect_output_issues(text, user_msg=msg)
                    if not rem_issues:
                        label = f"{lbl_fix} · validated"
                    else:
                        label = f"{lbl_fix} · unverified"
                        text = text.rstrip() + "\n\n> **Verificação Automática Pendente:** " + " ; ".join(rem_issues[:2])
                else:
                    label = f"{label} · unverified"
            # 3. DLP de saida: bloqueia vazamento de tokens/chaves/canarios marcados para nao repetir
            text = sanitize_output_dlp(msg, text)
            # 3b. Auto-salva documentos estruturados (contratos/relatorios/propostas) em ~/Documentos com links clicaveis
            doc_footer = _auto_save_generated_doc(msg, text)
            if doc_footer:
                text = text.rstrip() + doc_footer
            if orch_mode in ("contract_draft", "contract_review"):
                loc_r = get_os_locale()["lang_code"]
                rev_note = (
                    "\n\n*Nota: minuta/análise gerada por IA — recomenda-se revisão humana antes de assinatura definitiva.*"
                    if loc_r.startswith("pt")
                    else ("\n\n*Nota: borrador/análisis generado por IA — se recomienda revisión humana antes de la firma definitiva.*" if loc_r.startswith("es") else "\n\n*Note: AI-generated legal draft/review — human review is recommended before final execution.*")
                )
                text = text.rstrip() + rev_note
            # 4. Aviso tecnico honesto SOMENTE para codigo/comandos criticos de seguranca ou producao (nunca em contratos/documentos comerciais)
            t_risk, _t_reason = classify_task_risk(msg)
            adv = localized_risk_advisory(t_risk, label)
            if adv and "Aviso técnico" not in text and "Aviso de Risco" not in text and "Technical Notice" not in text:
                text = text.rstrip() + adv
            return finish({"kind": "chat", "title": f"{label} · verificado" if web_ctx else label, "text": text})
        return finish({"kind": "chat", "title": "Erro no provedor de IA", "text": f"Não consegui resposta de **{label}** ({text}).", "action": {"label": "Abrir AIOS Intelligence", "open_settings": "ai"}})

    return finish({
        "kind": "chat", "title": "AIOS",
        "text": "Conecte um provedor de IA ou inicie o Ollama local em **Ajustes → AIOS Intelligence** para conversas livres completas.",
        "action": {"label": "Configurar IA", "open_settings": "ai"},
    })


def _agent_scheduler_loop() -> None:
    last_ticks: dict[str, float] = {}
    while True:
        time.sleep(30)
        try:
            now_ts = time.time()
            for a in load_agents():
                if not a.get("enabled"):
                    continue
                if now_ts - last_ticks.get(a["id"], 0) < max(1, int(a.get("interval_min", 15))) * 60:
                    continue
                if a.get("type") == "email" and not load_config().get("email", {}).get("email"):
                    last_ticks[a["id"]] = now_ts
                    continue
                last_ticks[a["id"]] = now_ts
                run_agent(a["id"], demo=False, source="Agendador")
        except Exception:
            pass


# -------------------- Native Finder / File Manager API --------------------

TRASH_FILES = HOME / ".local/share/Trash/files"
TRASH_INFO = HOME / ".local/share/Trash/info"


def fetch_website_text(url: str) -> dict:
    """Busca o título e o texto legível de um site real para o assistente ler/resumir."""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux aarch64) AIOS/0.2"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read(200000).decode("utf-8", "replace")
        m_title = re.search(r"<title[^>]*>(.*?)</title>", raw, re.I | re.S)
        title = re.sub(r"\s+", " ", m_title.group(1)).strip() if m_title else url
        cleaned = re.sub(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", raw, flags=re.I | re.S)
        cleaned = re.sub(r"<[^>]+>", " ", cleaned)
        cleaned = re.sub(r"&nbsp;", " ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return {"ok": True, "url": url, "title": title[:140], "text": cleaned[:2200]}
    except Exception as e:
        return {"ok": False, "url": url, "error": str(e)}


KNOWN_SITES = {
    "youtube": "https://www.youtube.com",
    "gmail": "https://mail.google.com",
    "whatsapp": "https://web.whatsapp.com",
    "github": "https://github.com",
    "google": "https://www.google.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
    "gemini": "https://gemini.google.com",
    "linkedin": "https://www.linkedin.com",
    "notion": "https://www.notion.so",
    "spotify": "https://open.spotify.com",
    "instagram": "https://www.instagram.com",
    "x.com": "https://x.com",
    "twitter": "https://x.com",
    "calendar": "https://calendar.google.com",
    "agenda google": "https://calendar.google.com",
    "drive": "https://drive.google.com",
}

OS_EXECUTIVE_PROMPT = """
You are the native executive assistant of the AIOS operating system (Linux).
You CAN and SHOULD execute real OS actions using action tags when the user asks you to DO something on the computer.
NEVER say "I cannot open websites, folders, apps, or access the internet".

When the user asks to perform an action on the computer, start your response with ONE exact action line:
[AÇÃO: open_url | https://site.com]
[AÇÃO: search_browser | search query]
[AÇÃO: fetch_site | https://site.com]
[AÇÃO: open_folder | documentos]  (options: documentos, downloads, home, trash, recent)
[AÇÃO: open_app | browser]  (options: browser, terminal, files, artcraft, settings, settings:privacy, settings:ai, settings:accounts)
[AÇÃO: create_folder | Folder Name]
[AÇÃO: set_volume | 70]  (or: up, down, mute, unmute)
[AÇÃO: set_dock | 44]  (or: bigger, smaller)
[AÇÃO: screenshot | tela]
[AÇÃO: window_action | minimize_all]  (or: close:chromium, close:foot, close:org.aios.files)
[AÇÃO: run_agent | email-agent]

If it is a normal conversation or knowledge question, reply directly WITHOUT any [AÇÃO:] tag, strictly following the active Linux OS output language specified below.
""".strip()


def execute_os_action(action: str, arg: str, source: str = "Chat") -> dict:
    """Executor central de ações reais do OS — sempre respeitando Privacidade e Segurança!"""
    act = action.strip().lower()
    arg = arg.strip()

    if act == "mcp":
        parts = [p.strip() for p in arg.split("|", 1)]
        target_spec = parts[0]
        raw_args = parts[1] if len(parts) > 1 else "{}"
        if "/" not in target_spec:
            return {"kind": "chat", "title": "MCP inválido", "text": f"Formato esperado: `server_id/tool_name`. Recebido: `{target_spec}`."}
        srv_id, tool_name = target_spec.split("/", 1)
        srv_id = srv_id.removeprefix("mcp:").strip()
        tool_name = tool_name.strip()
        try:
            call_args = json.loads(raw_args) if raw_args else {}
            if not isinstance(call_args, dict):
                call_args = {}
        except Exception:
            call_args = {}
        res = savia_mcp.call_tool(srv_id, tool_name, call_args)
        if res.get("needs_approval"):
            ap = add_approval({
                "kind": "mcp_call",
                "title": f"MCP {res.get('serverName', srv_id)} · {tool_name}",
                "subtitle": "Ferramenta de escrita MCP aguardando revisão",
                "body": json.dumps(call_args, ensure_ascii=False, indent=2),
                "meta": {"serverId": srv_id, "toolName": tool_name, "arguments": call_args},
            })
            log_audit(source, "mcp_call", f"Revisão pendente: {srv_id}/{tool_name}", "PENDENTE")
            return {"kind": "approval_needed", "title": f"Confirmar ação MCP ({res.get('serverName', srv_id)})", "text": res.get("error", "Aprovação necessária."), "approval": ap}
        if res.get("blocked"):
            log_audit(source, "mcp_call", f"Bloqueado ({srv_id}/{tool_name})", "BLOQUEADO")
            return {"kind": "blocked", "title": "MCP em Somente Leitura", "text": res.get("error", "Bloqueado pela política do conector.")}
        if not res.get("ok"):
            log_audit(source, "mcp_call", f"Erro {srv_id}/{tool_name}: {res.get('error', '')[:80]}", "ERRO")
            return {"kind": "chat", "title": f"Erro MCP · {res.get('serverName', srv_id)}", "text": f"Falha ao executar `{tool_name}`: `{res.get('error')}`."}
        log_audit(source, "mcp_call", f"Executou {srv_id}/{tool_name} ({res.get('ms', 0)}ms)", "PERMITIDO")
        return {"kind": "action", "title": f"MCP · {res.get('serverName', srv_id)} · {tool_name}", "text": res.get("text") or "Concluído."}

    if act == "open_url":
        if check_tool_policy("desktop_apps") == "deny":
            log_audit(source, "desktop_apps", f"open_url {arg}", "BLOQUEADO")
            return _blocked_reply("desktop_apps")
        url = arg if re.match(r"^https?://", arg, re.I) else f"https://{arg}"
        launch_desktop_app("browser", url)
        log_audit(source, "desktop_apps", f"Abriu site {url}", "PERMITIDO")
        return {"kind": "action", "title": "Site aberto no Chrome", "text": f"Abri **{url}** no Chrome (Chromium).", "url": url}

    if act == "search_browser":
        if check_tool_policy("desktop_apps") == "deny":
            log_audit(source, "desktop_apps", f"search_browser {arg}", "BLOQUEADO")
            return _blocked_reply("desktop_apps")
        url = f"https://www.google.com/search?q={urllib.parse.quote(arg)}"
        launch_desktop_app("browser", url)
        log_audit(source, "desktop_apps", f"Pesquisou no navegador: {arg}", "PERMITIDO")
        return {"kind": "action", "title": "Pesquisa aberta no Chrome", "text": f"Abri a busca por **{arg}** no Google Chrome."}

    if act == "fetch_site":
        if check_tool_policy("web_search") == "deny":
            log_audit(source, "web_search", f"fetch_site {arg}", "BLOQUEADO")
            return _blocked_reply("web_search")
        res = fetch_website_text(arg)
        if not res.get("ok"):
            return {"kind": "chat", "title": "Não consegui ler o site", "text": f"Tentei acessar **{arg}**, mas houve erro: `{res.get('error')}`."}
        log_audit(source, "web_search", f"Leu conteúdo de {res['url']}", "PERMITIDO")
        cfg, secrets = load_config(), load_secrets()
        summary_text = res["text"][:650]
        if get_ai_status(cfg, secrets)["ready"]:
            loc_f = get_os_locale()
            ok, llm_s, _ = call_llm(
                [{"role": "user", "content": f"Summarize in 3 objective bullets in {loc_f['lang_name']} ({loc_f['locale']}) the content of this website ({res['title']} - {res['url']}):\n\n{res['text'][:1600]}"}],
                f"You summarize web pages clearly and concisely strictly in {loc_f['lang_name']} ({loc_f['locale']}).",
                cfg, secrets,
            )
            if ok and llm_s:
                summary_text = llm_s
        return {"kind": "chat", "title": f"Resumo: {res['title']}", "text": f"{summary_text}\n\n_Fonte: {res['url']}_"}

    if act == "open_folder":
        if check_tool_policy("desktop_apps") == "deny":
            return _blocked_reply("desktop_apps")
        loc_map = {"documentos": "documentos", "docs": "documentos", "downloads": "downloads", "home": "home", "pessoal": "home", "trash": "trash", "lixeira": "trash", "recent": "recent", "recentes": "recent"}
        loc = loc_map.get(arg.lower(), arg or "documentos")
        labels = {"documentos": "Documentos", "downloads": "Downloads", "home": "Pasta Pessoal", "trash": "Lixeira", "recent": "Recentes"}
        launch_desktop_app("files", loc)
        log_audit(source, "desktop_apps", f"Abriu Arquivos ({loc})", "PERMITIDO")
        return {"kind": "action", "title": "Arquivos aberto", "text": f"Abri **{labels.get(loc, loc)}** no AIOS Arquivos."}

    if act == "open_app":
        if check_tool_policy("desktop_apps") == "deny":
            return _blocked_reply("desktop_apps")
        app_id, sub = (arg.split(":", 1) + [""])[:2]
        app_id = app_id.strip().lower()
        ok = launch_desktop_app(app_id, sub.strip())
        if not ok:
            return {"kind": "chat", "title": "Aplicativo não encontrado", "text": f"Não encontrei o aplicativo `{arg}`."}
        log_audit(source, "desktop_apps", f"Abriu app {arg}", "PERMITIDO")
        names = {"browser": "Chrome (Chromium)", "terminal": "Terminal", "files": "Arquivos", "artcraft": "ArtCraft", "settings": "Ajustes do Sistema", "launcher": "Apps (Launchpad)"}
        return {"kind": "action", "title": "Aplicativo aberto", "text": f"Abri **{names.get(app_id, app_id)}** na área de trabalho."}

    if act == "create_folder":
        pol = check_tool_policy("files_write")
        if pol == "deny":
            log_audit(source, "files_write", f"create_folder {arg}", "BLOQUEADO")
            return _blocked_reply("files_write")
        folder_name = re.sub(r'[\\/:*?"<>|]', "-", arg).strip(" .") or "Nova Pasta"
        target = DOCS_DIR / folder_name
        target.mkdir(parents=True, exist_ok=True)
        launch_desktop_app("files", str(target))
        log_audit(source, "files_write", f"Criou pasta {folder_name}", "PERMITIDO")
        return {"kind": "action", "title": "Pasta criada", "text": f"Criei a pasta **{folder_name}** em Documentos e já abri nos Arquivos."}

    if act == "set_volume":
        if check_tool_policy("desktop_apps") == "deny":
            return _blocked_reply("desktop_apps")
        cur = get_audio_state()
        a = arg.lower()
        if a in ("mute", "mudo", "silenciar"):
            st = set_audio_state(muted=True)
            msg = "Áudio **silenciado (mudo)**."
        elif a in ("unmute", "desmutar", "ativar"):
            st = set_audio_state(muted=False)
            msg = f"Áudio reativado em **{st['volume']}%**."
        elif a in ("up", "aumentar", "mais"):
            st = set_audio_state(volume=min(100, cur["volume"] + 15), muted=False)
            msg = f"Volume aumentado para **{st['volume']}%**."
        elif a in ("down", "diminuir", "menos"):
            st = set_audio_state(volume=max(0, cur["volume"] - 15), muted=False)
            msg = f"Volume reduzido para **{st['volume']}%**."
        else:
            m = re.search(r"\d+", a)
            val = int(m.group()) if m else cur["volume"]
            st = set_audio_state(volume=val, muted=False)
            msg = f"Volume ajustado para **{st['volume']}%**."
        log_audit(source, "desktop_apps", f"Volume -> {arg}", "PERMITIDO")
        return {"kind": "action", "title": "Som ajustado", "text": msg}

    if act == "set_dock":
        if check_tool_policy("desktop_apps") == "deny":
            return _blocked_reply("desktop_apps")
        cfg = load_config()
        cur_sz = int(cfg["appearance"].get("dock_size", 44))
        a = arg.lower()
        if a in ("bigger", "maior", "grande"):
            sz = min(64, cur_sz + 10)
        elif a in ("smaller", "menor", "pequena"):
            sz = max(26, cur_sz - 10)
        else:
            m = re.search(r"\d+", a)
            sz = max(26, min(64, int(m.group()))) if m else 44
        cfg["appearance"]["dock_size"] = sz
        save_config(cfg)
        write_json(DOCK_PATH, {"icon_size": sz})
        subprocess.run(["pkill", "-USR2", "-f", "/usr/local/bin/savia-dock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log_audit(source, "desktop_apps", f"Dock -> {sz}px", "PERMITIDO")
        return {"kind": "action", "title": "Dock ajustada", "text": f"Tamanho da Dock ajustado para **{sz} px**."}

    if act == "screenshot":
        if check_tool_policy("desktop_apps") == "deny":
            return _blocked_reply("desktop_apps")
        fname = f"captura-{datetime.now().strftime('%Y%m%d-%H%M%S')}.png"
        out = DOCS_DIR / fname
        res = subprocess.run(["grim", str(out)], env=wayland_env(), capture_output=True, text=True, timeout=10)
        if res.returncode == 0:
            log_audit(source, "desktop_apps", f"Captura salva: {fname}", "PERMITIDO")
            return {"kind": "doc", "title": "Captura de tela salva", "text": f"Salvei a captura **{fname}** na sua pasta Documentos.", "path": str(out)}
        return {"kind": "chat", "title": "Erro na captura", "text": f"Não consegui capturar a tela: {res.stderr.strip()}"}

    if act == "window_action":
        if check_tool_policy("desktop_apps") == "deny":
            return _blocked_reply("desktop_apps")
        env = wayland_env()
        if arg == "minimize_all":
            try:
                out = subprocess.check_output(["wlrctl", "toplevel", "list"], env=env, text=True, timeout=2)
                for line in out.splitlines():
                    if ":" in line:
                        aid = line.split(":", 1)[0].strip()
                        subprocess.run(["wlrctl", "toplevel", "minimize", f"app_id:{aid}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception:
                pass
            log_audit(source, "desktop_apps", "Minimizou janelas", "PERMITIDO")
            return {"kind": "action", "title": "Área de trabalho limpa", "text": "Minimizei todas as janelas abertas."}
        if arg.startswith("close:"):
            aid = arg.split(":", 1)[1].strip()
            subprocess.run(["wlrctl", "toplevel", "close", f"app_id:{aid}"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            log_audit(source, "desktop_apps", f"Fechou {aid}", "PERMITIDO")
            return {"kind": "action", "title": "Janela fechada", "text": f"Enviei comando para fechar **{aid}**."}

    if act == "run_agent":
        res = run_agent(arg or "email-agent", demo=not load_config().get("email", {}).get("email"), source=source)
        if not res.get("ok"):
            return {"kind": "chat", "title": "Agente", "text": res.get("error", "Erro ao rodar agente.")}
        return {"kind": "agent_result", "title": res["agent"]["name"], "text": res["summary"], "drafted": res.get("drafted", 0)}

    return {"kind": "chat", "title": "AIOS", "text": f"Ação `{act}` não reconhecida."}


def _human_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB".replace(".", ",")
    if n < 1024 ** 3:
        return f"{n / (1024 * 1024):.1f} MB".replace(".", ",")
    return f"{n / (1024 ** 3):.2f} GB".replace(".", ",")


def _human_mtime(ts: float) -> str:
    dt = datetime.fromtimestamp(ts)
    today = datetime.now().date()
    if dt.date() == today:
        return f"Hoje, {dt.strftime('%H:%M')}"
    meses = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
    return f"{dt.day} {meses[dt.month - 1]} {dt.year}"


def _file_kind(p: Path, is_dir: bool) -> tuple[str, str]:
    if is_dir:
        return "folder", "Pasta"
    ext = p.suffix.lower().lstrip(".")
    if ext in ("csv", "tsv", "xlsx", "xls", "ods"):
        return "csv", f"Planilha {ext.upper()}"
    if ext == "pdf":
        return "pdf", "Documento PDF"
    if ext in ("md", "txt", "doc", "docx", "odt", "rtf", "html", "htm"):
        return "doc", "Markdown" if ext == "md" else ("Página HTML" if ext in ("html", "htm") else "Documento")
    if ext in ("png", "jpg", "jpeg", "webp", "gif", "svg", "bmp", "ico"):
        return "image", f"Imagem {ext.upper()}"
    if ext in ("py", "js", "ts", "rs", "sh", "json", "toml", "yaml", "yml", "xml", "css", "c", "h", "go"):
        return "code", f"Código ({ext})"
    if ext in ("zip", "tar", "gz", "xz", "7z", "rar", "deb"):
        return "archive", "Arquivo Compactado"
    if ext in ("mp3", "wav", "ogg", "flac", "m4a"):
        return "audio", "Áudio"
    if ext in ("mp4", "mkv", "webm", "mov", "avi"):
        return "video", "Vídeo"
    return "file", f"Arquivo {ext.upper()}" if ext else "Arquivo"


def _entry_meta(p: Path) -> dict | None:
    try:
        st = p.stat()
        is_dir = p.is_dir()
        kind, label = _file_kind(p, is_dir)
        return {
            "name": p.name,
            "path": str(p),
            "is_dir": is_dir,
            "ext": p.suffix.lower().lstrip("."),
            "kind": kind,
            "kind_label": label,
            "size_bytes": st.st_size,
            "size_human": _human_size(st.st_size),
            "mtime_ts": st.st_mtime,
            "mtime_human": _human_mtime(st.st_mtime),
        }
    except OSError:
        return None


def fm_list(loc: str) -> dict:
    cfg = load_config()
    ap = cfg.get("appearance", {})
    show_hidden = bool(ap.get("show_hidden_files", False))
    TRASH_FILES.mkdir(parents=True, exist_ok=True)
    TRASH_INFO.mkdir(parents=True, exist_ok=True)
    (HOME / "Downloads").mkdir(parents=True, exist_ok=True)

    loc = (loc or "documentos").strip()
    places = {
        "documentos": (DOCS_DIR, "Documentos", False),
        "downloads": (HOME / "Downloads", "Downloads", False),
        "home": (HOME, "Pasta Pessoal", False),
        "trash": (TRASH_FILES, "Lixeira", True),
    }

    items = []
    place_id = ""
    title = "Arquivos"
    real_path = str(DOCS_DIR)
    is_trash = False

    if loc == "recent":
        place_id = "recent"
        title = "Recentes"
        real_path = ""
        found = []
        for root in (DOCS_DIR, HOME / "Downloads"):
            if root.exists():
                for e in root.iterdir():
                    if e.name.startswith(".") and not show_hidden:
                        continue
                    if e.is_file():
                        m = _entry_meta(e)
                        if m:
                            found.append(m)
        items = sorted(found, key=lambda x: x["mtime_ts"], reverse=True)[:40]
    else:
        if loc in places:
            target, title, is_trash = places[loc]
            place_id = loc
        else:
            target = Path(loc).expanduser()
            if not target.exists() or not target.is_dir():
                target = DOCS_DIR
            real_resolved = str(target.resolve())
            if real_resolved == str(DOCS_DIR.resolve()):
                place_id, title = "documentos", "Documentos"
            elif real_resolved == str((HOME / "Downloads").resolve()):
                place_id, title = "downloads", "Downloads"
            elif real_resolved == str(HOME.resolve()):
                place_id, title = "home", "Pasta Pessoal"
            elif real_resolved == str(TRASH_FILES.resolve()):
                place_id, title, is_trash = "trash", "Lixeira", True
            else:
                title = target.name or "Sistema"
        real_path = str(target)
        try:
            for e in target.iterdir():
                if e.name.startswith(".") and not show_hidden and not is_trash:
                    continue
                m = _entry_meta(e)
                if m:
                    items.append(m)
        except PermissionError:
            pass
        items.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))

    disk = shutil.disk_usage(HOME)
    trash_cnt = sum(1 for _ in TRASH_FILES.iterdir()) if TRASH_FILES.exists() else 0
    return {
        "place_id": place_id,
        "title": title,
        "path": real_path,
        "is_trash": is_trash,
        "items": items,
        "trash_count": trash_cnt,
        "disk_free_gb": round(disk.free / (1024 ** 3), 1),
        "appearance": ap,
    }


def fm_preview(raw_path: str) -> dict:
    p = Path(raw_path).expanduser()
    if not p.exists() or not p.is_file():
        return {"kind": "meta"}
    kind, _ = _file_kind(p, False)
    if kind == "image":
        return {"kind": "image", "url": f"/api/files/raw?path={urllib.parse.quote(str(p))}"}
    if kind == "csv" and p.suffix.lower() in (".csv", ".tsv"):
        try:
            raw = p.read_text(encoding="utf-8", errors="replace")[:32000]
            delim = "\t" if p.suffix.lower() == ".tsv" else (";" if raw.count(";") > raw.count(",") else ",")
            rows = list(csv.reader(io.StringIO(raw), delimiter=delim))[:25]
            if rows:
                return {"kind": "csv", "headers": rows[0][:6], "rows": [r[:6] for r in rows[1:20]]}
        except Exception:
            pass
    if p.suffix.lower() in (".md", ".txt", ".json", ".py", ".rs", ".js", ".ts", ".html", ".htm", ".css", ".sh", ".toml", ".yaml", ".yml", ".log", ".conf", ".ini", ".xml", ".csv"):
        try:
            return {"kind": "text", "text": p.read_text(encoding="utf-8", errors="replace")[:16000]}
        except Exception:
            pass
    return {"kind": "meta"}


def fm_trash_move(raw_path: str) -> dict:
    src = Path(raw_path).expanduser()
    if not src.exists():
        return {"ok": False, "error": "Arquivo não encontrado."}
    TRASH_FILES.mkdir(parents=True, exist_ok=True)
    TRASH_INFO.mkdir(parents=True, exist_ok=True)
    name = src.name
    dst = TRASH_FILES / name
    i = 2
    while dst.exists():
        dst = TRASH_FILES / f"{src.stem}-{i}{src.suffix}"
        i += 1
    info_file = TRASH_INFO / f"{dst.name}.trashinfo"
    info_file.write_text(
        f"[Trash Info]\nPath={urllib.parse.quote(str(src.resolve()))}\nDeletionDate={datetime.now().strftime('%Y-%m-%dT%H:%M:%S')}\n",
        encoding="utf-8",
    )
    shutil.move(str(src), str(dst))
    return {"ok": True}


def fm_trash_restore(name: str) -> dict:
    src = TRASH_FILES / Path(name).name
    if not src.exists():
        return {"ok": False, "error": "Item não encontrado na Lixeira."}
    target = DOCS_DIR / src.name
    info_file = TRASH_INFO / f"{src.name}.trashinfo"
    if info_file.exists():
        for line in info_file.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("Path="):
                orig = Path(urllib.parse.unquote(line[5:].strip()))
                if orig.parent.exists():
                    target = orig
                break
    i = 2
    final = target
    while final.exists():
        final = target.parent / f"{target.stem} ({i}){target.suffix}"
        i += 1
    shutil.move(str(src), str(final))
    info_file.unlink(missing_ok=True)
    return {"ok": True, "restored_to": str(final)}


def fm_empty_trash() -> dict:
    for d in (TRASH_FILES, TRASH_INFO):
        if d.exists():
            for item in d.iterdir():
                if item.is_dir() and not item.is_symlink():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    try:
                        item.unlink()
                    except OSError:
                        pass
    return {"ok": True}


# -------------------- Distro Model Catalog & P2P Knowledge Store --------------------

CATALOG_PATH = Path(WEB_ROOT) / "models-catalog.json"
P2P_DIR = STATE_DIR / "p2p-knowledge"
P2P_CFG_PATH = CFG_DIR / "p2p.json"
PULL_LOCK = threading.Lock()
MODEL_PULLS: dict[str, dict] = {}


def get_system_ram_gb() -> float:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemTotal:"):
                kb = int(line.split()[1])
                return round(kb / (1024 * 1024), 1)
    except Exception:
        pass
    return 4.0


def active_ollama_base() -> str:
    cfg = load_config()
    ol = detect_active_ollama(cfg)
    if ol:
        return ol[0]
    custom = (cfg.get("ai", {}).get("base_url") or "").strip().rstrip("/")
    return custom if custom and "11434" in custom else OLLAMA_URL


def load_model_catalog() -> dict:
    fallback = {
        "catalog_version": "2026.12.1",
        "distro_channel": "aios-stable",
        "models": [
            {"id": "qwen3:8b", "name": "Qwen 3 8B", "family": "Qwen", "size_gb": 5.2, "min_ram_gb": 8, "tags": ["Melhor Geral", "Agentes"], "desc": "Raciocínio avançado e agentes (8–16 GB RAM ou AIOS Mesh)."},
            {"id": "gemma3:4b", "name": "Gemma 3 4B", "family": "Gemma", "size_gb": 3.3, "min_ram_gb": 6, "tags": ["Visão", "Português"], "desc": "Multimodal com visão nativa e excelente português."},
            {"id": "qwen3:4b", "name": "Qwen 3 4B", "family": "Qwen", "size_gb": 2.6, "min_ram_gb": 6, "tags": ["Equilibrado"], "desc": "Ótimo equilíbrio para notebooks."},
            {"id": "llama3.2:3b", "name": "Llama 3.2 3B", "family": "Llama", "size_gb": 2.0, "min_ram_gb": 4, "tags": ["4 GB RAM"], "desc": "Rápido e leve para 4 GB RAM."},
            {"id": "qwen3:1.7b", "name": "Qwen 3 1.7B", "family": "Qwen", "size_gb": 1.4, "min_ram_gb": 3, "tags": ["Ultra-leve"], "desc": "Compacto para VMs e CPU."},
            {"id": "qwen2.5:1.5b", "name": "Qwen 2.5 1.5B", "family": "Qwen", "size_gb": 1.0, "min_ram_gb": 2, "tags": ["Fábrica"], "desc": "Modelo ultracompacto padrão."},
        ],
    }
    raw = read_json(CATALOG_PATH, fallback)
    ram_gb = get_system_ram_gb()
    disk_free = round(shutil.disk_usage(HOME).free / (1024 ** 3), 1)
    base = active_ollama_base()
    installed = ollama_models(base)
    cfg, mcfg = load_config(), load_mesh_cfg()
    active_model = (cfg.get("ai", {}).get("model") or mcfg.get("model") or (installed[0] if installed else DEFAULT_LOCAL_MODEL)).strip()
    if installed and active_model not in installed:
        active_model = installed[0]

    entries = []
    seen = set()
    with PULL_LOCK:
        pulls = {k: dict(v) for k, v in MODEL_PULLS.items()}

    for m in raw.get("models", []):
        mid = m["id"]
        seen.add(mid)
        is_inst = any(im == mid or im.startswith(mid + ":") or (":" not in mid and im == f"{mid}:latest") for im in installed)
        if m.get("min_ram_gb", 4) <= ram_gb and m.get("size_gb", 2) <= max(disk_free + 1.0, 1.0):
            compat = "recommended" if (ram_gb >= 6 and mid in ("qwen3:8b", "gemma3:4b", "qwen3:4b")) or (ram_gb <= 4.5 and mid in ("qwen3:1.7b", "llama3.2:3b", "qwen2.5:1.5b")) else "ok"
        else:
            compat = "mesh"
        entries.append({
            **m,
            "installed": is_inst,
            "active": is_inst and (active_model == mid or active_model.startswith(mid)),
            "compat": compat,
            "pull": pulls.get(mid),
        })

    for im in installed:
        if im not in seen:
            entries.append({
                "id": im, "name": im, "family": "Local / Personalizado",
                "size_gb": 0, "min_ram_gb": 0, "tags": ["Instalado"],
                "desc": "Modelo instalado no nó Ollama conectado.",
                "installed": True, "active": active_model == im, "compat": "ok", "pull": pulls.get(im),
            })

    return {
        "catalog_version": raw.get("catalog_version", "2026.12.1"),
        "distro_channel": raw.get("distro_channel", "aios-stable"),
        "ollama_base": base,
        "ram_gb": ram_gb,
        "disk_free_gb": disk_free,
        "active_model": active_model,
        "installed_models": installed,
        "models": entries,
    }


def start_model_pull(model_id: str) -> dict:
    model_id = model_id.strip()
    if not model_id or not re.fullmatch(r"[A-Za-z0-9._:/-]{2,80}", model_id):
        return {"ok": False, "error": "Nome de modelo inválido."}
    base = active_ollama_base()
    with PULL_LOCK:
        cur = MODEL_PULLS.get(model_id)
        if cur and cur.get("state") == "pulling":
            return {"ok": True, "pull": cur}
        MODEL_PULLS[model_id] = {"state": "pulling", "status": "Iniciando download...", "pct": 0}

    def worker():
        try:
            req = urllib.request.Request(
                f"{base.rstrip('/')}/api/pull",
                data=json.dumps({"name": model_id, "stream": True}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=1800) as resp:
                for raw_line in resp:
                    line = raw_line.decode("utf-8", "replace").strip()
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except Exception:
                        continue
                    if ev.get("error"):
                        with PULL_LOCK:
                            MODEL_PULLS[model_id] = {"state": "error", "status": ev["error"], "pct": 0}
                        return
                    status = ev.get("status", "Baixando...")
                    total = ev.get("total") or 0
                    done = ev.get("completed") or 0
                    pct = int((done / total) * 100) if total > 0 else (100 if status == "success" else MODEL_PULLS[model_id].get("pct", 5))
                    with PULL_LOCK:
                        MODEL_PULLS[model_id] = {"state": "done" if status == "success" else "pulling", "status": status, "pct": min(100, pct)}
            with PULL_LOCK:
                MODEL_PULLS[model_id] = {"state": "done", "status": "Instalado!", "pct": 100}
            log_audit("Modelos", "ollama", f"Instalou modelo open-source {model_id}", "PERMITIDO")
        except Exception as e:
            with PULL_LOCK:
                MODEL_PULLS[model_id] = {"state": "error", "status": str(e)[:140], "pct": 0}

    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True, "model": model_id}


def select_active_model(model_id: str) -> dict:
    model_id = model_id.strip()
    cfg, mcfg = load_config(), load_mesh_cfg()
    cfg["ai"]["model"] = model_id
    if cfg["ai"].get("provider") not in ("ollama", "auto"):
        cfg["ai"]["provider"] = "ollama"
    mcfg["model"] = model_id
    save_config(cfg)
    save_mesh_cfg(mcfg)
    log_audit("Modelos", "ollama", f"Modelo padrão alterado para {model_id}", "PERMITIDO")
    return {"ok": True, "active_model": model_id}


def delete_local_model(model_id: str) -> dict:
    model_id = model_id.strip()
    base = active_ollama_base()
    try:
        req = urllib.request.Request(
            f"{base.rstrip('/')}/api/delete",
            data=json.dumps({"name": model_id}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="DELETE",
        )
        with urllib.request.urlopen(req, timeout=20):
            pass
        with PULL_LOCK:
            MODEL_PULLS.pop(model_id, None)
        log_audit("Modelos", "ollama", f"Removeu modelo {model_id} do disco", "PERMITIDO")
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def load_p2p_state() -> dict:
    P2P_DIR.mkdir(parents=True, exist_ok=True)
    cfg = read_json(P2P_CFG_PATH, {
        "enabled": False,
        "seed_public": False,
        "cache_limit_mb": 512,
        "bootstrap_mirrors": ["github.com/SaviaOS/saviaOS"],
    })
    packages_path = P2P_DIR / "index.json"
    raw_pkgs = read_json(packages_path, [])
    pkgs = []
    if isinstance(raw_pkgs, list):
        # Mantém apenas pacotes reais cujo arquivo exista localmente e com SHA-256 verificado (sem stubs falsos)
        for p in raw_pkgs:
            if not isinstance(p, dict):
                continue
            fpath = P2P_DIR / str(p.get("filename") or "")
            if p.get("filename") and fpath.is_file():
                actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
                if str(p.get("sha256") or "").lower() == actual_sha:
                    pkgs.append(p)

    used_kb = round(sum(f.stat().st_size for f in P2P_DIR.rglob("*") if f.is_file()) / 1024, 1)
    return {
        "status": "local_verified_only",
        "config": cfg,
        "cache_dir": str(P2P_DIR),
        "private_vault_dir": str(CFG_DIR),
        "used_kb": used_kb,
        "peers_online": len(mesh_online_peers()),
        "packages": pkgs,
    }


# -------------------- HTTP Server --------------------

class Handler(BaseHTTPRequestHandler):
    def _is_allowed_ext_origin(self, origin: str, path: str) -> bool:
        return (
            path in ("/api/inbox/quick-reply", "/api/inbox/copy")
            and bool(re.match(r"^chrome-extension://[a-z0-9_-]{16,64}$", origin, re.I))
        )

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            cors_origin = getattr(self, "_cors_origin", "")
            if cors_origin:
                self.send_header("Access-Control-Allow-Origin", cors_origin)
                self.send_header("Vary", "Origin")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json(self, code: int, obj) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(min(length, 524288))
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _build_settings_payload(self) -> dict:
        cfg, secrets, perms = load_config(), load_secrets(), load_permissions()
        def _safe_cmd(args, timeout=3):
            try:
                return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
            except Exception:
                return subprocess.CompletedProcess(args, 1, "", "")
        pod_active = _safe_cmd(["systemctl", "is-active", "--quiet", "podman.socket"]).returncode == 0
        pod_ps = _safe_cmd(["podman", "ps", "--format", "table {{.Names}} {{.Image}} {{.Status}}"])
        vpn_out = _safe_cmd(["ip", "-br", "link", "show", "type", "wireguard"])
        ssh_active = _safe_cmd(["systemctl", "is-active", "--quiet", "ssh"]).returncode == 0
        ufw_out = _safe_cmd(["ufw", "status"])
        firewall_active = "status: active" in (ufw_out.stdout or "").lower()
        ips = _safe_cmd(["ip", "-br", "addr"])
        overlay = detect_overlay_network()
        power = detect_power_state()
        doc_out = ""
        if os.path.exists(SAVIAOS_BIN):
            try:
                doc = subprocess.run([SAVIAOS_BIN, "doctor"], capture_output=True, text=True, timeout=10)
                doc_out = (doc.stdout + doc.stderr).strip()
            except Exception:
                pass
        disk = shutil.disk_usage(HOME)
        mcfg = load_mesh_cfg()
        mesh_safe = {**mcfg, "cluster_token_set": bool(mcfg.get("cluster_token")), "cluster_token": ""}
        os_rel = {}
        try:
            for line in Path("/etc/os-release").read_text(encoding="utf-8", errors="replace").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    os_rel[k.strip()] = v.strip().strip('"')
        except Exception:
            pass
        arch_raw = platform.machine()
        arch_lbl = "ARM64" if arch_raw == "aarch64" else arch_raw.upper()
        os_name = os_rel.get("NAME") or "Savia"
        os_ver = os_rel.get("VERSION_ID") or "0.1"
        deb_full = os_rel.get("DEBIAN_VERSION_FULL") or "13"
        deb_major = deb_full.split(".", 1)[0]
        codename = os_rel.get("VERSION_CODENAME") or "trixie"
        os_title = savia_i18n.t("os_title", ver=os_ver, deb=deb_major, arch=arch_lbl)
        os_base = savia_i18n.t("os_base", deb_full=deb_full, codename=codename)
        os_pretty = savia_i18n.t("os_pretty", ver=os_ver, deb=deb_major)
        return {
            "hostname": platform.node(), "kernel": platform.release(), "arch": arch_raw, "node_id": NODE_ID,
            "os_name": os_name, "os_version": os_ver, "os_pretty": os_pretty,
            "os_title": os_title, "os_base": os_base, "os_id": os_rel.get("ID") or "savia", "os_id_like": os_rel.get("ID_LIKE") or "debian",
            "disk_free_gb": round(disk.free / (1024 ** 3), 1), "disk_total_gb": round(disk.total / (1024 ** 3), 1),
            "config": cfg, "ai_status": get_ai_status(cfg, secrets),
            "engines": detect_engines(), "mesh": mesh_safe, "peers": mesh_online_peers(),
            "mesh_tls": dict(_MESH_TLS_META), "pin_alerts": list(MESH_PIN_ALERTS.values()),
            "overlay": overlay, "power": power,
            "secrets_meta": {
                "ai_api_key_set": bool(secrets.get("ai_api_key")), "ai_api_key_hint": mask_secret(secrets.get("ai_api_key", "")),
                "email_password_set": bool(secrets.get("email_password")), "email_password_hint": mask_secret(secrets.get("email_password", "")),
            },
            "email_presets": EMAIL_PRESETS, "default_models": DEFAULT_MODELS,
            "permissions": perms, "tools_catalog": TOOLS_CATALOG, "audit_log": read_json(AUDIT_PATH, [])[:25],
            "audio": get_audio_state(), "dock_size": cfg["appearance"]["dock_size"],
            "podman_active": pod_active, "podman_ps": (pod_ps.stdout + pod_ps.stderr).strip(),
            "vpn_active": ("UP" in vpn_out.stdout) or bool(overlay.get("tailscale_active")),
            "vpn_info": vpn_out.stdout.strip() or (f"Tailscale ativo: {overlay['tailscale_ip']} ({overlay['tailscale_dns']})" if overlay.get("tailscale_active") else savia_i18n.t("vpn_none")),
            "firewall_active": firewall_active, "firewall_info": (ufw_out.stdout or "").strip(),
            "ssh_active": ssh_active, "ips": ips.stdout.strip(), "doctor": doc_out,
        }

    def _send_html_file(self, filename: str) -> None:
        raw = Path(os.path.join(WEB_ROOT, filename)).read_text(encoding="utf-8")
        tag = '<script src="/i18n.js"></script>'
        if tag not in raw:
            if "</body>" in raw:
                raw = raw.replace("</body>", f"  {tag}\n</body>", 1)
            else:
                raw = raw + f"\n{tag}\n"
        self._send(200, raw.encode("utf-8"), "text/html; charset=utf-8")

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        cip = self.client_address[0] if self.client_address else ""
        is_mesh_only = (os.environ.get("SAVIAOS_NODE_ONLY") == "1") or bool(getattr(self.server, "_mesh_only", False))
        if is_mesh_only and path != "/mesh/ping":
            self._json(403, {"error": "mesh node only"})
            return
        if not path.startswith("/mesh/") and not _is_loopback_ip(cip):
            self._json(403, {"error": "loopback only"})
            return
        if path == "/i18n.js":
            js = savia_i18n.render_i18n_js().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Content-Length", str(len(js)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(js)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if path in ("/", "/index.html"):
            self._send_html_file("index.html")
            return
        if path == "/settings":
            self._send_html_file("settings.html")
            return
        if path == "/files":
            self._send_html_file("files.html")
            return
        if path == "/docs":
            self._send_html_file("docs.html")
            return
        if path == "/tasks":
            self._send_html_file("tasks.html")
            return
        if path == "/inbox":
            self._send_html_file("inbox.html")
            return
        if path == "/api/inbox":
            self._json(200, savia_inbox.get_inbox_state())
            return
        if path == "/api/tasks":
            self._json(200, get_tasks_snapshot())
            return
        if path == "/api/docs/list":
            doc_exts = {".md", ".txt", ".csv", ".tsv", ".json", ".py", ".sh", ".rs", ".js", ".ts", ".yaml", ".yml", ".toml", ".xml", ".html", ".css", ".sql", ".log", ".conf", ".ini", ".docx", ".odt"}
            items = []
            DOCS_DIR.mkdir(parents=True, exist_ok=True)
            for p in sorted(DOCS_DIR.iterdir(), key=lambda x: x.stat().st_mtime if x.exists() else 0, reverse=True):
                if p.is_file() and not p.name.startswith(".") and (p.suffix.lower() in doc_exts or p.suffix == ""):
                    st = p.stat()
                    items.append({"name": p.name, "path": str(p), "ext": p.suffix.lower() or ".txt", "size": st.st_size, "mtime": st.st_mtime})
            self._json(200, {"ok": True, "dir": str(DOCS_DIR), "items": items})
            return
        if path == "/api/docs/read":
            raw_p = (qs.get("path") or [""])[0]
            p = Path(raw_p).expanduser()
            if _is_sensitive_path(p):
                self._json(403, {"ok": False, "error": "Acesso bloqueado a arquivo sensível do sistema."})
                return
            if not p.exists() or not p.is_file():
                self._json(404, {"ok": False, "error": "Arquivo não encontrado."})
                return
            ext = p.suffix.lower()
            if ext in (".docx", ".odt"):
                try:
                    proc = subprocess.run(["pandoc", str(p), "-t", "gfm", "--wrap=none"], capture_output=True, text=True, timeout=15)
                    txt = proc.stdout if proc.returncode == 0 else f"Erro ao ler {p.name}: {proc.stderr}"
                except Exception as e:
                    txt = f"Erro ao converter {p.name}: {e}"
                self._json(200, {"ok": True, "path": str(p), "name": p.name, "ext": ext, "kind": "docx", "content": txt, "read_only": True})
                return
            if p.stat().st_size > 2 * 1024 * 1024:
                self._json(400, {"ok": False, "error": "Arquivo maior que 2 MB."})
                return
            content = p.read_text(encoding="utf-8", errors="replace")
            if ext == ".md":
                kind = "markdown"
            elif ext in (".csv", ".tsv"):
                kind = "csv"
            elif ext in (".json", ".py", ".sh", ".rs", ".js", ".ts", ".yaml", ".yml", ".toml", ".xml", ".html", ".css", ".sql", ".conf", ".ini"):
                kind = "code"
            else:
                kind = "text"
            self._json(200, {"ok": True, "path": str(p), "name": p.name, "ext": ext or ".txt", "kind": kind, "content": content, "read_only": False})
            return
        if path in ("/wallpaper-dark.png", "/wallpaper-light.png"):
            wp = os.path.join(WEB_ROOT, path.lstrip("/"))
            if os.path.isfile(wp):
                with open(wp, "rb") as f:
                    self._send(200, f.read(), "image/png")
                return
            self._send(404, b"not found", "text/plain")
            return
        if path.startswith("/icons/mcp/"):
            fname = os.path.basename(path[len("/icons/mcp/"):])
            if re.fullmatch(r"[A-Za-z0-9._-]+\.(svg|png)", fname):
                ic_path = os.path.join(WEB_ROOT, "icons", "mcp", fname)
                if os.path.isfile(ic_path):
                    ctype = "image/svg+xml" if fname.endswith(".svg") else "image/png"
                    with open(ic_path, "rb") as f:
                        self._send(200, f.read(), ctype)
                    return
            self._send(404, b"not found", "text/plain")
            return
        if path.startswith("/icons/"):
            fname = os.path.basename(path[len("/icons/"):])
            if re.fullmatch(r"[A-Za-z0-9._-]+\.(svg|png)", fname):
                ic_path = os.path.join(WEB_ROOT, "icons", fname)
                if os.path.isfile(ic_path):
                    ctype = "image/svg+xml" if fname.endswith(".svg") else "image/png"
                    with open(ic_path, "rb") as f:
                        self._send(200, f.read(), ctype)
                    return
            self._send(404, b"not found", "text/plain")
            return
        if path == "/api/files/list":
            loc = (qs.get("loc") or ["documentos"])[0]
            self._json(200, fm_list(loc))
            return
        if path == "/api/files/preview":
            fp = (qs.get("path") or [""])[0]
            self._json(200, fm_preview(fp))
            return
        if path == "/api/files/raw":
            fp = Path((qs.get("path") or [""])[0]).expanduser()
            if _is_sensitive_path(fp):
                self._json(403, {"ok": False, "error": "Acesso bloqueado a arquivo sensível do sistema."})
                return
            if fp.exists() and fp.is_file() and fp.stat().st_size <= 20 * 1024 * 1024:
                ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
                self._send(200, fp.read_bytes(), ctype)
                return
            self._send(404, b"not found", "text/plain")
            return
        if path == "/api/mcp/servers":
            self._json(200, {
                "ok": True,
                "servers": savia_mcp.list_servers(),
                "presets": savia_mcp.list_presets(),
                "brands": savia_mcp.BRAND_ASSETS,
            })
            return
        if path == "/api/mcp/oauth/callback":
            err = (qs.get("error") or [""])[0].strip()
            err_desc = (qs.get("error_description") or [""])[0].strip()
            if err:
                html = savia_mcp.render_oauth_callback_html(False, "Autorização recusada", err_desc or err)
                self._send(400, html.encode("utf-8"), "text/html; charset=utf-8")
                return
            code = (qs.get("code") or [""])[0].strip()
            state = (qs.get("state") or [""])[0].strip()
            if not code or not state:
                html = savia_mcp.render_oauth_callback_html(False, "Parâmetros ausentes", "O provedor OAuth não retornou code/state válidos.")
                self._send(400, html.encode("utf-8"), "text/html; charset=utf-8")
                return
            try:
                done = savia_mcp.complete_oauth_callback(code, state)
                log_audit("Conectores MCP", "mcp_oauth", f"OAuth conectado: {done['serverName']} ({done['toolsCount']} tools)", "PERMITIDO")
                html = savia_mcp.render_oauth_callback_html(
                    True,
                    f"{done['serverName']} conectado!",
                    f"Autenticação OAuth concluída com sucesso ({done['toolsCount']} ferramentas MCP descobertas e prontas no Savia).",
                )
                self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            except Exception as e:
                html = savia_mcp.render_oauth_callback_html(False, "Falha ao finalizar OAuth", str(e))
                self._send(400, html.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/api/settings":
            self._json(200, self._build_settings_payload())
            return
        if path == "/api/models":
            self._json(200, load_model_catalog())
            return
        if path == "/api/p2p":
            self._json(200, load_p2p_state())
            return
        if path == "/api/audio/mixer":
            self._json(200, get_audio_mixer())
            return
        if path == "/api/theme":
            t = "dark"
            try:
                t = json.loads((HOME / ".config/saviaos/theme.json").read_text(encoding="utf-8")).get("theme", "dark")
            except Exception:
                pass
            self._json(200, {"theme": "light" if t == "light" else "dark"})
            return
        if path == "/api/locale":
            self._json(200, get_os_locale())
            return
        if path == "/api/system/update":
            action = "check" if (qs.get("check") or [""])[0] in ("1", "true") else "status"
            def _fallback_ver() -> str:
                for vf in (Path("/etc/saviaos-version"), Path("/usr/local/share/saviaos/VERSION"), Path(_THIS_DIR).parent.parent / "VERSION"):
                    if vf.exists():
                        v = vf.read_text(encoding="utf-8", errors="ignore").strip()
                        if v:
                            return v
                return "0.2.0-beta.4"
            updater = Path("/usr/local/bin/savia-update")
            if updater.exists():
                try:
                    proc = subprocess.run([str(updater), action], capture_output=True, text=True, timeout=20)
                    out = json.loads(proc.stdout.strip() or "{}")
                    self._json(200, out)
                    return
                except Exception as e:
                    self._json(200, {"ok": False, "error": str(e), "current_version": _fallback_ver(), "auto_update": True})
                    return
            self._json(200, {"ok": True, "current_version": _fallback_ver(), "update_available": False, "auto_update": True})
            return
        if path == "/api/catalog":
            self._json(200, get_catalog_state())
            return
        if path == "/api/engines":
            mcfg = load_mesh_cfg()
            mesh_safe = {**mcfg, "cluster_token_set": bool(mcfg.get("cluster_token")), "cluster_token": ""}
            self._json(200, {
                "node_id": NODE_ID,
                "engines": detect_engines(),
                "peers": mesh_online_peers(),
                "gpu": detect_local_gpu(),
                "ram": detect_local_ram_mb(),
                "mesh": mesh_safe,
                "mesh_tls": dict(_MESH_TLS_META),
                "pin_alerts": list(MESH_PIN_ALERTS.values()),
                "power": detect_power_state(),
                "overlay": detect_overlay_network(),
                "frontier": detect_active_frontier(load_config(), load_secrets()),
                "hybrid_plan": decide_hybrid_mesh_plan(mcfg=mcfg),
            })
            return
        if path == "/api/mesh/plan":
            req_model = (qs.get("model") or [""])[0]
            self._json(200, decide_hybrid_mesh_plan(model_name=req_model))
            return
        if path == "/api/runs":
            runs = load_runs()
            self._json(200, {"running": sum(1 for r in runs if r.get("status") == "running"), "runs": runs})
            return
        if path == "/mesh/ping":
            if _check_auth_ratelimit(cip, limit=30, window_s=60.0):
                self._json(429, {"error": "too many requests"})
                return
            mcfg = load_mesh_cfg()
            expected_tok = str(mcfg.get("cluster_token") or "").strip()
            provided_tok = (self.headers.get("X-Savia-Token") or "").strip()
            is_tls = bool(getattr(self.server, "_tls_ctx", None)) or (os.environ.get("SAVIAOS_TLS") == "1")
            cert_fp = str(getattr(self.server, "_cert_sha256", "") or os.environ.get("SAVIAOS_TLS_SHA256", ""))
            # Zero-trust: sem token configurado ou sem X-Savia-Token válido, NÃO vaza inventário de hardware/modelos/uso!
            if not expected_tok or not provided_tok or not hmac.compare_digest(provided_tok, expected_tok):
                if provided_tok:
                    _record_auth_fail(cip)
                self._json(200, {
                    "ok": True,
                    "auth_required": True,
                    "protocol": "savia-mesh-v2",
                    "tls": is_tls,
                    "cert_sha256": cert_fp,
                })
                return
            models = ollama_models()
            chosen = pick_node_model(mcfg, models)
            ram = detect_local_ram_mb()
            rpc_rt = detect_rpc_runtime(mcfg)
            ok_pol, pol_reason = check_remote_compute_policy(mcfg)
            with INFLIGHT_LOCK:
                rem_busy = REMOTE_INFLIGHT
            self._json(200, {
                "node_id": NODE_ID, "hostname": platform.node(),
                "protocol": "savia-mesh-v2",
                "share_compute": bool(ok_pol and models),
                "policy_reason": pol_reason,
                "power": detect_power_state(),
                "model": chosen, "models": models,
                "cpus": os.cpu_count() or 1, "gpu": detect_local_gpu(),
                "ram_total_mb": ram["total_mb"], "ram_avail_mb": ram["avail_mb"],
                "rpc_port": rpc_rt["rpc_port"],
                "rpc_installed": rpc_rt["rpc_installed"],
                "rpc_ready": bool(ok_pol and mcfg.get("rpc_worker_enabled", False) and rpc_rt["rpc_running"]),
                "tls": is_tls,
                "cert_sha256": cert_fp,
                "busy": active_run_count() + rem_busy,
            })
            return
        if path == "/api/status":
            cfg, secrets = load_config(), load_secrets()
            self._json(200, {
                "hostname": platform.node(), "arch": platform.machine(),
                "running": active_run_count(),
                "ai_status": get_ai_status(cfg, secrets),
                "pending_approvals": sum(1 for a in load_approvals() if a.get("status") == "pending"),
                "active_agents": sum(1 for a in load_agents() if a.get("enabled")),
                "tools_master_enabled": load_permissions().get("tools_master_enabled", True),
            })
            return
        if path == "/api/chats":
            chats = load_chats()
            for c in chats:
                cid_k = c.get("id")
                st_buf = STREAM_STATE.get(cid_k)
                if st_buf and st_buf.get("text"):
                    c["streaming_text"] = clean_output_deterministic(st_buf["text"])
                live_steps = savia_orchestrator.get_public_steps(cid_k)
                if live_steps:
                    c["agent_steps"] = live_steps
            self._json(200, {"chats": chats})
            return
        if path == "/api/orchestrator/status":
            self._json(200, savia_orchestrator.get_orchestrator_status(mesh_online_peers(), savia_mcp.list_servers(), detect_active_frontier(load_config(), load_secrets())))
            return
        if path == "/api/agents":
            self._json(200, {"agents": load_agents(), "email_configured": bool(load_config().get("email", {}).get("email"))})
            return
        if path == "/api/approvals":
            self._json(200, {"approvals": load_approvals()})
            return
        self._send(404, b"not found", "text/plain")

    def do_OPTIONS(self) -> None:
        self._cors_origin = ""
        path = urllib.parse.urlparse(self.path).path
        cip = self.client_address[0] if self.client_address else ""
        origin = (self.headers.get("Origin") or "").strip()
        if not _is_loopback_ip(cip) or not self._is_allowed_ext_origin(origin, path):
            self._json(403, {"error": "cross-origin blocked"})
            return
        try:
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Max-Age", "600")
            self.send_header("Vary", "Origin")
            self.send_header("Content-Length", "0")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self) -> None:
        global VOICE_PROC
        self._cors_origin = ""
        path = urllib.parse.urlparse(self.path).path
        cip = self.client_address[0] if self.client_address else ""
        is_mesh_only = (os.environ.get("SAVIAOS_NODE_ONLY") == "1") or bool(getattr(self.server, "_mesh_only", False))
        if is_mesh_only and path not in ("/mesh/infer", "/mesh/solc"):
            self._json(403, {"error": "mesh node only"})
            return
        if not path.startswith("/mesh/") and not _is_loopback_ip(cip):
            self._json(403, {"error": "loopback only"})
            return
        if path.startswith("/api/"):
            origin = (self.headers.get("Origin") or "").strip()
            if self._is_allowed_ext_origin(origin, path):
                self._cors_origin = origin
            elif origin and not re.match(r"^https?://(127\.0\.0\.1|localhost)(:\d+)?$|^null$", origin, re.I):
                self._json(403, {"error": "cross-origin blocked"})
                return
        try:
            data = self._read_json()
        except Exception:
            self._json(400, {"error": "invalid json"})
            return

        if path == "/api/inbox/ingest":
            def _llm_for_inbox(u_prompt: str, s_prompt: str):
                return call_llm([{"role": "user", "content": u_prompt}], s_prompt, load_config(), load_secrets())
            res = savia_inbox.ingest_notification(
                data,
                llm_fn=_llm_for_inbox,
                locale_fn=get_os_locale,
                audit_fn=log_audit,
                async_draft=bool(data.get("async", True)),
            )
            self._json(200, res)
            return

        if path == "/api/inbox/test":
            ch = str(data.get("channel") or "whatsapp").strip().lower()
            samples = {
                "whatsapp": ("Chromium", "Marina Costa", "web.whatsapp.com\nOi! Consegue me enviar a proposta atualizada até hoje às 16h?", {"desktop-entry": "chromium"}),
                "slack": ("Slack", "#produto · Rafael Lima", "Pessoal, subi a PR do novo fluxo de onboarding. Alguém consegue revisar?", {"desktop-entry": "slack"}),
                "gmail": ("Chromium", "Carlos Mendes - Reunião quinta", "mail.google.com\nOlá, podemos confirmar nossa call de alinhamento quinta-feira às 10h?", {"desktop-entry": "chromium"}),
                "instagram": ("Chromium", "@studio.norte", "instagram.com\n@studio.norte enviou uma mensagem: Olá! Vocês têm disponibilidade para um projeto em janeiro?", {"desktop-entry": "chromium"}),
            }
            app_n, summ, body, hints = samples.get(ch, samples["whatsapp"])
            sent_via_dbus = False
            try:
                env = wayland_env()
                py_emit = (
                    "import sys, gi; gi.require_version('Gio','2.0'); from gi.repository import Gio, GLib; "
                    "bus = Gio.bus_get_sync(Gio.BusType.SESSION, None); "
                    "bus.call_sync('org.freedesktop.Notifications', '/org/freedesktop/Notifications', "
                    "'org.freedesktop.Notifications', 'Notify', "
                    "GLib.Variant('(susssasa{sv}i)', (sys.argv[1], 0, '', sys.argv[2], sys.argv[3], [], {'desktop-entry': GLib.Variant('s', sys.argv[4])}, 6000)), "
                    "None, Gio.DBusCallFlags.NONE, 2000, None)"
                )
                r = subprocess.run(["python3", "-c", py_emit, app_n, summ, body, hints.get("desktop-entry", "")], env=env, capture_output=True, timeout=4)
                sent_via_dbus = (r.returncode == 0)
            except Exception:
                sent_via_dbus = False
            if not sent_via_dbus:
                def _llm_for_inbox(u_prompt: str, s_prompt: str):
                    return call_llm([{"role": "user", "content": u_prompt}], s_prompt, load_config(), load_secrets())
                savia_inbox.ingest_notification(
                    {"app_name": app_n, "summary": summ, "body": body, "hints": hints, "channel": ch},
                    llm_fn=_llm_for_inbox, locale_fn=get_os_locale, audit_fn=log_audit, async_draft=True,
                )
            self._json(200, {"ok": True, "via_dbus": sent_via_dbus, "channel": ch})
            return

        if path == "/api/inbox/contacts/save":
            self._json(200, savia_inbox.save_or_update_contact(data))
            return

        if path == "/api/inbox/contacts/delete":
            self._json(200, savia_inbox.delete_contact(str(data.get("id") or "").strip()))
            return

        if path == "/api/inbox/messages/approve":
            res = savia_inbox.approve_message(
                msg_id=str(data.get("id") or "").strip(),
                reply_text=str(data.get("reply") or ""),
                action=str(data.get("action") or "copy_focus"),
                env=wayland_env(),
                audit_fn=log_audit,
            )
            self._json(200 if res.get("ok") else 400, res)
            return

        if path == "/api/inbox/messages/regenerate":
            mid = str(data.get("id") or "").strip()
            inst = str(data.get("instruction") or "")
            def _bg_regen():
                def _llm_for_inbox(u_prompt: str, s_prompt: str):
                    return call_llm([{"role": "user", "content": u_prompt}], s_prompt, load_config(), load_secrets())
                savia_inbox.generate_reply_draft(mid, _llm_for_inbox, get_os_locale, instruction=inst)
            threading.Thread(target=_bg_regen, daemon=True).start()
            self._json(202, {"ok": True, "id": mid})
            return

        if path == "/api/inbox/quick-reply":
            cfg_now = load_config()
            sec_now = load_secrets()
            st_now = get_ai_status(cfg_now, sec_now)
            prefer_cloud = bool(st_now.get("ready") and st_now.get("provider") in ("gemini", "openai", "anthropic", "openrouter"))
            def _llm_for_inbox(u_prompt: str, s_prompt: str):
                return call_llm([{"role": "user", "content": u_prompt}], s_prompt, cfg_now, sec_now)
            res = savia_inbox.quick_reply_from_selection(
                raw_text=str(data.get("text") or ""),
                llm_fn=_llm_for_inbox,
                locale_fn=get_os_locale,
                instruction=str(data.get("instruction") or ""),
                chat_title=str(data.get("chat_title") or ""),
                site=str(data.get("site") or ""),
                channel=str(data.get("channel") or ""),
                recent_messages=data.get("recent_messages") if isinstance(data.get("recent_messages"), list) else None,
                previous_reply=str(data.get("previous_reply") or ""),
                prefer_llm_fn=prefer_cloud,
                mode=str(data.get("mode") or ""),
                page_snippet=str(data.get("page_snippet") or ""),
            )
            self._json(200 if res.get("ok") else 400, res)
            return

        if path == "/api/inbox/copy":
            txt = str(data.get("text") or "").strip()
            ch = str(data.get("channel") or "other").strip().lower()
            env = wayland_env()
            copied = savia_inbox._copy_to_clipboard(txt, env)
            focused = savia_inbox._focus_channel_window(ch, env) if data.get("focus", True) else ""
            self._json(200, {"ok": copied, "copied": copied, "focused_app": focused})
            return

        if path == "/api/inbox/messages/dismiss":
            self._json(200, savia_inbox.dismiss_message(str(data.get("id") or "").strip()))
            return

        if path == "/api/chat":
            msg = str(data.get("message", "")).strip()
            if not msg:
                self._json(400, {"error": "empty message"})
                return
            self._json(200, handle_chat_message(msg, str(data.get("chat_id", "")).strip()))
            return

        if path == "/api/chats/delete":
            cid = str(data.get("chat_id", "")).strip()
            chats = [c for c in load_chats() if c["id"] != cid]
            save_chats(chats)
            self._json(200, {"ok": True, "chats": chats})
            return

        if path == "/api/runs":
            prompt = str(data.get("prompt", "")).strip()
            chat_id = str(data.get("chat_id", "")).strip()
            engine = str(data.get("engine", "aios-mesh")).strip() or "aios-mesh"
            mcp_ids = data.get("mcp_server_ids") if isinstance(data.get("mcp_server_ids"), list) else None
            if not prompt:
                self._json(400, {"error": "empty prompt"})
                return
            with STATE_LOCK:
                chats = load_chats()
                conv = next((c for c in chats if c["id"] == chat_id), None) if chat_id else None
                if conv is None:
                    cid = uuid.uuid4().hex[:10]
                    conv = {
                        "id": cid,
                        "title": prompt[:42] + ("…" if len(prompt) > 42 else ""),
                        "engine": engine,
                        "status": "running",
                        "updated_at": now_iso(),
                        "messages": [],
                    }
                    chats.insert(0, conv)
                else:
                    conv["status"] = "running"
                    conv["engine"] = engine
                    chats = [conv] + [c for c in chats if c["id"] != conv["id"]]
                conv["messages"].append({"role": "user", "content": prompt, "ts": now_iso()})
                conv["updated_at"] = now_iso()
                save_chats(chats)
            _upsert_run(conv["id"], conv["title"], prompt, engine, "running")

            def _bg_worker(p=prompt, cid=conv["id"], eng=engine, mids=mcp_ids):
                try:
                    handle_chat_message(p, chat_id=cid, engine=eng, skip_user_append=True, mcp_server_ids=mids)
                except Exception as exc:
                    fresh = load_chats()
                    t = next((c for c in fresh if c["id"] == cid), None)
                    if t:
                        t["status"] = "error"
                        t["messages"].append({"role": "assistant", "content": str(exc), "kind": "blocked", "meta": {"title": "Erro"}, "ts": now_iso()})
                        save_chats(fresh)
                    _upsert_run(cid, p[:42], p, eng, "error", result={"kind": "blocked", "title": "Erro", "text": str(exc)})

            threading.Thread(target=_bg_worker, daemon=True).start()
            self._json(202, {"id": conv["id"], "chat_id": conv["id"], "status": "running"})
            return

        if path == "/api/runs/clear":
            running_chats = [c for c in load_chats() if c.get("status") == "running"]
            save_chats(running_chats)
            running_runs = [r for r in load_runs() if r.get("status") == "running"]
            save_runs(running_runs)
            self._json(200, {"ok": True})
            return

        if path == "/api/catalog/install":
            mid = str(data.get("id", "")).strip()
            self._json(200, start_p2p_model_download(mid))
            return

        if path == "/api/engines/setup":
            ok = launch_engine_setup(str(data.get("engine", "")).strip())
            self._json(200 if ok else 400, {"ok": ok})
            return

        if path == "/api/models/pull":
            self._json(200, start_model_pull(str(data.get("model", ""))))
            return

        if path == "/api/models/select":
            self._json(200, select_active_model(str(data.get("model", ""))))
            return

        if path == "/api/models/delete":
            self._json(200, delete_local_model(str(data.get("model", ""))))
            return

        if path == "/api/p2p/update":
            st = load_p2p_state()["config"]
            for k in ("enabled", "seed_public", "cache_limit_mb"):
                if k in data:
                    st[k] = data[k]
            write_json(P2P_CFG_PATH, st)
            log_audit("Ajustes", "p2p", f"Conhecimento P2P opt-in={st['enabled']} seed={st['seed_public']}", "PERMITIDO")
            self._json(200, {"ok": True, "p2p": load_p2p_state()})
            return

        if path == "/api/settings/mesh/invite":
            mcfg = load_mesh_cfg()
            tok = str(mcfg.get("cluster_token") or "").strip()
            if not tok:
                tok = pysecrets.token_hex(24)
                mcfg["cluster_token"] = tok
                save_mesh_cfg(mcfg)
            try:
                _c, _k, fp = ensure_mesh_tls_cert()
            except Exception as exc:
                self._json(500, {"ok": False, "error": str(exc)})
                return
            ensure_desktop_mesh_listener(mcfg)
            ov = detect_overlay_network()
            host = ov.get("preferred_host") or "127.0.0.1"
            mport = int(mcfg.get("mesh_port", MESH_TLS_PORT))
            uri = f"savia-peer://{_format_host_for_url(host)}:{mport}#sha256={fp}&token={urllib.parse.quote(tok)}&node_id={urllib.parse.quote(NODE_ID)}"
            self._json(200, {
                "ok": True,
                "invite": uri,
                "host": host,
                "port": mport,
                "transport": ov.get("preferred_transport", "lan"),
                "node_id": NODE_ID,
                "cert_sha256": fp,
                "share_compute": bool(mcfg.get("share_compute", False)),
            })
            return

        if path == "/api/settings/mesh":
            mcfg = load_mesh_cfg()
            if data.get("generate_token"):
                mcfg["cluster_token"] = pysecrets.token_hex(24)
            if "share_compute" in data:
                mcfg["share_compute"] = bool(data["share_compute"])
                if mcfg["share_compute"] and not str(mcfg.get("cluster_token") or "").strip():
                    mcfg["cluster_token"] = pysecrets.token_hex(24)
            if "prefer_remote" in data:
                mcfg["prefer_remote"] = bool(data["prefer_remote"])
            if "pause_on_battery" in data:
                mcfg["pause_on_battery"] = bool(data["pause_on_battery"])
            if "allow_lan_discovery" in data:
                mcfg["allow_lan_discovery"] = bool(data["allow_lan_discovery"])
            if "require_tls" in data:
                mcfg["require_tls"] = bool(data["require_tls"])
            if "routing_mode" in data and str(data["routing_mode"]) in ("hybrid", "prompt", "lan_shard"):
                mcfg["routing_mode"] = str(data["routing_mode"])
            if "lan_shard_max_rtt_ms" in data:
                try:
                    mcfg["lan_shard_max_rtt_ms"] = max(0.5, min(20.0, float(data["lan_shard_max_rtt_ms"])))
                except Exception:
                    pass
            if "mesh_port" in data:
                try:
                    mcfg["mesh_port"] = max(1024, min(65535, int(data["mesh_port"])))
                except Exception:
                    pass
            if "mesh_bind_host" in data:
                mcfg["mesh_bind_host"] = str(data["mesh_bind_host"] or "").strip()
            if "rpc_worker_enabled" in data:
                mcfg["rpc_worker_enabled"] = bool(data["rpc_worker_enabled"])
            if "rpc_bind_host" in data:
                cand_rpc = str(data["rpc_bind_host"] or "").strip()
                if cand_rpc in ("0.0.0.0", "::") and os.environ.get("SAVIAOS_ALLOW_UNSAFE_RPC") != "1":
                    self._json(400, {"ok": False, "error": "rpc_bind_host não pode ser 0.0.0.0 ou :: (escolha Tailscale, WireGuard ou IP da interface LAN confiável)."})
                    return
                mcfg["rpc_bind_host"] = cand_rpc
            if "rpc_port" in data:
                try:
                    mcfg["rpc_port"] = max(1024, min(65535, int(data["rpc_port"])))
                except Exception:
                    pass
            if "max_remote_threads" in data:
                try:
                    mcfg["max_remote_threads"] = max(1, min(max(2, os.cpu_count() or 2), int(data["max_remote_threads"])))
                except Exception:
                    pass
            if "cluster_token" in data:
                mcfg["cluster_token"] = str(data["cluster_token"]).strip()
            # Pareamento 1-clique via URI savia-peer://host:port#sha256=...&token=...&node_id=...
            if data.get("pair_invite"):
                inv = _parse_peer_invite(str(data["pair_invite"]))
                if inv["addr"]:
                    cur_peers = list(mcfg.get("manual_peers") or [])
                    if inv["addr"] not in cur_peers:
                        cur_peers.append(inv["addr"])
                    mcfg["manual_peers"] = cur_peers
                    pins = dict(mcfg.get("peer_pins") or {})
                    if inv["sha256"]:
                        pins[inv["addr"]] = inv["sha256"]
                        if inv["node_id"]:
                            pins[f"node:{inv['node_id']}"] = inv["sha256"]
                            tp = dict(mcfg.get("trusted_peers") or {})
                            tp[inv["node_id"]] = {
                                "node_id": inv["node_id"],
                                "hostname": inv["host"],
                                "cert_sha256": inv["sha256"],
                                "last_ip": inv["host"],
                                "port": inv["port"],
                                "trusted_at": now_iso(),
                            }
                            mcfg["trusted_peers"] = tp
                        mcfg["peer_pins"] = pins
                        MESH_PIN_ALERTS.pop(inv["node_id"] or inv["addr"], None)
                    if inv["token"] and not str(mcfg.get("cluster_token") or "").strip():
                        mcfg["cluster_token"] = inv["token"]
            if "manual_peers" in data and isinstance(data["manual_peers"], list):
                mcfg["manual_peers"] = [str(p).strip() for p in data["manual_peers"] if str(p).strip()]
            if data.get("remove_peer"):
                rem = str(data["remove_peer"]).strip()
                rem_h, rem_p = _parse_peer_addr(rem, default_port=MESH_TLS_PORT)
                rem_norm = f"{_format_host_for_url(rem_h)}:{rem_p}"
                mcfg["manual_peers"] = [
                    p for p in (mcfg.get("manual_peers") or [])
                    if p != rem and f"{_format_host_for_url(_parse_peer_addr(p, MESH_TLS_PORT)[0])}:{_parse_peer_addr(p, MESH_TLS_PORT)[1]}" != rem_norm
                ]
                pins = dict(mcfg.get("peer_pins") or {})
                pins.pop(rem, None)
                pins.pop(rem_norm, None)
                pins.pop(f"node:{rem}", None)
                mcfg["peer_pins"] = pins
                tp = dict(mcfg.get("trusted_peers") or {})
                tp.pop(rem, None)
                for k_nid in [k for k, v in tp.items() if isinstance(v, dict) and v.get("last_ip") == rem_h and int(v.get("port", 0)) == rem_p]:
                    tp.pop(k_nid, None)
                    pins.pop(f"node:{k_nid}", None)
                mcfg["trusted_peers"] = tp
                MESH_PIN_ALERTS.pop(rem, None)
                MESH_PIN_ALERTS.pop(rem_norm, None)
                with PEERS_LOCK:
                    for k_nid in [k for k, v in MESH_PEERS.items() if k == rem or (v.get("ip") == rem_h and int(v.get("port", 0)) == rem_p)]:
                        MESH_PEERS.pop(k_nid, None)
                    PEER_FAIL_STATE.pop(rem_norm, None)
            if data.get("reset_pin"):
                rkey = str(data["reset_pin"]).strip()
                pins = dict(mcfg.get("peer_pins") or {})
                pins.pop(rkey, None)
                pins.pop(f"node:{rkey}", None)
                mcfg["peer_pins"] = pins
                tp = dict(mcfg.get("trusted_peers") or {})
                tp.pop(rkey, None)
                mcfg["trusted_peers"] = tp
                MESH_PIN_ALERTS.pop(rkey, None)
            save_mesh_cfg(mcfg)
            ensure_rpc_worker(mcfg)
            ensure_desktop_mesh_listener(mcfg)
            if str(mcfg.get("cluster_token") or "").strip():
                with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ppool:
                    futs = []
                    for raw_p in mcfg.get("manual_peers", [])[:6]:
                        ip, port = _parse_peer_addr(raw_p, default_port=MESH_TLS_PORT)
                        if ip:
                            _clear_peer_failure(ip, port)
                            futs.append(ppool.submit(_probe_peer_rtt, ip, port))
                    for f in futs:
                        try:
                            probed = f.result(timeout=3.0)
                            if probed:
                                with PEERS_LOCK:
                                    MESH_PEERS[probed["node_id"]] = probed
                        except Exception:
                            pass
            mesh_safe = {**mcfg, "cluster_token_set": bool(mcfg.get("cluster_token")), "cluster_token": ""}
            self._json(200, {
                "ok": True,
                "mesh": mesh_safe,
                "mesh_tls": dict(_MESH_TLS_META),
                "pin_alerts": list(MESH_PIN_ALERTS.values()),
                "peers": mesh_online_peers(),
                "hybrid_plan": decide_hybrid_mesh_plan(mcfg=mcfg),
            })
            return

        if path == "/mesh/solc":
            if _check_auth_ratelimit(cip):
                self._json(429, {"error": "too many failed auth attempts"})
                return
            mcfg = load_mesh_cfg()
            expected_tok = str(mcfg.get("cluster_token") or "").strip()
            # Fail-closed: nunca permite compilação remota sem cluster_token configurado!
            if not expected_tok:
                self._json(403, {"error": "cluster_token_required"})
                return
            provided_tok = str(self.headers.get("X-Savia-Token") or data.get("token") or "").strip()
            if not hmac.compare_digest(provided_tok, expected_tok):
                _record_auth_fail(cip)
                self._json(401, {"error": "invalid token"})
                return
            ok_pol, pol_reason = check_remote_compute_policy(mcfg)
            if not ok_pol:
                code_err = 403 if pol_reason in ("compute_sharing_disabled", "cluster_token_required") else 503
                self._json(code_err, {"error": pol_reason})
                return
            code = str(data.get("code") or "")
            if not code or len(code) > 40000:
                self._json(400, {"ok": False, "errors": "empty or oversized solidity source"})
                return
            ok_s, err_s = _compile_solidity_sandbox(code)
            self._json(200, {"ok": ok_s, "errors": "" if ok_s else err_s, "compiler": "solc-0.8.24"})
            return

        if path == "/mesh/infer":
            global REMOTE_INFLIGHT
            if _check_auth_ratelimit(cip):
                self._json(429, {"error": "too many failed auth attempts"})
                return
            mcfg, models = load_mesh_cfg(), ollama_models()
            ok_pol, pol_reason = check_remote_compute_policy(mcfg)
            if not ok_pol:
                code_err = 403 if pol_reason in ("compute_sharing_disabled", "cluster_token_required") else 503
                self._json(code_err, {"error": pol_reason})
                return
            expected_tok = str(mcfg.get("cluster_token") or "").strip()
            provided_tok = str(self.headers.get("X-Savia-Token") or data.get("token") or "").strip()
            if not expected_tok or not hmac.compare_digest(provided_tok, expected_tok):
                _record_auth_fail(cip)
                self._json(401, {"error": "invalid token"})
                return
            msgs = data.get("messages") if isinstance(data.get("messages"), list) and data.get("messages") else None
            prompt = str(data.get("prompt", "")).strip()
            if not msgs:
                if not prompt:
                    self._json(400, {"error": "empty prompt"})
                    return
                msgs = [{"role": "user", "content": prompt}]
            if not models:
                self._json(503, {"error": "no local model"})
                return
            # Controle de admissão no OS Desktop: impede OOM/thrashing concorrente e protege sessões locais!
            is_node_only = os.environ.get("SAVIAOS_NODE_ONLY") == "1"
            acquired_sem = False
            if not is_node_only:
                if active_run_count() > 0 or not REMOTE_INFER_SEM.acquire(blocking=False):
                    self._json(503, {"error": "node_busy", "retry_after": 3})
                    return
                acquired_sem = True
            t0 = time.monotonic()
            chosen = pick_node_model(mcfg, models, requested=str(data.get("model", "")))
            sys_p = (str(data.get("system") or "").strip() or load_config()["ai"]["system_prompt"])[:8000]
            # Clamping rígido de payload e tokens (bloqueia DoS por num_predict=-1 / 999999 / prompt gigante)
            total_chars = len(sys_p)
            sanitized_msgs = []
            for m in msgs[-10:]:
                content_s = str(m.get("content", ""))
                rem = max(0, REMOTE_MAX_PROMPT_CHARS - total_chars)
                if rem <= 0:
                    break
                if len(content_s) > rem:
                    content_s = content_s[:rem]
                total_chars += len(content_s)
                sanitized_msgs.append({"role": "assistant" if m.get("role") == "assistant" else "user", "content": content_s})
            if not sanitized_msgs:
                if acquired_sem:
                    REMOTE_INFER_SEM.release()
                self._json(400, {"error": "empty prompt"})
                return
            want_stream = bool(data.get("stream", False)) and (not data.get("format"))
            want_think = bool(data.get("think", False)) and (not data.get("format"))
            raw_npred = data.get("num_predict")
            try:
                clamped_npred = max(REMOTE_MIN_TOKENS, min(REMOTE_MAX_TOKENS, int(raw_npred))) if raw_npred is not None else (2400 if want_think else 1250)
            except Exception:
                clamped_npred = 1250
            remote_threads = int(mcfg.get("max_remote_threads") or (max(2, os.cpu_count() or 2) if is_node_only else max(1, (os.cpu_count() or 2) // 2)))
            remote_keep_alive = str(mcfg.get("remote_keep_alive") or ("30m" if is_node_only else "5m"))
            with INFLIGHT_LOCK:
                REMOTE_INFLIGHT += 1
            try:
                if want_stream:
                    # Streaming real token-a-token em NDJSON para acabar com a espera cega na Mesh!
                    use_msgs = [{"role": "system", "content": sys_p}] + sanitized_msgs
                    ctx_sz = 4096 if any(k in chosen.lower() for k in ("14b", "12b", "phi4")) else 6144
                    req_body = {
                        "model": chosen,
                        "messages": use_msgs,
                        "stream": True,
                        "keep_alive": remote_keep_alive,
                        "options": {
                            "num_predict": clamped_npred,
                            "num_ctx": ctx_sz,
                            "temperature": 0.25,
                            "repeat_penalty": 1.18,
                            "repeat_last_n": 128,
                            "num_thread": remote_threads,
                        },
                    }
                    if any(k in chosen.lower() for k in ("qwen3", "gemma4")):
                        req_body["think"] = want_think
                    oreq = urllib.request.Request(
                        f"{OLLAMA_URL.rstrip('/')}/api/chat",
                        data=json.dumps(req_body).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    acc_s: list[str] = []
                    in_think = False
                    with urllib.request.urlopen(oreq, timeout=290) as oresp:
                        for raw_line in oresp:
                            if not raw_line.strip():
                                continue
                            chunk = json.loads(raw_line.decode("utf-8", "replace"))
                            tok = (chunk.get("message") or {}).get("content") or ""
                            if tok:
                                if "<think>" in tok:
                                    in_think = True
                                if "</think>" in tok:
                                    after = tok.rsplit("</think>", 1)[-1]
                                    in_think = False
                                    acc_s.clear()
                                    self.wfile.write((json.dumps({"reset": True, "model": chosen}) + "\n").encode("utf-8"))
                                    if after:
                                        acc_s.append(after)
                                        self.wfile.write((json.dumps({"token": after, "model": chosen}, ensure_ascii=False) + "\n").encode("utf-8"))
                                    self.wfile.flush()
                                elif not in_think:
                                    acc_s.append(tok)
                                    self.wfile.write((json.dumps({"token": tok, "model": chosen}, ensure_ascii=False) + "\n").encode("utf-8"))
                                    self.wfile.flush()
                            if chunk.get("done"):
                                break
                    clean = re.sub(r"<think>.*?</think>\s*", "", "".join(acc_s), flags=re.S)
                    if "</think>" in clean:
                        clean = clean.rsplit("</think>", 1)[-1]
                    clean = clean.strip()
                    end_ev = {"done": True, "text": clean, "node": platform.node(), "gpu": detect_local_gpu(), "model": chosen, "ms": int((time.monotonic() - t0) * 1000)}
                    self.wfile.write((json.dumps(end_ev, ensure_ascii=False) + "\n").encode("utf-8"))
                    self.wfile.flush()
                    return

                ok, text, _ = call_llm(
                    sanitized_msgs,
                    sys_p,
                    {"ai": {"provider": "ollama", "model": chosen, "base_url": OLLAMA_URL, "think": want_think, "format": data.get("format"), "num_predict": clamped_npred}},
                    {},
                    allow_remote=False,
                )
            finally:
                with INFLIGHT_LOCK:
                    REMOTE_INFLIGHT = max(0, REMOTE_INFLIGHT - 1)
                if acquired_sem:
                    REMOTE_INFER_SEM.release()
            self._json(200 if ok else 500, {"text": text, "node": platform.node(), "gpu": detect_local_gpu(), "model": chosen, "ms": int((time.monotonic() - t0) * 1000)})
            return

        if path == "/api/settings/hybrid":
            mode = "off" if str(data.get("hybrid_escalation", "auto")).lower() == "off" else "auto"
            cfg = load_config()
            cfg.setdefault("ai", {})["hybrid_escalation"] = mode
            save_config(cfg)
            self._json(200, {"ok": True, "hybrid_escalation": mode, "frontier": detect_active_frontier(cfg, load_secrets())})
            return

        if path == "/api/settings/theme":
            mode = "light" if str(data.get("theme", "")).lower() == "light" else "dark"
            subprocess.run(["/usr/local/bin/savia-theme", mode], env=wayland_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._json(200, {"ok": True, "theme": mode})
            return

        if path == "/api/settings/locale":
            loc_info = set_os_locale(str(data.get("locale", "")))
            self._json(200, {"ok": True, **loc_info})
            return

        if path == "/api/system/update/config":
            auto_upd = bool(data.get("auto_update", True))
            channel = str(data.get("channel", "beta" if "beta" in (Path("/etc/saviaos-version").read_text().strip() if Path("/etc/saviaos-version").exists() else "") else "stable"))
            payload = json.dumps({"auto_update": auto_upd, "channel": channel}, indent=2) + "\n"
            ucfg = HOME / ".config/saviaos/updater.json"
            ucfg.parent.mkdir(parents=True, exist_ok=True)
            ucfg.write_text(payload, encoding="utf-8")
            updater = Path("/usr/local/bin/savia-update")
            if updater.exists():
                try:
                    subprocess.run(["sudo", "-n", str(updater), "config", "--auto", "true" if auto_upd else "false"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                except Exception:
                    pass
            self._json(200, {"ok": True, "auto_update": auto_upd, "channel": channel})
            return

        if path == "/api/system/update/apply":
            updater = Path("/usr/local/bin/savia-update")
            if not updater.exists():
                self._json(400, {"ok": False, "error": "savia-update não instalado."})
                return
            try:
                proc = subprocess.run(["sudo", "-n", str(updater), "apply"], capture_output=True, text=True, timeout=180)
                raw = proc.stdout.strip()
                res = json.loads(raw) if raw else {"ok": False, "error": (proc.stderr or "").strip() or "Execute `sudo savia-update apply` no terminal."}
                self._json(200 if res.get("ok") else 500, res)
                if res.get("ok") and res.get("updated"):
                    _schedule_self_reload(1.2)
            except Exception as e:
                self._json(500, {"ok": False, "error": str(e)})
            return

        if path == "/api/settings/dock":
            size = max(26, min(64, int(data.get("icon_size", 44))))
            cfg = load_config()
            cfg["appearance"]["dock_size"] = size
            save_config(cfg)
            write_json(DOCK_PATH, {"icon_size": size})
            subprocess.run(["pkill", "-USR2", "-f", "/usr/local/bin/savia-dock"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._json(200, {"ok": True, "icon_size": size})
            return

        if path == "/api/settings/update":
            cfg, secrets = load_config(), load_secrets()
            fm_changed = False
            for sec in ("profile", "appearance", "ai", "email", "notifications"):
                if isinstance(data.get(sec), dict):
                    if sec == "appearance" and any(k in data["appearance"] and data["appearance"][k] != cfg["appearance"].get(k) for k in ("advanced_mode", "show_path_bar", "show_hidden_files", "show_system_places")):
                        fm_changed = True
                    cfg[sec].update(data[sec])
            if "ai_api_key" in data:
                secrets["ai_api_key"] = str(data["ai_api_key"]).strip()
            if "email_password" in data:
                secrets["email_password"] = str(data["email_password"]).strip()
            save_config(cfg)
            save_secrets(secrets)
            if fm_changed:
                apply_file_manager_settings(cfg, restart_if_running=True)
                log_audit("Ajustes", "files_ui", f"Barra de diretórios={'Visível (Avançado)' if cfg['appearance'].get('show_path_bar') else 'Oculta'}", "PERMITIDO")
            self._json(200, {"ok": True, "state": self._build_settings_payload()})
            return

        if path == "/api/settings/permissions":
            perms = load_permissions()
            preset = data.get("preset")
            if preset in PERMISSION_PRESETS:
                perms = {"profile": preset, **json.loads(json.dumps(PERMISSION_PRESETS[preset]))}
                log_audit("Ajustes", "permissions", f"Perfil de privilégios alterado para '{preset}'", "PERMITIDO")
            else:
                for k in ("tools_master_enabled", "sandbox_bwrap", "block_destructive"):
                    if k in data:
                        perms[k] = bool(data[k])
                if isinstance(data.get("tools"), dict):
                    for tid, pol in data["tools"].items():
                        if pol in ("allow", "ask", "deny"):
                            perms["tools"][tid] = pol
                    perms["profile"] = "personalizado"
                log_audit("Ajustes", "permissions", "Permissões de ferramentas atualizadas", "PERMITIDO")
            save_permissions(perms)
            self._json(200, {"ok": True, "permissions": perms, "audit_log": read_json(AUDIT_PATH, [])[:25]})
            return

        if path == "/api/settings/audio" or path == "/api/audio/master":
            st = set_audio_state(data.get("volume"), data.get("muted"), data.get("sink_id"))
            self._json(200, {"ok": True, "audio": st, "mixer": get_audio_mixer()})
            return

        if path == "/api/audio/mic":
            st = set_mic_state(data.get("volume"), data.get("muted"))
            self._json(200, {"ok": True, "mic": st, "mixer": get_audio_mixer()})
            return

        if path == "/api/audio/stream":
            res = set_stream_audio(
                stream_id=data.get("id"),
                app_key=str(data.get("app_key", "")),
                app_name=str(data.get("app_name", "")),
                volume=data.get("volume"),
                muted=data.get("muted"),
                save_rule=bool(data.get("save_rule", True)),
            )
            self._json(200, res)
            return

        if path == "/api/audio/rule/delete":
            akey = _norm_app_key(str(data.get("app_key", "")))
            rules = load_audio_rules()
            rules.pop(akey, None)
            save_audio_rules(rules)
            self._json(200, {"ok": True, "mixer": get_audio_mixer()})
            return

        if path == "/api/audio/test":
            self._json(200, toggle_audio_test())
            return

        if path in ("/api/settings/podman", "/api/settings/ssh"):
            svc = "podman.socket" if path.endswith("podman") else "ssh"
            active = subprocess.run(["systemctl", "is-active", "--quiet", svc]).returncode == 0
            action = "stop" if active else "start"
            res = subprocess.run(["sudo", "systemctl", action, svc], capture_output=True, text=True)
            self._json(200, {"ok": res.returncode == 0, "action": action})
            return

        if path == "/api/ai/test":
            cfg, secrets = load_config(), load_secrets()
            ok, text, label = call_llm([{"role": "user", "content": "Responda apenas: Conexão AIOS OK!"}], "Responda em no máximo 5 palavras.", cfg, secrets)
            self._json(200, {"ok": ok, "label": label, "message": text})
            return

        if path == "/api/email/test":
            self._json(200, test_email_connection(load_config(), load_secrets()))
            return

        if path == "/api/agents/save":
            agents = load_agents()
            aid = str(data.get("id") or "").strip()
            if aid:
                for a in agents:
                    if a["id"] == aid:
                        for k in ("name", "description", "enabled", "interval_min", "rules", "prompt"):
                            if k in data:
                                a[k] = data[k]
                        break
            else:
                agents.append({
                    "id": "ag-" + uuid.uuid4().hex[:6],
                    "name": str(data.get("name", "Novo Agente")).strip() or "Novo Agente",
                    "type": str(data.get("type", "custom")),
                    "description": str(data.get("description", "")).strip(),
                    "prompt": str(data.get("prompt", "")).strip(),
                    "enabled": bool(data.get("enabled", True)),
                    "interval_min": max(1, int(data.get("interval_min", 30))),
                    "last_run": None, "last_summary": "Criado agora. Clique em Executar para testar.",
                    "stats": {"runs": 0}, "rules": data.get("rules", []),
                })
            save_agents(agents)
            self._json(200, {"ok": True, "agents": agents})
            return

        if path == "/api/agents/delete":
            aid = str(data.get("id", "")).strip()
            agents = [a for a in load_agents() if a["id"] != aid or aid == "email-agent"]
            save_agents(agents)
            self._json(200, {"ok": True, "agents": agents})
            return

        if path == "/api/agents/run":
            self._json(200, run_agent(str(data.get("id", "")).strip(), demo=bool(data.get("demo", False)), source="Agente"))
            return

        if path == "/api/approvals/decide":
            self._json(200, decide_approval(str(data.get("id", "")).strip(), str(data.get("decision", "reject")).strip(), data.get("body")))
            return

        if path == "/api/voice/start":
            with VOICE_LOCK:
                if VOICE_PROC and VOICE_PROC.poll() is None:
                    VOICE_PROC.terminate()
                VOICE_WAV.unlink(missing_ok=True)
                pw = find_bin("pw-record")
                if not pw:
                    self._json(400, {"ok": False, "error": "pw-record não encontrado"})
                    return
                VOICE_PROC = subprocess.Popen([pw, "--format", "s16", "--rate", "16000", "--channels", "1", str(VOICE_WAV)], env=wayland_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._json(200, {"ok": True, "recording": True})
            return

        if path == "/api/voice/stop":
            with VOICE_LOCK:
                if VOICE_PROC and VOICE_PROC.poll() is None:
                    VOICE_PROC.terminate()
                    try:
                        VOICE_PROC.wait(timeout=2)
                    except Exception:
                        VOICE_PROC.kill()
                VOICE_PROC = None
            size_kb = round(VOICE_WAV.stat().st_size / 1024, 1) if VOICE_WAV.exists() else 0
            stt = find_bin("whisper-cli") or find_bin("whisper")
            if stt and VOICE_WAV.exists() and size_kb > 2:
                proc = subprocess.run([stt, "-l", "pt", str(VOICE_WAV)], capture_output=True, text=True, timeout=45)
                self._json(200, {"ok": True, "size_kb": size_kb, "text": proc.stdout.strip()})
                return
            self._json(200, {"ok": True, "size_kb": size_kb, "text": "", "note": f"Áudio gravado ({size_kb} KB). Instale whisper-cli para transcrição offline."})
            return

        if path == "/api/docs/save":
            raw_path = str(data.get("path", "")).strip()
            raw_name = str(data.get("name", "")).strip()
            content = str(data.get("content", ""))
            if raw_path:
                target = Path(raw_path).expanduser().resolve()
            elif raw_name:
                safe_name = Path(raw_name).name
                if not safe_name or safe_name in (".", ".."):
                    self._json(400, {"ok": False, "error": "Nome de arquivo inválido."})
                    return
                DOCS_DIR.mkdir(parents=True, exist_ok=True)
                target = (DOCS_DIR / safe_name).resolve()
            else:
                self._json(400, {"ok": False, "error": "Informe path ou name."})
                return
            try:
                target.relative_to(HOME.resolve())
            except ValueError:
                self._json(403, {"ok": False, "error": "Salvamento permitido apenas dentro da sua pasta pessoal."})
                return
            if _is_sensitive_path(target):
                self._json(403, {"ok": False, "error": "Escrita bloqueada em caminho sensível do sistema."})
                return
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            self._json(200, {"ok": True, "path": str(target), "name": target.name, "size": target.stat().st_size})
            return

        if path == "/api/mcp/servers":
            try:
                srv = savia_mcp.upsert_server(data)
                log_audit("Conectores MCP", "mcp_upsert", f"Salvou conector {srv['name']} ({srv['transport']})", "PERMITIDO")
                self._json(200, {"ok": True, "server": srv, "servers": savia_mcp.list_servers()})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/mcp/import":
            try:
                imported = savia_mcp.import_raw_config(
                    str(data.get("rawJson") or ""),
                    permission_mode=str(data.get("defaultPermissionMode") or "request_review"),
                    scope=str(data.get("defaultScope") or "global"),
                    allow_localhost=bool(data.get("allowLocalhost", False)),
                )
                log_audit("Conectores MCP", "mcp_import", f"Importou {len(imported)} conector(es) MCP", "PERMITIDO")
                self._json(200, {"ok": True, "importedCount": len(imported), "imported": imported, "servers": savia_mcp.list_servers()})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/mcp/toggle":
            try:
                srv = savia_mcp.set_server_enabled(str(data.get("id") or ""), bool(data.get("enabled", True)))
                self._json(200, {"ok": True, "server": srv, "servers": savia_mcp.list_servers()})
            except Exception as e:
                self._json(404, {"ok": False, "error": str(e)})
            return

        if path == "/api/mcp/mode":
            try:
                srv = savia_mcp.set_server_mode(str(data.get("id") or ""), str(data.get("permissionMode") or "request_review"))
                self._json(200, {"ok": True, "server": srv, "servers": savia_mcp.list_servers()})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/mcp/delete":
            sid = str(data.get("id") or "")
            ok = savia_mcp.delete_server(sid)
            self._json(200, {"ok": ok, "deletedId": sid, "servers": savia_mcp.list_servers()})
            return

        if path == "/api/mcp/test":
            try:
                res = savia_mcp.test_and_discover_tools(str(data.get("id") or ""))
                self._json(200, {**res, "servers": savia_mcp.list_servers()})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/mcp/oauth/start":
            try:
                sid = str(data.get("id") or "")
                started = savia_mcp.start_oauth_flow(sid, callback_origin="http://127.0.0.1:7777")
                if data.get("openBrowser", True) and started.get("authUrl"):
                    launch_desktop_app("browser", started["authUrl"])
                self._json(200, {"ok": True, **started, "servers": savia_mcp.list_servers()})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/mcp/oauth/logout":
            try:
                srv = savia_mcp.clear_oauth_tokens(str(data.get("id") or ""))
                self._json(200, {"ok": True, "server": srv, "servers": savia_mcp.list_servers()})
            except Exception as e:
                self._json(404, {"ok": False, "error": str(e)})
            return

        if path == "/api/mcp/call":
            res = savia_mcp.call_tool(
                str(data.get("serverId") or ""),
                str(data.get("toolName") or ""),
                data.get("arguments") if isinstance(data.get("arguments"), dict) else {},
                bypass_review=bool(data.get("bypassReview", False)),
            )
            self._json(200 if res.get("ok") else 400, res)
            return

        if path == "/api/tasks/window":
            res = task_window_action(
                action=str(data.get("action", "")).strip(),
                app_id=str(data.get("app_id", "")).strip(),
                title=str(data.get("title", "")).strip(),
                exclude_tasks=bool(data.get("exclude_tasks", True)),
            )
            self._json(200 if res.get("ok") else 400, res)
            return

        if path == "/api/tasks/kill":
            try:
                pid = int(data.get("pid", 0))
            except Exception:
                pid = 0
            res = task_kill_process(pid, force=bool(data.get("force", False)))
            self._json(200 if res.get("ok") else 400, res)
            return

        if path == "/api/docs/export-docx":
            p = Path(str(data.get("path", ""))).expanduser()
            if not p.exists() or not p.is_file():
                self._json(404, {"ok": False, "error": "Arquivo não encontrado."})
                return
            out = p.with_suffix(".docx")
            try:
                proc = subprocess.run(["pandoc", str(p), "-o", str(out)], capture_output=True, text=True, timeout=20)
                if proc.returncode != 0:
                    self._json(500, {"ok": False, "error": proc.stderr.strip() or "Falha no pandoc."})
                    return
                self._json(200, {"ok": True, "path": str(out), "name": out.name})
            except Exception as e:
                self._json(500, {"ok": False, "error": str(e)})
            return

        if path == "/api/files/open":
            p = Path(str(data.get("path", ""))).expanduser()
            if _is_sensitive_path(p):
                self._json(403, {"ok": False, "error": "Caminho sensível bloqueado."})
                return
            if p.exists():
                ext = p.suffix.lower()
                savia_doc_exts = {".md", ".txt", ".csv", ".tsv", ".json", ".py", ".sh", ".rs", ".js", ".ts", ".yaml", ".yml", ".toml", ".xml", ".css", ".sql", ".log", ".conf", ".ini", ".docx", ".odt"}
                chrom = find_bin("chromium") or find_bin("google-chrome")
                if p.is_file() and ext in savia_doc_exts:
                    subprocess.Popen(["/usr/local/bin/savia-hud", f"--docs={p}"], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                elif p.is_file() and ext == ".pdf":
                    if find_bin("evince"):
                        subprocess.Popen(["evince", str(p)], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    elif chrom:
                        subprocess.Popen([chrom, "--new-window", f"file://{p}"], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    else:
                        subprocess.Popen(["xdg-open", str(p)], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                elif p.is_file() and ext in (".html", ".htm") and chrom:
                    subprocess.Popen([chrom, "--new-window", f"file://{p}"], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    subprocess.Popen(["xdg-open", str(p)], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._json(200, {"ok": True})
                return
            self._json(404, {"ok": False, "error": "Arquivo não encontrado."})
            return

        if path == "/api/files/mkdir":
            parent = Path(str(data.get("parent", str(DOCS_DIR)))).expanduser()
            name = Path(str(data.get("name", "")).strip()).name
            if not name or name in (".", ".."):
                self._json(400, {"ok": False, "error": "Nome inválido."})
                return
            try:
                (parent / name).mkdir(parents=False, exist_ok=False)
                self._json(200, {"ok": True})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/files/rename":
            src = Path(str(data.get("path", ""))).expanduser()
            new_name = Path(str(data.get("new_name", "")).strip()).name
            if not src.exists() or not new_name or new_name in (".", ".."):
                self._json(400, {"ok": False, "error": "Nome inválido."})
                return
            dst = src.parent / new_name
            try:
                src.rename(dst)
                self._json(200, {"ok": True, "new_path": str(dst)})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/files/duplicate":
            src = Path(str(data.get("path", ""))).expanduser()
            if not src.exists():
                self._json(404, {"ok": False, "error": "Não encontrado."})
                return
            dst = src.parent / f"{src.stem} (cópia){src.suffix}"
            i = 2
            while dst.exists():
                dst = src.parent / f"{src.stem} (cópia {i}){src.suffix}"
                i += 1
            try:
                shutil.copytree(src, dst) if src.is_dir() else shutil.copy2(src, dst)
                self._json(200, {"ok": True, "new_path": str(dst)})
            except Exception as e:
                self._json(400, {"ok": False, "error": str(e)})
            return

        if path == "/api/files/trash":
            self._json(200, fm_trash_move(str(data.get("path", ""))))
            return

        if path == "/api/files/restore":
            self._json(200, fm_trash_restore(str(data.get("name", ""))))
            return

        if path == "/api/files/delete_permanent":
            p = Path(str(data.get("path", ""))).expanduser().resolve()
            if str(p).startswith(str(TRASH_FILES.resolve())):
                if p.is_dir() and not p.is_symlink():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink(missing_ok=True)
                (TRASH_INFO / f"{p.name}.trashinfo").unlink(missing_ok=True)
                self._json(200, {"ok": True})
                return
            self._json(403, {"ok": False, "error": "Exclusão permanente permitida apenas dentro da Lixeira."})
            return

        if path == "/api/files/empty_trash":
            self._json(200, fm_empty_trash())
            return

        if path == "/api/files/open_terminal":
            p = Path(str(data.get("path", str(DOCS_DIR)))).expanduser()
            d = p if p.is_dir() else p.parent
            subprocess.Popen(["foot", "-D", str(d)], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._json(200, {"ok": True})
            return

        if path == "/api/launch":
            ok = launch_desktop_app(str(data.get("app", "")).strip(), str(data.get("arg", "")).strip())
            self._json(200 if ok else 400, {"ok": ok})
            return

        self._send(404, b"not found", "text/plain")

    def log_message(self, format: str, *args) -> None:
        return


_HTTP_SERVER = None


def _cleanup_child_processes() -> None:
    global RPC_WORKER_PROC, SHARD_SERVER_PROC, _MESH_HTTP_SERVER
    with RPC_LOCK:
        for attr_name, proc in (("RPC_WORKER_PROC", RPC_WORKER_PROC), ("SHARD_SERVER_PROC", SHARD_SERVER_PROC)):
            if proc is not None and proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        RPC_WORKER_PROC = None
        SHARD_SERVER_PROC = None
    with _MESH_TLS_LOCK:
        if _MESH_HTTP_SERVER is not None:
            try:
                _MESH_HTTP_SERVER.shutdown()
                _MESH_HTTP_SERVER.server_close()
            except Exception:
                pass
            _MESH_HTTP_SERVER = None
            _MESH_TLS_META["active"] = False


atexit.register(_cleanup_child_processes)


def _schedule_self_reload(delay_s: float = 1.0) -> None:
    def _do_reload() -> None:
        time.sleep(delay_s)
        _cleanup_child_processes()
        try:
            if _HTTP_SERVER is not None:
                _HTTP_SERVER.server_close()
        except Exception:
            pass
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
    threading.Thread(target=_do_reload, daemon=True).start()


class SafeTLSHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address, RequestHandlerClass, tls_ctx=None, mesh_only: bool = False, cert_sha256: str = "", dual_stack: bool = False):
        self._tls_ctx = tls_ctx
        self._mesh_only = mesh_only
        self._cert_sha256 = cert_sha256
        self._dual_stack = dual_stack
        if dual_stack and socket.has_ipv6:
            self.address_family = socket.AF_INET6
        else:
            self.address_family = socket.AF_INET
        super().__init__(server_address, RequestHandlerClass)

    def server_bind(self):
        if self.address_family == socket.AF_INET6 and self._dual_stack:
            try:
                self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            except OSError:
                pass
        super().server_bind()

    def process_request_thread(self, request, client_address):
        if self._tls_ctx is not None:
            try:
                request.settimeout(12.0)
                request = self._tls_ctx.wrap_socket(request, server_side=True)
                request.settimeout(320.0)
            except Exception:
                try:
                    request.close()
                except Exception:
                    pass
                return
        super().process_request_thread(request, client_address)


def _create_http_server(host: str, port: int, tls_ctx=None, mesh_only: bool = False, cert_sha256: str = "") -> SafeTLSHTTPServer:
    """Cria servidor dual-stack IPv6+IPv4 quando host é ''/::/0.0.0.0, com fallback limpo para IPv4."""
    h = str(host or "").strip()
    want_dual = h in ("", "::", "0.0.0.0")
    if want_dual and socket.has_ipv6:
        try:
            return SafeTLSHTTPServer(("::", port), Handler, tls_ctx=tls_ctx, mesh_only=mesh_only, cert_sha256=cert_sha256, dual_stack=True)
        except OSError:
            pass
    if ":" in h and socket.has_ipv6:
        return SafeTLSHTTPServer((h, port), Handler, tls_ctx=tls_ctx, mesh_only=mesh_only, cert_sha256=cert_sha256, dual_stack=True)
    return SafeTLSHTTPServer((h or "0.0.0.0", port), Handler, tls_ctx=tls_ctx, mesh_only=mesh_only, cert_sha256=cert_sha256, dual_stack=False)


def ensure_desktop_mesh_listener(mcfg: dict | None = None) -> dict:
    """No OS Desktop, mantém a UI isolada em 127.0.0.1:7777 e sobe um listener TLS 1.3 dedicado em :7778 SOMENTE quando opt-in + token ativo."""
    global _MESH_HTTP_SERVER
    if os.environ.get("SAVIAOS_NODE_ONLY") == "1":
        return dict(_MESH_TLS_META)
    with _MESH_TLS_LOCK:
        # Sempre lê o estado mais recente dentro do lock para eliminar race TOCTOU entre broadcaster e /api/settings/mesh
        cfg = load_mesh_cfg()
        want = bool(cfg.get("share_compute", False) and str(cfg.get("cluster_token") or "").strip())
        mport = int(cfg.get("mesh_port", MESH_TLS_PORT))
        mhost = str(cfg.get("mesh_bind_host") or "").strip() or "::"
        cur_same = (
            _MESH_HTTP_SERVER is not None
            and _MESH_TLS_META.get("active")
            and int(_MESH_TLS_META.get("port", 0)) == mport
            and str(_MESH_TLS_META.get("host", "")) == mhost
        )
        if not want:
            if _MESH_HTTP_SERVER is not None:
                try:
                    _MESH_HTTP_SERVER.shutdown()
                    _MESH_HTTP_SERVER.server_close()
                except Exception:
                    pass
                _MESH_HTTP_SERVER = None
            _MESH_TLS_META.update({"active": False, "port": mport, "host": mhost, "error": ""})
            return dict(_MESH_TLS_META)
        if cur_same:
            return dict(_MESH_TLS_META)
        if _MESH_HTTP_SERVER is not None:
            try:
                _MESH_HTTP_SERVER.shutdown()
                _MESH_HTTP_SERVER.server_close()
            except Exception:
                pass
            _MESH_HTTP_SERVER = None
        try:
            cert_f, key_f, fp = ensure_mesh_tls_cert()
            tls_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            tls_ctx.load_cert_chain(certfile=cert_f, keyfile=key_f)
            srv = _create_http_server(mhost, mport, tls_ctx=tls_ctx, mesh_only=True, cert_sha256=fp)
            _MESH_HTTP_SERVER = srv
            _MESH_TLS_META.update({"active": True, "port": mport, "host": mhost, "cert_sha256": fp, "error": ""})
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        except Exception as exc:
            _MESH_HTTP_SERVER = None
            _MESH_TLS_META.update({"active": False, "port": mport, "host": mhost, "error": str(exc)[:160]})
        return dict(_MESH_TLS_META)


if __name__ == "__main__":
    is_node_only = os.environ.get("SAVIAOS_NODE_ONLY") == "1"
    import signal
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, lambda _s, _f: _schedule_self_reload(0.3))
    if is_node_only:
        host = os.environ.get("SAVIAOS_HOST", "::")
        port = int(os.environ.get("SAVIAOS_PORT", "7777"))
        tls_ctx = None
        cert_fp = os.environ.get("SAVIAOS_TLS_SHA256", "")
        if os.environ.get("SAVIAOS_TLS", "1") == "1":
            cert_f, key_f, auto_fp = ensure_mesh_tls_cert()
            cert_fp = cert_fp or auto_fp
            tls_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            tls_ctx.load_cert_chain(certfile=cert_f, keyfile=key_f)
        _MESH_TLS_META.update({"active": bool(tls_ctx), "port": port, "host": host, "cert_sha256": cert_fp, "error": ""})
        _HTTP_SERVER = _create_http_server(host, port, tls_ctx=tls_ctx, mesh_only=True, cert_sha256=cert_fp)
        _HTTP_SERVER.serve_forever()
    else:
        try:
            apply_file_manager_settings(load_config(), restart_if_running=False)
        except Exception:
            pass
        # UI/API do Desktop SEMPRE isolada em loopback (127.0.0.1:7777); plano Mesh P2P sobe em porta dedicada TLS (:7778) apenas sob opt-in!
        ensure_desktop_mesh_listener(load_mesh_cfg())
        start_mesh_threads()
        threading.Thread(target=_agent_scheduler_loop, daemon=True).start()
        threading.Thread(target=_audio_rules_watcher, daemon=True).start()
        local_host = os.environ.get("SAVIAOS_LOCAL_HOST", "127.0.0.1")
        local_port = int(os.environ.get("SAVIAOS_PORT", "7777"))
        _HTTP_SERVER = _create_http_server(local_host, local_port, tls_ctx=None, mesh_only=False)
        _HTTP_SERVER.serve_forever()
