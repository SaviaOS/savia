#!/usr/bin/env python3
"""SaviaOS v0.2 Local Bridge + SaviaOS Mesh + Agentes & Privilégios (porta 7777):
- Chat conversacional real (Ollama local qwen2.5:1.5b + SaviaOS Mesh P2P + APIs Gemini/OpenAI/Claude/OpenRouter + CLIs nativos)
- Ferramentas ao vivo sob controle de Privilégios (cotação dólar/euro/btc, clima, web/Wikipedia, arquivos, documentos, apps, terminal)
- Central de Agentes & Automações em background (Agente de E-mail IMAP/SMTP por temas + Resumo Diário + Organizador + personalizados)
- Fila de Aprovações + Registro de Auditoria + Execuções em segundo plano (compatível com savia-topbar)
- Ajustes estilo macOS (Privilégios & Ferramentas, Modo Avançado de diretórios no PCManFM oculto por padrão, Som PipeWire, Dock, Mesh, VPN, Contas)."""
import ast
import configparser
import csv
import email
import hashlib
import imaplib
import io
import json
import math
import mimetypes
import operator
import os
import platform
import re
import shutil
import smtplib
import socket
import ssl
import struct
import subprocess
import threading
import time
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

WEB_ROOT = os.environ.get("SAVIAOS_WEB_ROOT", "/usr/local/share/saviaos")
SAVIAOS_BIN = os.environ.get("SAVIAOS_BIN", "/usr/local/bin/saviaos")
OLLAMA_URL = os.environ.get("SAVIAOS_OLLAMA_URL", "http://127.0.0.1:11434")
DEFAULT_LOCAL_MODEL = os.environ.get("SAVIAOS_MODEL", "qwen2.5:1.5b")
MESH_UDP_PORT = 7789
LLAMA_RPC_PORT = int(os.environ.get("SAVIA_RPC_PORT", "50052"))
LLAMA_SHARD_PORT = int(os.environ.get("SAVIA_SHARD_PORT", "11439"))
LAN_SHARD_DEFAULT_RTT_MS = 2.5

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
RUNS_PATH = STATE_DIR / "runs.json"
VOICE_WAV = Path("/tmp/saviaos-voice.wav")

STATE_LOCK = threading.RLock()
PEERS_LOCK = threading.Lock()
VOICE_LOCK = threading.Lock()
RPC_LOCK = threading.Lock()
VOICE_PROC: subprocess.Popen | None = None
RPC_WORKER_PROC: subprocess.Popen | None = None
SHARD_SERVER_PROC: subprocess.Popen | None = None
SHARD_SERVER_KEY: tuple | None = None
MESH_PEERS: dict[str, dict] = {}
NODE_ID = f"{platform.node()}-{uuid.getnode() & 0xffff:04x}"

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
    base = {
        "share_compute": True,
        "model": DEFAULT_LOCAL_MODEL,
        "manual_peers": [],
        "cluster_token": "",
        "prefer_remote": False,
        "routing_mode": "hybrid",
        "lan_shard_max_rtt_ms": LAN_SHARD_DEFAULT_RTT_MS,
        "rpc_port": LLAMA_RPC_PORT,
        "rpc_worker_enabled": True,
    }
    cur = read_json(MESH_CFG_PATH, {})
    if isinstance(cur, dict):
        base.update(cur)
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
    return base


def save_mesh_cfg(cfg: dict) -> None:
    write_json(MESH_CFG_PATH, cfg)


def load_runs() -> list:
    data = read_json(RUNS_PATH, [])
    return data if isinstance(data, list) else []


def save_runs(runs: list) -> None:
    write_json(RUNS_PATH, runs[:40])


def active_run_count() -> int:
    return sum(1 for r in load_runs() if r.get("status") == "running")


def default_config() -> dict:
    return {
        "profile": {"name": "Andre Orozco", "subtitle": "Conta Local · SaviaOS 0.2", "role": "Administrador Local"},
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
                "Você é o assistente pessoal nativo do SaviaOS. Responda sempre em português brasileiro de forma "
                "natural, clara, concisa e útil como um chat normal. Quando receber dados ao vivo ou contexto "
                "de ferramentas/agentes, utilize-os com precisão."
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
            "cli": ["foot", "-T", "SaviaOS CLI", "-e", SAVIAOS_BIN],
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
AUDIO_TEST_WAV = Path("/tmp/saviaos-audio-test.wav")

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
    "pw-play": "Teste de Som (SaviaOS)",
    "pw-cat": "Teste de Som (SaviaOS)",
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
                if media.startswith("/tmp/saviaos-audio-test"):
                    media = "Som de teste do SaviaOS (8s)"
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


# -------------------- HTTP Helpers & Live Tools --------------------

def http_json(url: str, method: str = "GET", headers: dict = None, payload: dict = None, timeout: int = 12):
    hdrs = {"User-Agent": "SaviaOS/0.2 (+https://saviaos.local)"}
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


def ollama_structured_json(prompt: str, schema: dict, system: str, cfg: dict) -> dict | None:
    """Usa saída estruturada forçada (JSON Schema / GBNF) nativa do Ollama — 0% erro de formato."""
    ol = detect_active_ollama(cfg)
    if not ol:
        return None
    base, model = ol
    try:
        res = http_json(
            f"{base.rstrip('/')}/api/chat",
            method="POST",
            payload={
                "model": model,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                "format": schema,
                "stream": False,
                "options": {"temperature": 0.0, "num_predict": 360},
            },
            timeout=30,
        )
        raw = (res.get("message") or {}).get("content") or ""
        return json.loads(raw)
    except Exception:
        return None


def _run_python_in_bwrap(code: str) -> tuple[bool, str]:
    """Executa cálculo Python isolado em sandbox Bubblewrap (sem rede, sem escrita no disco, timeout 4s)."""
    bwrap = find_bin("bwrap")
    if bwrap:
        cmd = [
            bwrap, "--unshare-net", "--unshare-ipc", "--die-with-parent",
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/bin", "/bin",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
            "python3", "-I", "-c", code,
        ]
        if os.path.exists("/lib64"):
            cmd[4:4] = ["--ro-bind", "/lib64", "/lib64"]
    else:
        cmd = ["python3", "-I", "-c", code]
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


def run_verified_python_calc(user_prompt: str, cfg: dict) -> dict | None:
    """Harness Generate -> Execute (bwrap) -> Auto-Fix: cálculos exatos verificados por Python."""
    schema = {
        "type": "object",
        "properties": {"code": {"type": "string"}},
        "required": ["code"],
    }
    sys_msg = (
        "Gere APENAS um script Python curto (3 a 8 linhas, só stdlib math) para resolver exatamente o cálculo pedido "
        "e use print() com o resultado final em português.\n"
        "Exemplo para 'juros compostos de 1000 a 1% por 12 meses':\n"
        "{\"code\": \"p=1000; r=0.01; n=12; total=p*(1+r)**n; print(f'Total: R$ {total:,.2f} | Juros: R$ {total-p:,.2f}')\"}"
    )
    last_err = ""
    code = ""
    for attempt in range(2):
        ask = user_prompt if attempt == 0 else f"Pedido: {user_prompt}\n\nSeu código anterior deu erro:\n{last_err}\n\nCódigo anterior:\n{code}\n\nCorrija o código Python."
        js = ollama_structured_json(ask, schema, sys_msg, cfg)
        if not js or not js.get("code"):
            return None
        code = str(js["code"]).strip()
        ok, out = _run_python_in_bwrap(code)
        if ok:
            return {
                "kind": "code",
                "title": f"Cálculo verificado em Python (sandbox · {attempt + 1}x)",
                "text": f"{out}\n\n# Código verificado:\n{code}",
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
    return ollama_structured_json(user_prompt, schema, sys_msg, cfg)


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


# -------------------- Ollama + SaviaOS Mesh + Cloud LLM Providers --------------------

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


def detect_rpc_runtime(mcfg: dict | None = None) -> dict:
    cfg = mcfg if mcfg is not None else load_mesh_cfg()
    rpc_bin = find_bin("rpc-server")
    srv_bin = find_bin("llama-server")
    port = int(cfg.get("rpc_port", LLAMA_RPC_PORT))
    running = _tcp_port_open("127.0.0.1", port, timeout=0.18)
    return {
        "rpc_server_bin": rpc_bin or "",
        "llama_server_bin": srv_bin or "",
        "rpc_installed": bool(rpc_bin),
        "llama_server_installed": bool(srv_bin),
        "rpc_port": port,
        "rpc_running": running,
    }


def ensure_rpc_worker(mcfg: dict | None = None) -> bool:
    global RPC_WORKER_PROC
    cfg = mcfg if mcfg is not None else load_mesh_cfg()
    want = bool(cfg.get("share_compute", True) and cfg.get("rpc_worker_enabled", True))
    port = int(cfg.get("rpc_port", LLAMA_RPC_PORT))
    rpc_bin = find_bin("rpc-server")
    with RPC_LOCK:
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
            return False
        if _tcp_port_open("127.0.0.1", port, timeout=0.18):
            return True
        if RPC_WORKER_PROC is not None and RPC_WORKER_PROC.poll() is None:
            return True
        try:
            RPC_WORKER_PROC = subprocess.Popen(
                [rpc_bin, "-H", "0.0.0.0", "-p", str(port)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
            return True
        except Exception:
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
    return {"schema": "saviaos.catalog.v1", "models": []}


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
        "models": enriched,
    }


def start_p2p_model_download(model_id: str) -> dict:
    cat = load_catalog()
    entry = next((m for m in cat.get("models", []) if m.get("id") == model_id), None)
    if not entry:
        return {"ok": False, "error": "Modelo não encontrado no catálogo."}
    src = (entry.get("magnet") or entry.get("webseed") or "").strip()
    aria = find_bin("aria2c")
    if not src or not aria:
        if not find_bin("ollama"):
            return {"ok": False, "error": "aria2c/ollama indisponível."}
        P2P_JOBS[model_id] = {"status": "downloading", "pct": 5, "speed": "ollama", "mode": "ollama", "error": ""}
        def _pull():
            try:
                proc = subprocess.Popen(["ollama", "pull", model_id], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
                for line in proc.stdout:
                    m_pct = re.search(r"(\d{1,3})%", line)
                    if m_pct:
                        P2P_JOBS[model_id]["pct"] = int(m_pct.group(1))
                rc = proc.wait()
                P2P_JOBS[model_id].update({"status": "done" if rc == 0 else "error", "pct": 100 if rc == 0 else P2P_JOBS[model_id]["pct"]})
            except Exception as exc:
                P2P_JOBS[model_id].update({"status": "error", "error": str(exc)})
        threading.Thread(target=_pull, daemon=True).start()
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
        for k in [k for k, v in MESH_PEERS.items() if now - v.get("seen", 0) > 22]:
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
        rpc_endpoints = [f"{p['ip']}:{int(p['rpc_port'])}" for p in lan_rpc_peers[:4]]
        avg_rtt = round(sum(float(p.get("rtt_ms", 1.0)) for p in lan_rpc_peers) / len(lan_rpc_peers), 1)
        reason = (
            f"Fatiamento automático de camadas em {1 + len(rpc_endpoints)} nós LAN "
            f"(RTT médio {avg_rtt}ms ≤ {lan_max:g}ms · pool {pool_ram_mb / 1024:.1f} GB)"
        )
    else:
        best = pick_best_peer(chat_id=chat_id, prefer_remote_gpu=True) if cfg.get("share_compute", True) else None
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


def pick_best_peer(chat_id: str = "", prefer_remote_gpu: bool = True) -> dict | None:
    peers = mesh_online_peers()
    if not peers:
        return None
    local_gpu = detect_local_gpu()
    local_models = ollama_models()
    local_size = _model_param_billions(local_models[0]) if local_models else 0.0
    mcfg = load_mesh_cfg()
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
    # 2. Nó remoto livre com modelo maior (ex: VPS com 8B ajudando VM 1.5B) ou prefer_remote ativo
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
        "id": "saviaos-mesh", "name": "SaviaOS Padrão (Ollama + Mesh)",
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
    for url in (OLLAMA_URL, "http://10.0.2.2:11434"):
        if url not in candidates:
            candidates.append(url)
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
        return {"provider": "mesh", "model": peers[0].get("model", DEFAULT_LOCAL_MODEL), "ready": True, "label": f"SaviaOS Mesh ({len(peers)} nó)", "ollama_detected": False, "mesh_nodes": len(peers)}
    return {"provider": "builtin", "model": "tools", "ready": False, "label": "Modo Ferramentas", "ollama_detected": False, "mesh_nodes": 0}


def call_llm(messages: list, system_prompt: str, cfg: dict, secrets: dict, chat_id: str = "", allow_remote: bool = True) -> tuple[bool, str, str]:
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
            hybrid_plan = decide_hybrid_mesh_plan(model_name=model, chat_id=chat_id, mcfg=mcfg) if allow_remote else None
            # 1. Bloco LAN (<2.5ms): fatiamento automático de camadas via llama.cpp RPC quando o modelo exige pool de RAM
            if hybrid_plan and hybrid_plan.get("strategy") == "lan_layer_shard":
                ok_sh, txt_sh, lbl_sh = call_lan_sharded_llama(hybrid_plan, messages, system_prompt, chat_id=chat_id)
                if ok_sh and txt_sh:
                    return True, txt_sh, lbl_sh
            # 2. Bloco Regional/WAN (ou modelo cabe inteiro): roteamento por prompt/agente
            peer = (
                hybrid_plan.get("selected_peer")
                if (hybrid_plan and hybrid_plan.get("selected_peer") is not None)
                else (pick_best_peer(chat_id=chat_id, prefer_remote_gpu=True) if (allow_remote and (provider == "mesh" or mcfg.get("share_compute", True))) else None)
            )
            if peer is not None:
                pnid = peer.get("node_id", "")
                with INFLIGHT_LOCK:
                    PEER_INFLIGHT[pnid] = PEER_INFLIGHT.get(pnid, 0) + 1
                try:
                    t0 = time.monotonic()
                    req_msgs = [{"role": "assistant" if m["role"] == "assistant" else "user", "content": m["content"]} for m in messages[-10:]]
                    d = http_json(
                        f"http://{peer['ip']}:{peer.get('port', 7777)}/mesh/infer",
                        method="POST",
                        payload={
                            "messages": req_msgs,
                            "system": system_prompt,
                            "prompt": req_msgs[-1]["content"] if req_msgs else "",
                            "token": mcfg.get("cluster_token", ""),
                            "think": bool(cfg.get("ai", {}).get("think", False)),
                        },
                        timeout=240,
                    )
                    if d.get("text"):
                        tag = "GPU" if peer.get("gpu", {}).get("has_gpu") else "CPU"
                        rmod = d.get("model") or peer.get("model") or ""
                        mod_part = f" · {rmod}" if rmod else ""
                        return True, d["text"], f"Mesh · {peer.get('hostname', peer['ip'])}{mod_part} ({tag} · {peer.get('rtt_ms', '?')}ms · prompt)"
                except Exception:
                    pass
                finally:
                    with INFLIGHT_LOCK:
                        PEER_INFLIGHT[pnid] = max(0, PEER_INFLIGHT.get(pnid, 1) - 1)
                    with PEERS_LOCK:
                        if pnid in MESH_PEERS:
                            MESH_PEERS[pnid]["busy"] = 0

            if provider == "ollama":
                base = st.get("base_url") or OLLAMA_URL
                msgs = [{"role": "system", "content": system_prompt}] + [{"role": "assistant" if m["role"] == "assistant" else "user", "content": m["content"]} for m in messages[-10:]]
                req_body = {"model": model, "messages": msgs, "stream": True, "options": {"num_predict": 1000, "num_ctx": 6144, "temperature": 0.3}}
                if "qwen3" in model.lower():
                    req_body["think"] = bool(cfg.get("ai", {}).get("think", False))
                payload = json.dumps(req_body).encode("utf-8")
                req = urllib.request.Request(f"{base.rstrip('/')}/api/chat", data=payload, headers={"Content-Type": "application/json"}, method="POST")
                acc = []
                if chat_id:
                    STREAM_STATE[chat_id] = {"text": "", "label": st["label"]}
                try:
                    with urllib.request.urlopen(req, timeout=250) as resp:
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
                clean = re.sub(r"<think>.*?</think>\s*", "", "".join(acc), flags=re.S).strip()
                return True, clean, st["label"]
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


def _parse_peer_addr(raw: str) -> tuple[str, int]:
    raw = str(raw).strip()
    if ":" in raw and raw.count(":") == 1:
        h, p = raw.rsplit(":", 1)
        if p.isdigit():
            return h.strip(), int(p)
    return raw, 7777


def _probe_peer_rtt(ip: str, port: int = 7777) -> dict | None:
    t0 = time.monotonic()
    try:
        info = http_json(f"http://{ip}:{port}/mesh/ping", timeout=1.5)
        rtt = round((time.monotonic() - t0) * 1000.0, 1)
        if info.get("node_id") != NODE_ID and info.get("share_compute"):
            mcfg = load_mesh_cfg()
            lan_max = float(mcfg.get("lan_shard_max_rtt_ms", LAN_SHARD_DEFAULT_RTT_MS))
            info["ip"] = ip
            info["port"] = port
            info["rtt_ms"] = rtt
            info["block"] = rtt_block_name(rtt, lan_max)
            info["lan_eligible"] = bool(rtt <= lan_max)
            if info.get("rpc_ready") and info.get("rpc_port") and rtt <= lan_max:
                info["rpc_ready"] = _tcp_port_open(ip, int(info["rpc_port"]), timeout=0.25)
            info["seen"] = time.time()
            return info
    except Exception:
        pass
    return None


def start_mesh_threads() -> None:
    def broadcaster():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        while True:
            try:
                mcfg = load_mesh_cfg()
                ensure_rpc_worker(mcfg)
                models = ollama_models()
                gpu = detect_local_gpu()
                ram = detect_local_ram_mb()
                rpc_rt = detect_rpc_runtime(mcfg)
                if mcfg.get("share_compute", True) and models:
                    msg = json.dumps({
                        "node_id": NODE_ID, "hostname": platform.node(), "port": 7777,
                        "model": models[0], "cpus": os.cpu_count() or 1,
                        "gpu": gpu, "ram_total_mb": ram["total_mb"], "ram_avail_mb": ram["avail_mb"],
                        "rpc_port": rpc_rt["rpc_port"], "rpc_ready": rpc_rt["rpc_running"],
                        "busy": active_run_count(),
                    }).encode("utf-8")
                    sock.sendto(msg, ("255.255.255.255", MESH_UDP_PORT))
                # Mede RTT real para peers conhecidos + peers manuais (LAN / WireGuard / IPv6 / host:port)
                targets_to_probe = set()
                for raw_p in mcfg.get("manual_peers", []):
                    if str(raw_p).strip():
                        targets_to_probe.add(_parse_peer_addr(raw_p))
                with PEERS_LOCK:
                    for v in MESH_PEERS.values():
                        if v.get("ip"):
                            targets_to_probe.add((v["ip"], int(v.get("port", 7777))))
                for ip, port in targets_to_probe:
                    probed = _probe_peer_rtt(ip, port)
                    if probed:
                        with PEERS_LOCK:
                            MESH_PEERS[probed["node_id"]] = probed
            except Exception:
                pass
            time.sleep(6)

    def listener():
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("", MESH_UDP_PORT))
            while True:
                data, addr = sock.recvfrom(2048)
                try:
                    info = json.loads(data.decode("utf-8"))
                    nid = info.get("node_id")
                    if nid and nid != NODE_ID:
                        probed = _probe_peer_rtt(addr[0], int(info.get("port", 7777)))
                        if probed:
                            with PEERS_LOCK:
                                MESH_PEERS[nid] = probed
                        else:
                            info["ip"], info["seen"], info["rtt_ms"], info["block"] = addr[0], time.time(), 15.0, "local (<20ms)"
                            with PEERS_LOCK:
                                MESH_PEERS[nid] = info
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
    {"id": "demo-2", "from": "Rafael Mendes <rafael@nexalog.io>", "subject": "Podemos marcar uma reunião rápida amanhã?", "date": "Hoje, 13:45", "body": "Oi Andre, tudo bem? Queria alinhar os próximos passos da integração. Você tem algum horário disponível para uma call amanhã?", "demo": True},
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
        md_body = f"# {title}\n\n_Gerado pelo SaviaOS em {datetime.now().strftime('%d/%m/%Y %H:%M')}_\n\n## Pedido\n\n{prompt}\n"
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


def handle_chat_message(msg: str, chat_id: str = "", engine: str = "", skip_user_append: bool = False) -> dict:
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
                "engine": engine or "saviaos-mesh",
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

    def finish(resp: dict) -> dict:
        resp["chat_id"] = conv["id"]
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
                return finish({"kind": "blocked", "title": "Bloqueado pela Segurança do SaviaOS", "text": "Detectei um padrão potencialmente destrutivo nesse comando e bloqueei a execução na sandbox Linux."})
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
            return finish(execute_os_action("window_action", "close:org.saviaos.files", source="Chat"))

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

    # 10. Listar arquivos
    if any(w in low for w in ("meus arquivos", "lista arquivos", "listar arquivos", "meus documentos")):
        if check_tool_policy("files_read") == "deny":
            return finish(_blocked_reply("files_read"))
        log_audit("Chat", "files_read", "Listou ~/Documentos", "PERMITIDO")
        return finish({"kind": "files", "title": "Seus Documentos", "text": "Aqui estão os arquivos mais recentes em **Documentos**:", "items": list_docs()})

    # 11. Cálculo matemático rápido
    math_cand = re.sub(r"^(quanto\s+[eé]|calcula|calcule)\s+", "", low).replace(",", ".").replace("x", "*").strip(" ?")
    if re.fullmatch(r"[0-9.\s+\-*/()%]+", math_cand) and any(op in math_cand for op in "+-*/%"):
        try:
            expr = re.sub(r"(\d+(?:\.\d+)?)%\s*(?:de)?\s*(\d+(?:\.\d+)?)", r"(\1/100)*\2", math_cand)
            val = safe_eval_math(expr)
            return finish({"kind": "chat", "title": "Cálculo", "text": f"O resultado é **{f'{val:,.4f}'.rstrip('0').rstrip('.')}**."})
        except Exception:
            pass

    # 12. Harness de Acertividade: Structured JSON Router + Cálculo Python Verificado (bwrap) + Grounding Factual Web + Streaming
    ai_st = get_ai_status(cfg, secrets)
    if ai_st["ready"]:
        has_calc_kw = any(w in low for w in ("juros", "composto", "parcela", "financiamento", "porcentagem", "percentual", "cobertura", "dividindo", "calcula", "calcule", "rende", "rendimento", "equa", "desvio padr", "média", "media ", "converte ", "converter "))
        has_digits = bool(re.search(r"\d", low))
        has_os_cue = any(w in low for w in ("pasta", "arquivo", "download", "document", "lixeira", "terminal", "console", "navegador", "chrome", "ajuste", "configuraç", "artcraft", "abrir", "abre ", "acessa", "site ", "url", "http", ".com", ".dev", ".br", ".org", "olhada", "ver meus"))
        route_info = None
        if has_calc_kw and has_digits and len(msg) <= 320:
            route_info = {"route": "python_calc", "arg": ""}
        elif ai_st["provider"] == "ollama" and has_os_cue and len(msg) <= 180:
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
                calc_res = run_verified_python_calc(msg, cfg)
                if calc_res:
                    log_audit("Chat", "python_verify", msg[:60], "VERIFICADO")
                    return finish(calc_res)

        web_ctx = ""
        is_factual = len(msg) <= 160 and (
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
        allow_exec_tags = len(msg) <= 160
        sys_prompt = ((OS_EXECUTIVE_PROMPT + "\n\n") if allow_exec_tags else "") + cfg["ai"]["system_prompt"] + web_ctx
        ok, text, label = call_llm(conv["messages"], sys_prompt, cfg, secrets, chat_id=conv["id"])
        if ok and text:
            m_act = re.search(r"\[\s*A[ÇC][ÃA]O\s*:\s*([a-z_]+)\s*\|\s*([^\]]+)\]", text, re.I) if allow_exec_tags else None
            if m_act:
                act_res = execute_os_action(m_act.group(1), m_act.group(2), source=f"IA ({label})")
                rest = re.sub(r"\[\s*A[ÇC][ÃA]O\s*:[^\]]+\]", "", text, flags=re.I).strip()
                if rest and act_res.get("kind") == "action":
                    act_res["text"] = f"{act_res['text']}\n\n{rest}"
                return finish(act_res)
            return finish({"kind": "chat", "title": f"{label} · verificado" if web_ctx else label, "text": text})
        return finish({"kind": "chat", "title": "Erro no provedor de IA", "text": f"Não consegui resposta de **{label}** ({text}).", "action": {"label": "Abrir SaviaOS Intelligence", "open_settings": "ai"}})

    return finish({
        "kind": "chat", "title": "SaviaOS",
        "text": "Conecte um provedor de IA ou inicie o Ollama local em **Ajustes → SaviaOS Intelligence** para conversas livres completas.",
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
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux aarch64) SaviaOS/0.2"})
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
Você é o assistente executivo nativo do sistema operacional SaviaOS (Linux).
Você PODE e DEVE executar ações reais no sistema do usuário usando tags de ação.
NUNCA diga "não tenho capacidade de abrir sites, pastas, programas ou acessar a internet".

Quando o usuário pedir para FAZER algo no computador, responda começando com UMA linha de ação exata neste formato:
[AÇÃO: open_url | https://site.com]
[AÇÃO: search_browser | termo para buscar no google]
[AÇÃO: fetch_site | https://site.com]
[AÇÃO: open_folder | documentos]  (opções: documentos, downloads, home, trash, recent)
[AÇÃO: open_app | browser]  (opções: browser, terminal, files, artcraft, settings, settings:privacy, settings:ai, settings:accounts)
[AÇÃO: create_folder | Nome da Pasta]
[AÇÃO: set_volume | 70]  (ou: up, down, mute, unmute)
[AÇÃO: set_dock | 44]  (ou: bigger, smaller)
[AÇÃO: screenshot | tela]
[AÇÃO: window_action | minimize_all]  (ou: close:chromium, close:foot, close:org.saviaos.files)
[AÇÃO: run_agent | email-agent]

Se for apenas conversa normal ou pergunta de conhecimento, responda direto em português brasileiro claro e conciso sem tag [AÇÃO:].
""".strip()


def execute_os_action(action: str, arg: str, source: str = "Chat") -> dict:
    """Executor central de ações reais do OS — sempre respeitando Privacidade e Segurança!"""
    act = action.strip().lower()
    arg = arg.strip()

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
            ok, llm_s, _ = call_llm(
                [{"role": "user", "content": f"Resuma em português em 3 tópicos objetivos o conteúdo deste site ({res['title']} - {res['url']}):\n\n{res['text'][:1600]}"}],
                "Você resume sites em português brasileiro de forma clara e direta.",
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
        return {"kind": "action", "title": "Arquivos aberto", "text": f"Abri **{labels.get(loc, loc)}** no SaviaOS Arquivos."}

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

    return {"kind": "chat", "title": "SaviaOS", "text": f"Ação `{act}` não reconhecida."}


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
        "distro_channel": "saviaos-stable",
        "models": [
            {"id": "qwen3:8b", "name": "Qwen 3 8B", "family": "Qwen", "size_gb": 5.2, "min_ram_gb": 8, "tags": ["Melhor Geral", "Agentes"], "desc": "Raciocínio avançado e agentes (8–16 GB RAM ou SaviaOS Mesh)."},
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
        "distro_channel": raw.get("distro_channel", "saviaos-stable"),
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
        "enabled": True,
        "seed_public": False,
        "cache_limit_mb": 512,
        "bootstrap_mirrors": ["github.com/saviaos-os/knowledge-index", "LAN/WireGuard UDP:7789"],
    })
    packages_path = P2P_DIR / "index.json"
    pkgs = read_json(packages_path, None)
    if not isinstance(pkgs, list) or not pkgs:
        seed = [
            {"id": "skill-email-triagem", "name": "Playbook: Triagem de E-mails por Tema", "kind": "Skill / Agente", "version": "0.2.0", "verified": True, "size_kb": 4.2, "source": "SaviaOS Core (Assinado Ed25519)"},
            {"id": "skill-cotacoes-brl", "name": "Skill: Cotações Ao Vivo (Dólar/Euro/BTC)", "kind": "Skill Web", "version": "0.2.0", "verified": True, "size_kb": 2.8, "source": "SaviaOS Core (Assinado Ed25519)"},
            {"id": "catalog-models-2026", "name": "Catálogo de Modelos Open-Source (Qwen3 / Gemma3 / Llama3)", "kind": "Manifesto Distro", "version": "2026.12.1", "verified": True, "size_kb": 1.9, "source": "Distro SaviaOS"},
            {"id": "skill-finder-clean", "name": "Playbook: Organização de Documentos e Planilhas", "kind": "Skill Arquivos", "version": "0.1.4", "verified": True, "size_kb": 3.1, "source": "Comunidade (Verificado em Sandbox)"},
        ]
        for p in seed:
            p["sha256"] = hashlib.sha256(f"{p['id']}:{p['version']}".encode()).hexdigest()[:16] + "…"
        write_json(packages_path, seed)
        pkgs = seed

    used_kb = round(sum(f.stat().st_size for f in P2P_DIR.rglob("*") if f.is_file()) / 1024, 1)
    return {
        "config": cfg,
        "cache_dir": str(P2P_DIR),
        "private_vault_dir": str(CFG_DIR),
        "used_kb": used_kb,
        "peers_online": len(mesh_online_peers()),
        "packages": pkgs,
    }


# -------------------- HTTP Server --------------------

class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        try:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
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
        pod_active = subprocess.run(["systemctl", "is-active", "--quiet", "podman.socket"]).returncode == 0
        pod_ps = subprocess.run(["podman", "ps", "--format", "table {{.Names}} {{.Image}} {{.Status}}"], capture_output=True, text=True)
        vpn_out = subprocess.run(["ip", "-br", "link", "show", "type", "wireguard"], capture_output=True, text=True)
        ssh_active = subprocess.run(["systemctl", "is-active", "--quiet", "ssh"]).returncode == 0
        ips = subprocess.run(["ip", "-br", "addr"], capture_output=True, text=True)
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
        os_title = f"{os_name} {os_ver} · Baseado em Debian 13 ({arch_lbl})"
        os_base = f"Distribuição Linux baseada em Debian {os_rel.get('DEBIAN_VERSION_FULL') or '13'} ({os_rel.get('VERSION_CODENAME') or 'trixie'})"
        return {
            "hostname": platform.node(), "kernel": platform.release(), "arch": arch_raw,
            "os_name": os_name, "os_version": os_ver, "os_pretty": os_rel.get("PRETTY_NAME") or os_title,
            "os_title": os_title, "os_base": os_base, "os_id": os_rel.get("ID") or "savia", "os_id_like": os_rel.get("ID_LIKE") or "debian",
            "disk_free_gb": round(disk.free / (1024 ** 3), 1), "disk_total_gb": round(disk.total / (1024 ** 3), 1),
            "config": cfg, "ai_status": get_ai_status(cfg, secrets),
            "engines": detect_engines(), "mesh": mesh_safe, "peers": mesh_online_peers(),
            "secrets_meta": {
                "ai_api_key_set": bool(secrets.get("ai_api_key")), "ai_api_key_hint": mask_secret(secrets.get("ai_api_key", "")),
                "email_password_set": bool(secrets.get("email_password")), "email_password_hint": mask_secret(secrets.get("email_password", "")),
            },
            "email_presets": EMAIL_PRESETS, "default_models": DEFAULT_MODELS,
            "permissions": perms, "tools_catalog": TOOLS_CATALOG, "audit_log": read_json(AUDIT_PATH, [])[:25],
            "audio": get_audio_state(), "dock_size": cfg["appearance"]["dock_size"],
            "podman_active": pod_active, "podman_ps": (pod_ps.stdout + pod_ps.stderr).strip(),
            "vpn_active": "UP" in vpn_out.stdout, "vpn_info": vpn_out.stdout.strip() or "Nenhuma interface WireGuard ativa.",
            "ssh_active": ssh_active, "ips": ips.stdout.strip(), "doctor": doc_out,
        }

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        if os.environ.get("SAVIAOS_NODE_ONLY") == "1" and path != "/mesh/ping":
            self._json(403, {"error": "mesh node only"})
            return
        if path in ("/", "/index.html"):
            with open(os.path.join(WEB_ROOT, "index.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
            return
        if path == "/settings":
            with open(os.path.join(WEB_ROOT, "settings.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
            return
        if path == "/files":
            with open(os.path.join(WEB_ROOT, "files.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
            return
        if path == "/docs":
            with open(os.path.join(WEB_ROOT, "docs.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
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
            if fp.exists() and fp.is_file() and fp.stat().st_size <= 20 * 1024 * 1024:
                ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
                self._send(200, fp.read_bytes(), ctype)
                return
            self._send(404, b"not found", "text/plain")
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
        if path == "/api/system/update":
            action = "check" if (qs.get("check") or [""])[0] in ("1", "true") else "status"
            updater = Path("/usr/local/bin/savia-update")
            if updater.exists():
                try:
                    proc = subprocess.run([str(updater), action], capture_output=True, text=True, timeout=20)
                    out = json.loads(proc.stdout.strip() or "{}")
                    self._json(200, out)
                    return
                except Exception as e:
                    self._json(200, {"ok": False, "error": str(e), "current_version": "0.1.0", "auto_update": True})
                    return
            ver_f = Path("/etc/saviaos-version")
            ver = ver_f.read_text(encoding="utf-8").strip() if ver_f.exists() else "0.1.0"
            self._json(200, {"ok": True, "current_version": ver, "update_available": False, "auto_update": True})
            return
        if path == "/api/catalog":
            self._json(200, get_catalog_state())
            return
        if path == "/api/engines":
            mcfg = load_mesh_cfg()
            mesh_safe = {**mcfg, "cluster_token_set": bool(mcfg.get("cluster_token")), "cluster_token": ""}
            self._json(200, {
                "engines": detect_engines(),
                "peers": mesh_online_peers(),
                "gpu": detect_local_gpu(),
                "ram": detect_local_ram_mb(),
                "mesh": mesh_safe,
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
            mcfg, models = load_mesh_cfg(), ollama_models()
            chosen = pick_node_model(mcfg, models)
            ram = detect_local_ram_mb()
            rpc_rt = detect_rpc_runtime(mcfg)
            with INFLIGHT_LOCK:
                rem_busy = REMOTE_INFLIGHT
            self._json(200, {
                "node_id": NODE_ID, "hostname": platform.node(),
                "share_compute": bool(mcfg.get("share_compute", True) and models),
                "model": chosen, "models": models,
                "cpus": os.cpu_count() or 1, "gpu": detect_local_gpu(),
                "ram_total_mb": ram["total_mb"], "ram_avail_mb": ram["avail_mb"],
                "rpc_port": rpc_rt["rpc_port"],
                "rpc_installed": rpc_rt["rpc_installed"],
                "rpc_ready": bool(mcfg.get("share_compute", True) and rpc_rt["rpc_running"]),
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
                st_buf = STREAM_STATE.get(c.get("id"))
                if st_buf and st_buf.get("text"):
                    c["streaming_text"] = st_buf["text"]
            self._json(200, {"chats": chats})
            return
        if path == "/api/agents":
            self._json(200, {"agents": load_agents(), "email_configured": bool(load_config().get("email", {}).get("email"))})
            return
        if path == "/api/approvals":
            self._json(200, {"approvals": load_approvals()})
            return
        self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:
        global VOICE_PROC
        path = urllib.parse.urlparse(self.path).path
        if os.environ.get("SAVIAOS_NODE_ONLY") == "1" and path != "/mesh/infer":
            self._json(403, {"error": "mesh node only"})
            return
        try:
            data = self._read_json()
        except Exception:
            self._json(400, {"error": "invalid json"})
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
            engine = str(data.get("engine", "saviaos-mesh")).strip() or "saviaos-mesh"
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

            def _bg_worker(p=prompt, cid=conv["id"], eng=engine):
                try:
                    handle_chat_message(p, chat_id=cid, engine=eng, skip_user_append=True)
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

        if path == "/api/settings/mesh":
            mcfg = load_mesh_cfg()
            if "share_compute" in data:
                mcfg["share_compute"] = bool(data["share_compute"])
            if "prefer_remote" in data:
                mcfg["prefer_remote"] = bool(data["prefer_remote"])
            if "routing_mode" in data and str(data["routing_mode"]) in ("hybrid", "prompt", "lan_shard"):
                mcfg["routing_mode"] = str(data["routing_mode"])
            if "lan_shard_max_rtt_ms" in data:
                try:
                    mcfg["lan_shard_max_rtt_ms"] = max(0.5, min(20.0, float(data["lan_shard_max_rtt_ms"])))
                except Exception:
                    pass
            if "rpc_worker_enabled" in data:
                mcfg["rpc_worker_enabled"] = bool(data["rpc_worker_enabled"])
            if "rpc_port" in data:
                try:
                    mcfg["rpc_port"] = max(1024, min(65535, int(data["rpc_port"])))
                except Exception:
                    pass
            if "cluster_token" in data:
                mcfg["cluster_token"] = str(data["cluster_token"]).strip()
            if "manual_peers" in data and isinstance(data["manual_peers"], list):
                mcfg["manual_peers"] = [str(p).strip() for p in data["manual_peers"] if str(p).strip()]
            save_mesh_cfg(mcfg)
            ensure_rpc_worker(mcfg)
            for raw_p in mcfg.get("manual_peers", [])[:4]:
                ip, port = _parse_peer_addr(raw_p)
                probed = _probe_peer_rtt(ip, port)
                if probed:
                    with PEERS_LOCK:
                        MESH_PEERS[probed["node_id"]] = probed
            mesh_safe = {**mcfg, "cluster_token_set": bool(mcfg.get("cluster_token")), "cluster_token": ""}
            self._json(200, {"ok": True, "mesh": mesh_safe, "peers": mesh_online_peers(), "hybrid_plan": decide_hybrid_mesh_plan(mcfg=mcfg)})
            return

        if path == "/mesh/infer":
            global REMOTE_INFLIGHT
            mcfg, models = load_mesh_cfg(), ollama_models()
            if not mcfg.get("share_compute", True):
                self._json(403, {"error": "compute sharing disabled"})
                return
            if mcfg.get("cluster_token") and data.get("token") != mcfg.get("cluster_token"):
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
            t0 = time.monotonic()
            chosen = pick_node_model(mcfg, models, requested=str(data.get("model", "")))
            sys_p = str(data.get("system") or "").strip() or load_config()["ai"]["system_prompt"]
            with INFLIGHT_LOCK:
                REMOTE_INFLIGHT += 1
            try:
                ok, text, _ = call_llm(
                    msgs,
                    sys_p,
                    {"ai": {"provider": "ollama", "model": chosen, "base_url": OLLAMA_URL, "think": bool(data.get("think", False))}},
                    {},
                    allow_remote=False,
                )
            finally:
                with INFLIGHT_LOCK:
                    REMOTE_INFLIGHT = max(0, REMOTE_INFLIGHT - 1)
            self._json(200 if ok else 500, {"text": text, "node": platform.node(), "gpu": detect_local_gpu(), "model": chosen, "ms": int((time.monotonic() - t0) * 1000)})
            return

        if path == "/api/settings/theme":
            mode = "light" if str(data.get("theme", "")).lower() == "light" else "dark"
            subprocess.run(["/usr/local/bin/savia-theme", mode], env=wayland_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._json(200, {"ok": True, "theme": mode})
            return

        if path == "/api/system/update/config":
            auto_upd = bool(data.get("auto_update", True))
            payload = json.dumps({"auto_update": auto_upd, "channel": "stable"}, indent=2) + "\n"
            ucfg = HOME / ".config/saviaos/updater.json"
            ucfg.parent.mkdir(parents=True, exist_ok=True)
            ucfg.write_text(payload, encoding="utf-8")
            updater = Path("/usr/local/bin/savia-update")
            if updater.exists():
                try:
                    subprocess.run(
                        ["sudo", "-n", str(updater), "config", "--auto", "true" if auto_upd else "false"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=10,
                    )
                except Exception:
                    pass
            self._json(200, {"ok": True, "auto_update": auto_upd})
            return

        if path == "/api/system/update/apply":
            updater = Path("/usr/local/bin/savia-update")
            if not updater.exists():
                self._json(400, {"ok": False, "error": "savia-update não instalado."})
                return
            try:
                proc = subprocess.run(["sudo", "-n", str(updater), "apply"], capture_output=True, text=True, timeout=180)
                raw = proc.stdout.strip()
                if raw:
                    res = json.loads(raw)
                else:
                    err = (proc.stderr or "").strip() or "Execute `sudo savia-update apply` no terminal."
                    res = {"ok": False, "error": err}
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
            ok, text, label = call_llm([{"role": "user", "content": "Responda apenas: Conexão SaviaOS OK!"}], "Responda em no máximo 5 palavras.", cfg, secrets)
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
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
            self._json(200, {"ok": True, "path": str(target), "name": target.name, "size": target.stat().st_size})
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
            if p.exists():
                ext = p.suffix.lower()
                savia_doc_exts = {".md", ".txt", ".csv", ".tsv", ".json", ".py", ".sh", ".rs", ".js", ".ts", ".yaml", ".yml", ".toml", ".xml", ".html", ".css", ".sql", ".log", ".conf", ".ini", ".docx", ".odt"}
                if p.is_file() and ext in savia_doc_exts:
                    subprocess.Popen(["/usr/local/bin/savia-hud", f"--docs={p}"], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                elif p.is_file() and ext == ".pdf" and find_bin("evince"):
                    subprocess.Popen(["evince", str(p)], env=wayland_env(), start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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


def _schedule_self_reload(delay_s: float = 1.0) -> None:
    def _do_reload() -> None:
        time.sleep(delay_s)
        try:
            if _HTTP_SERVER is not None:
                _HTTP_SERVER.server_close()
        except Exception:
            pass
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])

    threading.Thread(target=_do_reload, daemon=True).start()


if __name__ == "__main__":
    import signal

    def _on_sighup(_signum, _frame) -> None:
        _schedule_self_reload(0.3)

    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, _on_sighup)

    if os.environ.get("SAVIAOS_NODE_ONLY") != "1":
        try:
            apply_file_manager_settings(load_config(), restart_if_running=False)
        except Exception:
            pass
        start_mesh_threads()
        threading.Thread(target=_agent_scheduler_loop, daemon=True).start()
        threading.Thread(target=_audio_rules_watcher, daemon=True).start()
    host = os.environ.get("SAVIAOS_HOST", "0.0.0.0")
    ThreadingHTTPServer.allow_reuse_address = True
    _HTTP_SERVER = ThreadingHTTPServer((host, 7777), Handler)
    _HTTP_SERVER.serve_forever()
