#!/usr/bin/env python3
"""
Savia Native MCP Connector Manager (portado da arquitetura do useLambda + experiência Antigravity)
- Suporte completo a MCP JSON-RPC 2.0: Streamable HTTP (2025-03-26), SSE legado e Stdio local
- Autenticação: OAuth 2.1 PKCE + RFC 9728 / RFC 8414 / Dynamic Client Registration (RFC 7591),
  Bearer Token, Basic Auth, Headers customizados e Sem Auth
- Catálogo oficial com 13 presets (Atlassian, AWS, Cloudflare, Notion, Linear, Stripe, Supabase,
  Vercel, GitHub, Figma, Trello, Slack, n8n) + Custom + Importação JSON (Antigravity/Claude/Cursor)
  e comandos `claude mcp add ...` (com unwrap automático de `npx mcp-remote`)
- Segurança fail-closed: classificação Leitura vs Escrita, modos read_only / request_review / auto,
  proteção SSRF (bloqueia IMDS/link-local) e segredos salvos com permissão 0600.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shlex
import socket
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MCP_PROTOCOL_VERSION = "2025-03-26"
HOME = Path.home()
CFG_DIR = HOME / ".config/saviaos"
MCP_STORE_PATH = CFG_DIR / "mcp-servers.json"

_STORE_LOCK = threading.RLock()
_OAUTH_LOCK = threading.Lock()
_PENDING_OAUTH: dict[str, dict[str, Any]] = {}

OAUTH_TTL_S = 15 * 60
CONNECT_TIMEOUT_S = 20
CALL_TIMEOUT_S = 35
MAX_OUTPUT_CHARS = 20000

FORBIDDEN_CMD_RE = re.compile(r"[;&|`$<>()\r\n]")

WRITE_VERBS_RE = re.compile(
    r"(^|[_\-./:])(create|add|new|insert|update|edit|modify|patch|put|post|delete|del|remove|drop|purge|"
    r"archive|unarchive|move|transition|assign|unassign|comment|reply|close|reopen|merge|deploy|publish|"
    r"unpublish|send|trigger|run|exec|execute|write|set|upsert|revoke|approve|reject|sync|upload|push|"
    r"cancel|start|stop|restart|scale|bind|unbind|link|unlink|attach|detach|invite|grant|mutate|submit|"
    r"complete|clone|fork)([_\-./:]|$)|"
    r"([a-z])(Create|Add|Update|Edit|Modify|Patch|Delete|Remove|Archive|Move|Transition|Assign|Comment|"
    r"Close|Merge|Deploy|Publish|Send|Trigger|Execute|Write|Set|Upsert|Revoke|Approve|Reject|Upload|Push)"
)

READ_VERBS_RE = re.compile(
    r"(^|[_\-./:])(get|list|search|find|read|fetch|query|describe|inspect|show|view|whoami|docs|doc|"
    r"lookup|check|status|count|resolve|discover|browse|info|ping|health|help|schema|explain|diff|"
    r"compare|preview|validate|verify|analyze|analyse)([_\-./:]|$)|"
    r"^(get|list|search|find|read|fetch|query|describe|inspect|show|view|lookup|check|count|resolve|discover)[A-Z]"
)

BRAND_ASSETS: dict[str, dict[str, Any]] = {
    "atlassian": {"light": "atlassian.svg", "surface": "rgba(0,82,204,0.14)"},
    "aws": {"light": "aws-light.svg", "dark": "aws-dark.svg", "surface": "rgba(255,153,0,0.14)"},
    "cloudflare": {"light": "cloudflare.svg", "wide": True, "surface": "rgba(243,128,32,0.14)"},
    "copilot": {"light": "copilot.svg", "surface": "rgba(37,99,235,0.14)"},
    "figma": {"light": "figma.svg", "surface": "rgba(162,89,255,0.14)"},
    "github": {"light": "github-light.svg", "dark": "github-dark.svg", "surface": "rgba(148,163,184,0.14)"},
    "linear": {"light": "linear-light.svg", "dark": "linear-dark.svg", "surface": "rgba(94,106,210,0.16)"},
    "n8n": {"light": "n8n-light.svg", "dark": "n8n-dark.svg", "wide": True, "surface": "rgba(234,75,113,0.14)"},
    "notion": {"light": "notion-light.svg", "dark": "notion-dark.svg", "surface": "rgba(148,163,184,0.14)"},
    "servicenow": {"light": "servicenow-light.svg", "dark": "servicenow-dark.svg", "wide": True, "surface": "rgba(98,216,78,0.14)"},
    "slack": {"light": "slack.svg", "surface": "rgba(224,30,90,0.14)"},
    "stripe": {"light": "stripe.svg", "wide": True, "surface": "rgba(99,91,255,0.16)"},
    "supabase": {"light": "supabase.png", "surface": "rgba(62,207,142,0.14)"},
    "trello": {"light": "trello.svg", "surface": "rgba(0,121,191,0.16)"},
    "vercel": {"light": "vercel-light.svg", "dark": "vercel-dark.svg", "surface": "rgba(148,163,184,0.14)"},
}

EXTERNAL_MCP_PRESETS: list[dict[str, Any]] = [
    {
        "id": "atlassian",
        "name": "Atlassian (Jira & Confluence)",
        "vendor": "Atlassian",
        "category": "boards",
        "description": "Liste tarefas, crie e mova cards no Jira e publique especificações direto no Confluence.",
        "transport": "http",
        "url": "https://mcp.atlassian.com/v1/mcp",
        "authMode": "oauth",
        "defaultPermissionMode": "request_review",
        "setupHint": "Clique em Conectar para autenticar direto na sua conta Atlassian em 1 clique via OAuth 2.1.",
        "docsUrl": "https://support.atlassian.com/rovo/docs/getting-started-with-the-atlassian-remote-mcp-server/",
    },
    {
        "id": "cloudflare",
        "name": "Cloudflare",
        "vendor": "Cloudflare",
        "category": "cloud",
        "description": "Consulte Workers, D1, R2, KV, DNS, logs e documentação oficial da Cloudflare direto pelo Savia.",
        "transport": "http",
        "url": "https://mcp.cloudflare.com/mcp",
        "authMode": "oauth",
        "oauthScope": "offline_access user:read account:read dns.read dns.write workers-scripts.read workers-scripts.write d1.read d1.write workers-r2.read workers-kv-storage.read zone-settings.read",
        "defaultPermissionMode": "request_review",
        "setupHint": "Clique em Conectar para autorizar sua conta Cloudflare em 1 clique via OAuth 2.1.",
        "docsUrl": "https://developers.cloudflare.com/agents/model-context-protocol/mcp-servers-for-cloudflare/",
    },
    {
        "id": "notion",
        "name": "Notion",
        "vendor": "Notion",
        "category": "docs",
        "description": "Pesquise wikis, crie páginas de documentação e atualize databases no seu workspace Notion.",
        "transport": "http",
        "url": "https://mcp.notion.com/mcp",
        "authMode": "oauth",
        "defaultPermissionMode": "request_review",
        "setupHint": "Clique em Conectar para vincular seu workspace Notion em 1 clique via OAuth 2.1.",
        "docsUrl": "https://developers.notion.com/docs/mcp",
    },
    {
        "id": "linear",
        "name": "Linear",
        "vendor": "Linear",
        "category": "boards",
        "description": "Crie issues, atualize status de sprints e vincule entregas técnicas diretamente no Linear.",
        "transport": "http",
        "url": "https://mcp.linear.app/mcp",
        "authMode": "oauth",
        "defaultPermissionMode": "request_review",
        "setupHint": "Autorize em 1 clique via OAuth 2.1 — sem precisar gerar API Key.",
    },
    {
        "id": "stripe",
        "name": "Stripe",
        "vendor": "Stripe",
        "category": "cloud",
        "description": "Consulte assinaturas, faturas, clientes, pagamentos e documentação oficial da Stripe via MCP.",
        "transport": "http",
        "url": "https://mcp.stripe.com",
        "authMode": "oauth",
        "defaultPermissionMode": "read_only",
        "setupHint": "Conecte sua conta Stripe (Live ou Sandbox) em 1 clique via OAuth 2.1.",
        "docsUrl": "https://docs.stripe.com/mcp",
    },
    {
        "id": "supabase",
        "name": "Supabase",
        "vendor": "Supabase",
        "category": "cloud",
        "description": "Consulte projetos, schemas Postgres, migrations e Edge Functions no Supabase.",
        "transport": "http",
        "url": "https://mcp.supabase.com/mcp",
        "authMode": "oauth",
        "defaultPermissionMode": "read_only",
        "setupHint": "Autorize sua organização Supabase em 1 clique via OAuth 2.1.",
    },
    {
        "id": "vercel",
        "name": "Vercel",
        "vendor": "Vercel",
        "category": "cloud",
        "description": "Acompanhe deployments, logs de build e variáveis de projetos web hospedados na Vercel.",
        "transport": "http",
        "url": "https://mcp.vercel.com",
        "authMode": "oauth",
        "defaultPermissionMode": "read_only",
        "setupHint": "Conecte sua conta Vercel em 1 clique via OAuth 2.1.",
    },
    {
        "id": "aws",
        "name": "AWS (Cloud & API)",
        "vendor": "Amazon Web Services",
        "category": "cloud",
        "description": "Consulte serviços AWS, S3, CloudWatch, Lambda, Bedrock e documentação oficial via AWS Remote MCP.",
        "transport": "http",
        "url": "https://aws-mcp.us-east-1.api.aws/mcp",
        "authMode": "oauth",
        "defaultPermissionMode": "read_only",
        "setupHint": "Conecta direto na sua conta AWS via OAuth 2.1 oficial (ajuste a região na URL em Avançado).",
        "docsUrl": "https://docs.aws.amazon.com/aws-mcp/",
    },
    {
        "id": "github",
        "name": "GitHub",
        "vendor": "GitHub",
        "category": "code",
        "description": "Consulte repositórios, issues, Pull Requests e workflows ou crie issues e comentários.",
        "transport": "http",
        "url": "https://api.githubcopilot.com/mcp/",
        "authMode": "bearer",
        "defaultPermissionMode": "request_review",
        "setupHint": "Informe um Personal Access Token (PAT) do GitHub com escopo repo/issues.",
        "docsUrl": "https://github.com/github/github-mcp-server",
    },
    {
        "id": "figma",
        "name": "Figma",
        "vendor": "Figma",
        "category": "docs",
        "description": "Inspecione layouts, componentes e especificações visuais do Figma direto no Savia.",
        "transport": "http",
        "url": "https://mcp.figma.com/mcp",
        "authMode": "bearer",
        "defaultPermissionMode": "read_only",
        "setupHint": "Informe seu Personal Access Token do Figma (Settings → Security → Personal access tokens).",
        "docsUrl": "https://help.figma.com/hc/en-us/articles/32132100833559-Guide-to-the-Figma-MCP-server",
    },
    {
        "id": "trello",
        "name": "Trello",
        "vendor": "Atlassian Trello",
        "category": "boards",
        "description": "Liste boards e colunas e crie/mova cards automaticamente no Trello.",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@delorenj/mcp-server-trello"],
        "authMode": "none",
        "defaultPermissionMode": "request_review",
        "envTemplate": [
            {"key": "TRELLO_API_KEY", "label": "Trello API Key", "placeholder": "Sua API Key (trello.com/power-ups/admin)", "required": True},
            {"key": "TRELLO_TOKEN", "label": "Trello Token", "placeholder": "Token gerado na página Power-Ups Admin", "required": True},
        ],
        "setupHint": "Executa localmente via npx usando sua API Key e Token salvos com permissão 0600.",
    },
    {
        "id": "slack",
        "name": "Slack",
        "vendor": "Slack",
        "category": "boards",
        "description": "Leia threads e canais e envie resumos de entregas ou alertas direto para a equipe.",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-slack"],
        "authMode": "none",
        "defaultPermissionMode": "request_review",
        "envTemplate": [
            {"key": "SLACK_BOT_TOKEN", "label": "Slack Bot Token", "placeholder": "xoxb-...", "required": True},
            {"key": "SLACK_TEAM_ID", "label": "Workspace Team ID", "placeholder": "T01234567", "required": True},
        ],
        "setupHint": "Usa Bot Token do seu app Slack salvo localmente no cofre do Savia.",
    },
    {
        "id": "n8n",
        "name": "n8n Workflows",
        "vendor": "n8n",
        "category": "custom",
        "description": "Dispare e consulte workflows de automação na sua instância do n8n via MCP.",
        "transport": "http",
        "url": "https://sua-instancia.n8n.cloud/mcp-server/http",
        "authMode": "bearer",
        "defaultPermissionMode": "request_review",
        "setupHint": "Informe a URL MCP da sua instância n8n e o Access Token em modo Bearer.",
    },
]


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _mask_secret(val: str | None) -> str | None:
    if not val or len(val) < 4:
        return None
    return f"••••{val[-4:]}"


def _slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:36]
    return s or f"mcp-{secrets.token_hex(3)}"


def infer_brand_id(preset_id: str = "", name: str = "", url: str = "", command: str = "") -> str:
    hay = " ".join([preset_id or "", name or "", url or "", command or ""]).lower()
    for key, kws in (
        ("atlassian", ("atlassian", "jira", "confluence")),
        ("cloudflare", ("cloudflare",)),
        ("notion", ("notion",)),
        ("trello", ("trello",)),
        ("github", ("github",)),
        ("aws", ("aws", "amazon", "bedrock")),
        ("linear", ("linear",)),
        ("stripe", ("stripe",)),
        ("slack", ("slack",)),
        ("figma", ("figma",)),
        ("supabase", ("supabase",)),
        ("vercel", ("vercel",)),
        ("n8n", ("n8n",)),
        ("copilot", ("copilot", "microsoft")),
        ("servicenow", ("servicenow",)),
    ):
        if any(k in hay for k in kws):
            return key
    return "custom"


def is_mcp_tool_write(tool_name: str, annotations: dict | None = None) -> bool:
    ann = annotations or {}
    if ann.get("destructiveHint") is True:
        return True
    if ann.get("readOnlyHint") is True:
        return False
    if ann.get("readOnlyHint") is False:
        return True
    clean = (tool_name or "").strip()
    if not clean:
        return True
    if WRITE_VERBS_RE.search(clean):
        return True
    if READ_VERBS_RE.search(clean):
        return False
    return True


def _is_unsafe_ip(ip_str: str, allow_private: bool) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str.strip("[]"))
    except ValueError:
        return True
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return True
    if not allow_private and (ip.is_private or ip.is_loopback):
        return True
    return False


def validate_mcp_url(raw_url: str, allow_localhost: bool = False) -> str:
    u = (raw_url or "").strip()
    parsed = urllib.parse.urlparse(u)
    if parsed.scheme not in ("http", "https"):
        raise ValueError("URL do servidor MCP deve começar com https:// ou http://.")
    if parsed.username or parsed.password:
        raise ValueError("Credenciais embutidas na URL não são permitidas.")
    host = (parsed.hostname or "").lower()
    if not host or host in ("169.254.169.254", "metadata.google.internal", "metadata.goog") or host.endswith(".metadata.google.internal"):
        raise ValueError("Host bloqueado por política SSRF.")
    is_local = host in ("localhost", "127.0.0.1", "::1") or host.endswith(".localhost")
    if is_local and not allow_localhost:
        raise ValueError("Conexão a localhost requer marcar 'Permitir rede corporativa (VPN) ou localhost'.")
    if not is_local and parsed.scheme != "https":
        if not allow_localhost:
            raise ValueError("Servidores MCP remotos devem usar HTTPS.")
    try:
        ipaddress.ip_address(host)
        if _is_unsafe_ip(host, allow_localhost):
            raise ValueError("Endereço IP bloqueado por política de rede.")
    except ValueError as e:
        if "bloqueado" in str(e):
            raise
        try:
            for fam, _, _, _, sockaddr in socket.getaddrinfo(host, None):
                if _is_unsafe_ip(sockaddr[0], allow_localhost):
                    raise ValueError(f"Host '{host}' resolveu para IP privado/bloqueado. Marque VPN/localhost se for rede interna.")
        except socket.gaierror:
            pass
    return u


def _load_raw_store() -> list[dict[str, Any]]:
    with _STORE_LOCK:
        try:
            if MCP_STORE_PATH.exists():
                data = json.loads(MCP_STORE_PATH.read_text(encoding="utf-8"))
                if isinstance(data, list):
                    return data
        except Exception:
            pass
        return []


def _save_raw_store(items: list[dict[str, Any]]) -> None:
    with _STORE_LOCK:
        CFG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = MCP_STORE_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(MCP_STORE_PATH)
        try:
            os.chmod(MCP_STORE_PATH, 0o600)
        except OSError:
            pass


def _to_public(srv: dict[str, Any]) -> dict[str, Any]:
    secret_val = srv.get("bearerToken") or srv.get("basicPassword") or ""
    if not secret_val and isinstance(srv.get("headers"), dict):
        for v in srv["headers"].values():
            if v:
                secret_val = str(v)
                break
    oauth_toks = srv.get("oauthTokens") or {}
    tools = srv.get("tools") or []
    return {
        "id": srv["id"],
        "presetId": srv.get("presetId") or "",
        "brandId": infer_brand_id(srv.get("presetId", ""), srv.get("name", ""), srv.get("url", ""), srv.get("command", "")),
        "name": srv["name"],
        "description": srv.get("description") or "",
        "transport": srv.get("transport", "http"),
        "url": srv.get("url") or "",
        "command": srv.get("command") or "",
        "args": list(srv.get("args") or []),
        "authMode": srv.get("authMode", "none"),
        "permissionMode": srv.get("permissionMode", "request_review"),
        "scope": srv.get("scope", "global"),
        "enabled": bool(srv.get("enabled", True)),
        "allowLocalhost": bool(srv.get("allowLocalhost", False)),
        "hasAuthSecret": bool(secret_val or (srv.get("env") and any(srv["env"].values()))),
        "secretHint": _mask_secret(secret_val),
        "basicUsername": srv.get("basicUsername") or "",
        "headerKeys": sorted((srv.get("headers") or {}).keys()),
        "envKeys": sorted((srv.get("env") or {}).keys()),
        "oauthConnected": bool(oauth_toks.get("access_token")),
        "oauthExpiresAt": srv.get("oauthExpiresAt") or "",
        "verified": bool(srv.get("verified", False)),
        "toolsCount": len(tools),
        "tools": tools,
        "lastLatencyMs": srv.get("lastLatencyMs"),
        "lastTestedAt": srv.get("lastTestedAt") or "",
        "lastError": srv.get("lastError") or "",
        "createdAt": srv.get("createdAt") or "",
        "updatedAt": srv.get("updatedAt") or "",
    }


def list_servers() -> list[dict[str, Any]]:
    return [_to_public(s) for s in _load_raw_store()]


def list_presets() -> list[dict[str, Any]]:
    out = []
    for p in EXTERNAL_MCP_PRESETS:
        item = dict(p)
        item["brandId"] = infer_brand_id(p["id"], p["name"], p.get("url", ""), p.get("command", ""))
        out.append(item)
    return out


def upsert_server(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Nome do conector MCP é obrigatório.")
    transport = str(payload.get("transport") or "http").strip().lower()
    if transport not in ("http", "sse", "stdio"):
        raise ValueError("Transporte inválido (use http, sse ou stdio).")
    auth_mode = str(payload.get("authMode") or "none").strip().lower()
    if auth_mode not in ("none", "oauth", "bearer", "basic", "headers"):
        auth_mode = "none"
    perm_mode = str(payload.get("permissionMode") or "request_review").strip().lower()
    if perm_mode not in ("read_only", "request_review", "auto"):
        perm_mode = "request_review"
    scope = str(payload.get("scope") or "global").strip().lower()
    if scope not in ("global", "project_only"):
        scope = "global"
    allow_local = bool(payload.get("allowLocalhost", False))

    url = str(payload.get("url") or "").strip()
    command = str(payload.get("command") or "").strip()
    args = [str(a) for a in (payload.get("args") or []) if str(a).strip()]

    if transport in ("http", "sse"):
        url = validate_mcp_url(url, allow_local)
    else:
        if not command or FORBIDDEN_CMD_RE.search(command):
            raise ValueError("Comando Stdio inválido (ex.: npx, uvx, node, python3).")

    with _STORE_LOCK:
        items = _load_raw_store()
        req_id = str(payload.get("id") or "").strip()
        preset_id = str(payload.get("presetId") or "").strip()
        existing = None
        if req_id:
            existing = next((s for s in items if s["id"] == req_id), None)
        elif preset_id:
            existing = next((s for s in items if s.get("presetId") == preset_id), None)

        now = _now_iso()
        if existing is None:
            base_id = req_id or (preset_id if preset_id else _slugify(name))
            sid = base_id
            idx = 2
            while any(s["id"] == sid for s in items):
                sid = f"{base_id}-{idx}"
                idx += 1
            rec: dict[str, Any] = {
                "id": sid,
                "presetId": preset_id,
                "name": name,
                "description": str(payload.get("description") or "").strip(),
                "transport": transport,
                "url": url,
                "command": command,
                "args": args,
                "authMode": auth_mode,
                "permissionMode": perm_mode,
                "scope": scope,
                "enabled": bool(payload.get("enabled", True)),
                "allowLocalhost": allow_local,
                "bearerToken": str(payload.get("bearerToken") or "").strip(),
                "basicUsername": str(payload.get("basicUsername") or "").strip(),
                "basicPassword": str(payload.get("basicPassword") or "").strip(),
                "headers": dict(payload.get("headers") or {}),
                "env": dict(payload.get("env") or {}),
                "oauthScope": str(payload.get("oauthScope") or "").strip(),
                "verified": False,
                "tools": [],
                "createdAt": now,
                "updatedAt": now,
            }
            if preset_id and not rec["oauthScope"]:
                pr = next((p for p in EXTERNAL_MCP_PRESETS if p["id"] == preset_id), None)
                if pr and pr.get("oauthScope"):
                    rec["oauthScope"] = pr["oauthScope"]
            items.append(rec)
        else:
            rec = existing
            rec["name"] = name
            if "description" in payload:
                rec["description"] = str(payload.get("description") or "").strip()
            rec["transport"] = transport
            rec["url"] = url
            rec["command"] = command
            rec["args"] = args
            rec["authMode"] = auth_mode
            rec["permissionMode"] = perm_mode
            rec["scope"] = scope
            if "enabled" in payload:
                rec["enabled"] = bool(payload["enabled"])
            rec["allowLocalhost"] = allow_local
            if str(payload.get("bearerToken") or "").strip():
                rec["bearerToken"] = str(payload["bearerToken"]).strip()
            if "basicUsername" in payload:
                rec["basicUsername"] = str(payload.get("basicUsername") or "").strip()
            if str(payload.get("basicPassword") or "").strip():
                rec["basicPassword"] = str(payload["basicPassword"]).strip()
            if isinstance(payload.get("headers"), dict) and payload["headers"]:
                rec["headers"] = {**rec.get("headers", {}), **{str(k): str(v) for k, v in payload["headers"].items() if str(k).strip() and str(v).strip()}}
            if isinstance(payload.get("env"), dict) and payload["env"]:
                rec["env"] = {**rec.get("env", {}), **{str(k): str(v) for k, v in payload["env"].items() if str(k).strip() and str(v).strip()}}
            rec["updatedAt"] = now

        _save_raw_store(items)
        return _to_public(rec)


def set_server_enabled(server_id: str, enabled: bool) -> dict[str, Any]:
    with _STORE_LOCK:
        items = _load_raw_store()
        srv = next((s for s in items if s["id"] == server_id), None)
        if not srv:
            raise KeyError("Conector MCP não encontrado.")
        srv["enabled"] = bool(enabled)
        srv["updatedAt"] = _now_iso()
        _save_raw_store(items)
        return _to_public(srv)


def set_server_mode(server_id: str, mode: str) -> dict[str, Any]:
    if mode not in ("read_only", "request_review", "auto"):
        raise ValueError("Modo inválido (read_only | request_review | auto).")
    with _STORE_LOCK:
        items = _load_raw_store()
        srv = next((s for s in items if s["id"] == server_id), None)
        if not srv:
            raise KeyError("Conector MCP não encontrado.")
        srv["permissionMode"] = mode
        srv["updatedAt"] = _now_iso()
        _save_raw_store(items)
        return _to_public(srv)


def delete_server(server_id: str) -> bool:
    with _STORE_LOCK:
        items = _load_raw_store()
        nxt = [s for s in items if s["id"] != server_id]
        if len(nxt) == len(items):
            return False
        _save_raw_store(nxt)
        return True


def clear_oauth_tokens(server_id: str) -> dict[str, Any]:
    with _STORE_LOCK:
        items = _load_raw_store()
        srv = next((s for s in items if s["id"] == server_id), None)
        if not srv:
            raise KeyError("Conector MCP não encontrado.")
        for k in ("oauthTokens", "oauthExpiresAt", "oauthCodeVerifier"):
            srv.pop(k, None)
        srv["verified"] = False
        srv["tools"] = []
        srv["lastError"] = ""
        srv["updatedAt"] = _now_iso()
        _save_raw_store(items)
        return _to_public(srv)


# -------------------- JSON & `claude mcp add` Importer --------------------

def _unwrap_mcp_remote(command: str, args: list[str]) -> dict[str, Any] | None:
    base = Path(command.strip()).name.lower()
    start = -1
    if base == "mcp-remote":
        start = 0
    elif base in ("npx", "bunx", "pnpx", "npm", "yarn"):
        for i, a in enumerate(args):
            if re.match(r"^mcp-remote(?:@.+)?$", a.strip(), re.I):
                start = i + 1
                break
    if start < 0:
        return None
    rest = args[start:]
    target_url = ""
    force_sse = False
    headers: dict[str, str] = {}
    i = 0
    while i < len(rest):
        tok = rest[i].strip()
        if tok in ("--header", "-H") and i + 1 < len(rest):
            i += 1
            if ":" in rest[i]:
                k, v = rest[i].split(":", 1)
                headers[k.strip()] = v.strip()
        elif tok.startswith("--header=") and ":" in tok:
            k, v = tok.split("=", 1)[1].split(":", 1)
            headers[k.strip()] = v.strip()
        elif tok == "--transport" and i + 1 < len(rest):
            i += 1
            if "sse" in rest[i].lower():
                force_sse = True
        elif not target_url and re.match(r"^https?://", tok, re.I):
            target_url = tok
        i += 1
    if not target_url:
        return None
    return {"url": target_url, "transport": "sse" if (force_sse or target_url.lower().endswith("/sse")) else "http", "headers": headers}


def _infer_auth_from_headers(headers: dict[str, str] | None, url: str) -> tuple[str, str, dict[str, str]]:
    hdrs = dict(headers or {})
    auth_key = next((k for k in hdrs if k.lower() == "authorization"), None)
    if auth_key and re.match(r"^bearer\s+", hdrs[auth_key], re.I) and len(hdrs) == 1:
        return "bearer", re.sub(r"^bearer\s+", "", hdrs[auth_key], flags=re.I).strip(), {}
    if hdrs:
        return "headers", "", hdrs
    if re.search(r"mcp\.(atlassian|cloudflare|notion|linear|figma|supabase|vercel|stripe|slack)|api\.aws/mcp", url, re.I):
        return "oauth", "", {}
    return "none", "", {}


def import_raw_config(raw_text: str, permission_mode: str = "request_review", scope: str = "global", allow_localhost: bool = False) -> list[dict[str, Any]]:
    txt = (raw_text or "").strip()
    m_fence = re.match(r"^```(?:json|bash|sh|zsh|shell|text)?\s*\n([\s\S]*?)\n```$", txt, re.I)
    if m_fence:
        txt = m_fence.group(1).strip()

    parsed_inputs: list[dict[str, Any]] = []

    # 1. Suporte a comandos `claude mcp add ...`
    lines = [l.strip().lstrip("$> ").strip() for l in re.sub(r"\\\r?\n", " ", txt).splitlines() if l.strip() and not l.strip().startswith("#")]
    if lines and all(re.match(r"^claude\s+mcp\s+add\b", l, re.I) for l in lines):
        for line in lines:
            toks = shlex.split(line)
            i = 3
            transport = "stdio"
            headers: dict[str, str] = {}
            env: dict[str, str] = {}
            pos: list[str] = []
            while i < len(toks):
                t = toks[i]
                if t == "--":
                    pos.extend(toks[i + 1:])
                    break
                if t in ("-t", "--transport") and i + 1 < len(toks):
                    i += 1
                    transport = "sse" if "sse" in toks[i].lower() else ("http" if "http" in toks[i].lower() else "stdio")
                elif t in ("-H", "--header") and i + 1 < len(toks):
                    i += 1
                    if ":" in toks[i]:
                        k, v = toks[i].split(":", 1)
                        headers[k.strip()] = v.strip()
                elif t in ("-e", "--env") and i + 1 < len(toks):
                    i += 1
                    if "=" in toks[i]:
                        k, v = toks[i].split("=", 1)
                        env[k.strip()] = v.strip()
                elif t in ("-s", "--scope") and i + 1 < len(toks):
                    i += 1
                elif not t.startswith("-"):
                    pos.append(t)
                i += 1
            if len(pos) < 2:
                raise ValueError("Comando 'claude mcp add' incompleto.")
            sname = pos[0]
            target = pos[1]
            if re.match(r"^https?://", target, re.I):
                amode, btok, hdrs = _infer_auth_from_headers(headers, target)
                parsed_inputs.append({
                    "name": sname, "transport": "sse" if transport == "sse" else "http",
                    "url": target, "authMode": amode, "bearerToken": btok, "headers": hdrs,
                    "permissionMode": permission_mode, "scope": scope, "allowLocalhost": allow_localhost,
                })
            else:
                unwrapped = _unwrap_mcp_remote(target, pos[2:])
                if unwrapped:
                    amode, btok, hdrs = _infer_auth_from_headers(unwrapped["headers"], unwrapped["url"])
                    parsed_inputs.append({
                        "name": sname, "transport": unwrapped["transport"], "url": unwrapped["url"],
                        "authMode": amode, "bearerToken": btok, "headers": hdrs,
                        "permissionMode": permission_mode, "scope": scope, "allowLocalhost": allow_localhost,
                    })
                else:
                    parsed_inputs.append({
                        "name": sname, "transport": "stdio", "command": target, "args": pos[2:],
                        "env": env, "authMode": "none", "permissionMode": permission_mode,
                        "scope": scope, "allowLocalhost": allow_localhost,
                    })
    else:
        # 2. JSON estilo Antigravity / Claude Desktop / Cursor (`{"mcpServers": {...}}` ou `{name: {...}}`)
        try:
            obj = json.loads(txt)
        except Exception as e:
            raise ValueError(f"JSON inválido (ou cole um comando 'claude mcp add ...'): {e}")
        root = obj.get("mcpServers") or obj.get("servers") or obj
        if not isinstance(root, dict) or not root:
            raise ValueError("Nenhum servidor encontrado no JSON (esperado {\"mcpServers\": {...}}).")
        for sname, spec in root.items():
            if not isinstance(spec, dict):
                continue
            surl = str(spec.get("url") or spec.get("serverUrl") or spec.get("httpUrl") or "").strip()
            scmd = str(spec.get("command") or "").strip()
            sargs = [str(a) for a in (spec.get("args") or [])]
            shdrs = {str(k): str(v) for k, v in (spec.get("headers") or {}).items()} if isinstance(spec.get("headers"), dict) else {}
            senv = {str(k): str(v) for k, v in (spec.get("env") or {}).items()} if isinstance(spec.get("env"), dict) else {}
            if scmd:
                unwrapped = _unwrap_mcp_remote(scmd, sargs)
                if unwrapped:
                    surl = unwrapped["url"]
                    shdrs = {**unwrapped.get("headers", {}), **shdrs}
                    scmd = ""
            if surl:
                tr = "sse" if (str(spec.get("type") or spec.get("transport") or "").lower() == "sse" or surl.lower().endswith("/sse")) else "http"
                amode, btok, hdrs = _infer_auth_from_headers(shdrs, surl)
                parsed_inputs.append({
                    "name": sname, "transport": tr, "url": surl, "authMode": amode,
                    "bearerToken": btok, "headers": hdrs, "permissionMode": permission_mode,
                    "scope": scope, "allowLocalhost": allow_localhost,
                })
            elif scmd:
                parsed_inputs.append({
                    "name": sname, "transport": "stdio", "command": scmd, "args": sargs,
                    "env": senv, "authMode": "none", "permissionMode": permission_mode,
                    "scope": scope, "allowLocalhost": allow_localhost,
                })

    if not parsed_inputs:
        raise ValueError("Nenhum conector válido encontrado para importar.")
    return [upsert_server(inp) for inp in parsed_inputs]


# -------------------- OAuth 2.1 PKCE + Dynamic Client Registration --------------------

def _http_req(url: str, method: str = "GET", headers: dict[str, str] | None = None, body: bytes | None = None, timeout: int = CONNECT_TIMEOUT_S) -> tuple[int, dict[str, str], bytes]:
    hdrs = {"User-Agent": "Savia-MCP/0.1"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


def _discover_oauth_metadata(mcp_url: str) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(mcp_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    auth_server_url = origin

    # 1. Probe MCP endpoint to check WWW-Authenticate resource_metadata (RFC 9728)
    status, hdrs, _ = _http_req(mcp_url, method="GET", headers={"Accept": "application/json, text/event-stream"}, timeout=10)
    www = hdrs.get("www-authenticate", "")
    prm_urls = []
    m_rm = re.search(r'resource_metadata="([^"]+)"', www)
    if m_rm:
        prm_urls.append(m_rm.group(1))
    path_clean = parsed.path.rstrip("/")
    if path_clean:
        prm_urls.append(f"{origin}/.well-known/oauth-protected-resource{path_clean}")
    prm_urls.append(f"{origin}/.well-known/oauth-protected-resource")

    for prm_u in prm_urls:
        st, _, raw = _http_req(prm_u, timeout=8)
        if st == 200:
            try:
                prm = json.loads(raw.decode("utf-8", "replace"))
                as_list = prm.get("authorization_servers") or []
                if as_list and isinstance(as_list[0], str):
                    auth_server_url = as_list[0].rstrip("/")
                    break
            except Exception:
                pass

    # 2. Fetch OAuth Authorization Server Metadata (RFC 8414) or OpenID Connect discovery
    as_parsed = urllib.parse.urlparse(auth_server_url)
    as_origin = f"{as_parsed.scheme}://{as_parsed.netloc}"
    as_path = as_parsed.path.rstrip("/")
    as_cands = [
        f"{as_origin}/.well-known/oauth-authorization-server{as_path}",
        f"{as_origin}/.well-known/oauth-authorization-server",
        f"{as_origin}/.well-known/openid-configuration{as_path}",
        f"{as_origin}/.well-known/openid-configuration",
    ]
    for u in as_cands:
        st, _, raw = _http_req(u, timeout=8)
        if st == 200:
            try:
                meta = json.loads(raw.decode("utf-8", "replace"))
                if meta.get("authorization_endpoint") and meta.get("token_endpoint"):
                    return meta
            except Exception:
                pass
    raise RuntimeError(f"Provedor OAuth não expôs metadados RFC 8414/9728 em {origin}.")


def start_oauth_flow(server_id: str, callback_origin: str = "http://127.0.0.1:7777") -> dict[str, Any]:
    with _STORE_LOCK:
        items = _load_raw_store()
        srv = next((s for s in items if s["id"] == server_id), None)
        if not srv:
            raise KeyError("Conector MCP não encontrado.")
        if srv.get("transport") not in ("http", "sse") or not srv.get("url"):
            raise ValueError("OAuth 2.1 só se aplica a servidores MCP remotos HTTP/SSE.")
        mcp_url = srv["url"]

    meta = _discover_oauth_metadata(mcp_url)
    redirect_uri = f"{callback_origin.rstrip('/')}/api/mcp/oauth/callback"

    client_info = srv.get("oauthClientInfo") or {}
    if not client_info.get("client_id"):
        reg_ep = meta.get("registration_endpoint")
        if not reg_ep:
            raise RuntimeError("Este servidor MCP exige Client ID manual (não suporta Dynamic Client Registration).")
        reg_body = json.dumps({
            "client_name": "Savia OS",
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        }).encode("utf-8")
        st, _, raw = _http_req(reg_ep, method="POST", headers={"Content-Type": "application/json"}, body=reg_body, timeout=12)
        if st not in (200, 201):
            raise RuntimeError(f"Falha no registro OAuth DCR (HTTP {st}): {raw.decode('utf-8', 'replace')[:180]}")
        client_info = json.loads(raw.decode("utf-8", "replace"))

    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    state = secrets.token_urlsafe(24)

    params: dict[str, str] = {
        "response_type": "code",
        "client_id": str(client_info["client_id"]),
        "redirect_uri": redirect_uri,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
    }
    scope = (srv.get("oauthScope") or "").strip()
    if scope:
        params["scope"] = scope

    auth_url = meta["authorization_endpoint"] + ("&" if "?" in meta["authorization_endpoint"] else "?") + urllib.parse.urlencode(params)

    with _STORE_LOCK:
        items = _load_raw_store()
        for s in items:
            if s["id"] == server_id:
                s["oauthClientInfo"] = client_info
                s["oauthMeta"] = {
                    "token_endpoint": meta.get("token_endpoint", ""),
                    "authorization_endpoint": meta.get("authorization_endpoint", ""),
                }
                s["oauthCodeVerifier"] = verifier
                s["oauthRedirectUrl"] = redirect_uri
                s["updatedAt"] = _now_iso()
        _save_raw_store(items)

    with _OAUTH_LOCK:
        now_t = time.time()
        for k in [k for k, v in _PENDING_OAUTH.items() if now_t - v["ts"] > OAUTH_TTL_S]:
            _PENDING_OAUTH.pop(k, None)
        _PENDING_OAUTH[state] = {"server_id": server_id, "redirect_uri": redirect_uri, "ts": now_t}

    return {"authUrl": auth_url, "state": state, "redirectUri": redirect_uri}


def complete_oauth_callback(code: str, state: str) -> dict[str, Any]:
    with _OAUTH_LOCK:
        sess = _PENDING_OAUTH.pop(state, None)
    if not sess or time.time() - sess["ts"] > OAUTH_TTL_S:
        raise ValueError("Sessão OAuth expirada ou inválida. Clique em Conectar novamente.")
    server_id = sess["server_id"]
    with _STORE_LOCK:
        items = _load_raw_store()
        srv = next((s for s in items if s["id"] == server_id), None)
        if not srv:
            raise KeyError("Conector MCP não encontrado.")
        token_ep = (srv.get("oauthMeta") or {}).get("token_endpoint")
        client_id = (srv.get("oauthClientInfo") or {}).get("client_id")
        verifier = srv.get("oauthCodeVerifier") or ""
        redirect_uri = srv.get("oauthRedirectUrl") or sess["redirect_uri"]

    form = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "code_verifier": verifier,
    }).encode("utf-8")
    st, _, raw = _http_req(token_ep, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}, body=form, timeout=15)
    if st not in (200, 201):
        raise RuntimeError(f"Falha ao trocar código OAuth (HTTP {st}): {raw.decode('utf-8', 'replace')[:200]}")
    tok_data = json.loads(raw.decode("utf-8", "replace"))
    if not tok_data.get("access_token"):
        raise RuntimeError("Provedor OAuth não retornou access_token.")

    exp_iso = ""
    if tok_data.get("expires_in"):
        try:
            exp_ts = time.time() + int(tok_data["expires_in"])
            exp_iso = datetime.fromtimestamp(exp_ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception:
            pass

    with _STORE_LOCK:
        items = _load_raw_store()
        for s in items:
            if s["id"] == server_id:
                s["oauthTokens"] = tok_data
                s["oauthExpiresAt"] = exp_iso
                s["enabled"] = True
                s["lastError"] = ""
                s["updatedAt"] = _now_iso()
        _save_raw_store(items)

    res = test_and_discover_tools(server_id)
    return {"serverId": server_id, "serverName": res.get("serverName", server_id), "toolsCount": res.get("toolsCount", 0), "ok": res.get("ok", True)}


def _build_auth_headers(srv: dict[str, Any]) -> dict[str, str]:
    hdrs: dict[str, str] = {}
    mode = srv.get("authMode", "none")
    if mode == "bearer" and srv.get("bearerToken"):
        hdrs["Authorization"] = f"Bearer {srv['bearerToken']}"
    elif mode == "oauth":
        tok = (srv.get("oauthTokens") or {}).get("access_token")
        if tok:
            hdrs["Authorization"] = f"Bearer {tok}"
    elif mode == "basic":
        raw = f"{srv.get('basicUsername', '')}:{srv.get('basicPassword', '')}".encode("utf-8")
        hdrs["Authorization"] = "Basic " + base64.b64encode(raw).decode("ascii")
    elif mode == "headers" and isinstance(srv.get("headers"), dict):
        hdrs.update({str(k): str(v) for k, v in srv["headers"].items()})
    return hdrs


# -------------------- Real MCP Protocol Transport Clients --------------------

def _parse_mcp_http_response(ctype: str, raw: bytes) -> dict[str, Any]:
    txt = raw.decode("utf-8", "replace").strip()
    if "event-stream" in (ctype or "").lower() or txt.startswith("event:") or txt.startswith("data:"):
        last_json = None
        for line in txt.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload and payload != "[DONE]":
                    try:
                        obj = json.loads(payload)
                        if isinstance(obj, dict) and ("result" in obj or "error" in obj):
                            last_json = obj
                    except Exception:
                        pass
        if last_json is not None:
            return last_json
    return json.loads(txt) if txt else {}


def _mcp_http_session_call(srv: dict[str, Any], method: str, params: dict[str, Any] | None = None, timeout: int = CALL_TIMEOUT_S) -> Any:
    url = validate_mcp_url(srv.get("url", ""), bool(srv.get("allowLocalhost")))
    base_hdrs = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": MCP_PROTOCOL_VERSION,
        **_build_auth_headers(srv),
    }

    # 1. initialize
    init_body = json.dumps({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {
            "protocolVersion": MCP_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "Savia OS", "version": "0.1.0"},
        },
    }).encode("utf-8")
    st, rh, raw = _http_req(url, method="POST", headers=base_hdrs, body=init_body, timeout=CONNECT_TIMEOUT_S)
    if st == 401:
        raise RuntimeError("Não autorizado (HTTP 401). Conecte via OAuth ou verifique seu Token.")
    if st >= 400:
        raise RuntimeError(f"Erro MCP HTTP {st}: {raw.decode('utf-8', 'replace')[:220]}")
    sess_id = rh.get("mcp-session-id")
    if sess_id:
        base_hdrs["Mcp-Session-Id"] = sess_id

    # 2. notifications/initialized (best effort)
    notif = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode("utf-8")
    _http_req(url, method="POST", headers=base_hdrs, body=notif, timeout=6)

    # 3. actual RPC call
    req_body = json.dumps({"jsonrpc": "2.0", "id": 2, "method": method, "params": params or {}}).encode("utf-8")
    st2, rh2, raw2 = _http_req(url, method="POST", headers=base_hdrs, body=req_body, timeout=timeout)
    if st2 >= 400:
        raise RuntimeError(f"Falha MCP {method} (HTTP {st2}): {raw2.decode('utf-8', 'replace')[:220]}")
    parsed = _parse_mcp_http_response(rh2.get("content-type", ""), raw2)
    if "error" in parsed:
        err = parsed["error"]
        raise RuntimeError(f"Erro MCP: {err.get('message', err) if isinstance(err, dict) else err}")
    return parsed.get("result", {})


def _mcp_stdio_session_call(srv: dict[str, Any], method: str, params: dict[str, Any] | None = None, timeout: int = CALL_TIMEOUT_S) -> Any:
    cmd = str(srv.get("command") or "").strip()
    args = [str(a) for a in (srv.get("args") or [])]
    if not cmd or FORBIDDEN_CMD_RE.search(cmd):
        raise ValueError("Comando Stdio inválido.")
    env = {
        "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
        "HOME": str(HOME),
        "LANG": "C.UTF-8",
        "TERM": "dumb",
    }
    for k, v in (srv.get("env") or {}).items():
        if str(k).strip():
            env[str(k).strip()] = str(v)

    proc = subprocess.Popen(
        [cmd, *args],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, text=True, bufsize=1,
    )
    try:
        def _send(obj: dict[str, Any]) -> None:
            assert proc.stdin is not None
            proc.stdin.write(json.dumps(obj) + "\n")
            proc.stdin.flush()

        def _recv_id(target_id: int, deadline: float) -> dict[str, Any]:
            assert proc.stdout is not None
            import select
            while time.monotonic() < deadline:
                rem = max(0.1, deadline - time.monotonic())
                ready, _, _ = select.select([proc.stdout], [], [], min(rem, 0.5))
                if not ready:
                    if proc.poll() is not None:
                        err = (proc.stderr.read() if proc.stderr else "")[:260]
                        raise RuntimeError(f"Servidor Stdio encerrou inesperadamente: {err}")
                    continue
                line = proc.stdout.readline()
                if not line:
                    continue
                line = line.strip()
                if not line.startswith("{"):
                    continue
                try:
                    msg = json.loads(line)
                    if msg.get("id") == target_id:
                        return msg
                except Exception:
                    continue
            raise TimeoutError(f"Timeout aguardando resposta MCP Stdio ({method}).")

        dl = time.monotonic() + timeout
        _send({
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "Savia OS", "version": "0.1.0"},
            },
        })
        init_res = _recv_id(1, min(dl, time.monotonic() + CONNECT_TIMEOUT_S))
        if "error" in init_res:
            raise RuntimeError(f"Erro initialize Stdio: {init_res['error']}")
        _send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        _send({"jsonrpc": "2.0", "id": 2, "method": method, "params": params or {}})
        res = _recv_id(2, dl)
        if "error" in res:
            err = res["error"]
            raise RuntimeError(f"Erro MCP Stdio: {err.get('message', err) if isinstance(err, dict) else err}")
        return res.get("result", {})
    finally:
        try:
            proc.terminate()
            proc.wait(timeout=1.5)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def _mcp_rpc(srv: dict[str, Any], method: str, params: dict[str, Any] | None = None, timeout: int = CALL_TIMEOUT_S) -> Any:
    tr = srv.get("transport", "http")
    if tr == "stdio":
        return _mcp_stdio_session_call(srv, method, params, timeout=timeout)
    return _mcp_http_session_call(srv, method, params, timeout=timeout)


def test_and_discover_tools(server_id: str) -> dict[str, Any]:
    with _STORE_LOCK:
        items = _load_raw_store()
        srv = next((s for s in items if s["id"] == server_id), None)
        if not srv:
            raise KeyError("Conector MCP não encontrado.")
        srv_copy = json.loads(json.dumps(srv))

    t0 = time.monotonic()
    try:
        res = _mcp_rpc(srv_copy, "tools/list", {}, timeout=CONNECT_TIMEOUT_S)
        raw_tools = res.get("tools") if isinstance(res, dict) else []
        tools: list[dict[str, Any]] = []
        for t in (raw_tools or [])[:120]:
            tname = str(t.get("name") or "").strip()
            if not tname:
                continue
            ann = t.get("annotations") if isinstance(t.get("annotations"), dict) else {}
            tools.append({
                "name": tname,
                "description": str(t.get("description") or "")[:240],
                "readOnlyHint": ann.get("readOnlyHint"),
                "destructiveHint": ann.get("destructiveHint"),
                "inferredWrite": is_mcp_tool_write(tname, ann),
                "inputSchema": t.get("inputSchema") if isinstance(t.get("inputSchema"), dict) else {},
            })
        latency = int((time.monotonic() - t0) * 1000)
        with _STORE_LOCK:
            items = _load_raw_store()
            for s in items:
                if s["id"] == server_id:
                    s["verified"] = True
                    s["tools"] = tools
                    s["lastLatencyMs"] = latency
                    s["lastTestedAt"] = _now_iso()
                    s["lastError"] = ""
                    s["updatedAt"] = _now_iso()
            _save_raw_store(items)
        return {"ok": True, "serverId": server_id, "serverName": srv_copy["name"], "toolsCount": len(tools), "latencyMs": latency, "tools": tools}
    except Exception as e:
        err_msg = str(e)[:280]
        with _STORE_LOCK:
            items = _load_raw_store()
            for s in items:
                if s["id"] == server_id:
                    s["verified"] = False
                    s["lastTestedAt"] = _now_iso()
                    s["lastError"] = err_msg
                    s["updatedAt"] = _now_iso()
            _save_raw_store(items)
        return {"ok": False, "serverId": server_id, "serverName": srv_copy["name"], "error": err_msg, "toolsCount": 0}


def call_tool(server_id: str, tool_name: str, arguments: dict[str, Any] | None = None, bypass_review: bool = False) -> dict[str, Any]:
    with _STORE_LOCK:
        items = _load_raw_store()
        srv = next((s for s in items if s["id"] == server_id), None)
        if not srv:
            return {"ok": False, "error": f"Conector MCP '{server_id}' não encontrado."}
        if not srv.get("enabled", True):
            return {"ok": False, "error": f"Conector MCP '{srv['name']}' está desativado."}
        srv_copy = json.loads(json.dumps(srv))

    tool_meta = next((t for t in (srv_copy.get("tools") or []) if t.get("name") == tool_name), None)
    inferred_write = tool_meta["inferredWrite"] if tool_meta is not None else is_mcp_tool_write(tool_name)
    pmode = srv_copy.get("permissionMode", "request_review")

    if inferred_write:
        if pmode == "read_only":
            return {"ok": False, "blocked": True, "error": f"A ferramenta '{tool_name}' é de escrita e o conector '{srv_copy['name']}' está em Somente Leitura."}
        if pmode == "request_review" and not bypass_review:
            return {
                "ok": False,
                "needs_approval": True,
                "serverId": server_id,
                "serverName": srv_copy["name"],
                "toolName": tool_name,
                "arguments": arguments or {},
                "error": f"Confirmação necessária para executar '{tool_name}' em '{srv_copy['name']}' (modo Pedir Revisão).",
            }

    t0 = time.monotonic()
    try:
        res = _mcp_rpc(srv_copy, "tools/call", {"name": tool_name, "arguments": arguments or {}}, timeout=CALL_TIMEOUT_S)
        ms = int((time.monotonic() - t0) * 1000)
        blocks = res.get("content") if isinstance(res, dict) else None
        if isinstance(blocks, list):
            texts = []
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "text":
                    texts.append(str(b.get("text") or ""))
                else:
                    texts.append(json.dumps(b, ensure_ascii=False))
            out_txt = "\n".join(texts).strip()
        else:
            out_txt = json.dumps(res, ensure_ascii=False, indent=2)
        if len(out_txt) > MAX_OUTPUT_CHARS:
            out_txt = out_txt[:MAX_OUTPUT_CHARS] + "\n… [saída truncada]"
        return {"ok": not bool(res.get("isError") if isinstance(res, dict) else False), "text": out_txt, "ms": ms, "serverName": srv_copy["name"], "toolName": tool_name}
    except Exception as e:
        return {"ok": False, "error": str(e)[:320], "serverName": srv_copy["name"], "toolName": tool_name}


def build_chat_tools_prompt(enabled_ids: list[str] | None = None) -> str:
    """Retorna resumo enxuto das ferramentas MCP conectadas para o assistente Savia chamar sob demanda."""
    srvs = _load_raw_store()
    lines: list[str] = []
    for s in srvs:
        if not s.get("enabled", True):
            continue
        is_conn = bool((s.get("oauthTokens") or {}).get("access_token")) if s.get("authMode") == "oauth" else bool(s.get("verified"))
        if not is_conn:
            continue
        if enabled_ids is not None:
            if s["id"] not in enabled_ids:
                continue
        elif s.get("scope", "global") != "global":
            continue
        tools = s.get("tools") or []
        if not tools:
            continue
        pmode = s.get("permissionMode", "request_review")
        for t in tools[:18]:
            if pmode == "read_only" and t.get("inferredWrite"):
                continue
            tag = "escrita" if t.get("inferredWrite") else "leitura"
            desc = (t.get("description") or "").replace("\n", " ")[:90]
            lines.append(f"- mcp:{s['id']}/{t['name']} ({tag}) — {desc}")
    if not lines:
        return ""
    return (
        "\nFERRAMENTAS MCP EXTERNAS CONECTADAS (use quando o usuário pedir algo desses serviços):\n"
        + "\n".join(lines[:40])
        + "\nPara chamar uma ferramenta MCP, responda apenas com uma linha: [AÇÃO: mcp | server_id/tool_name | {\"param\": \"valor\"}]\n"
    )


def render_oauth_callback_html(ok: bool, title: str, subtitle: str) -> str:
    accent = "#16a34a" if ok else "#dc2626"
    badge = "Conectado ao Savia" if ok else "Erro na autorização"
    e = lambda x: str(x).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8" /><meta name="viewport" content="width=device-width,initial-scale=1" />
<title>Conector MCP — Savia</title><link rel="icon" href="/icons/savia.svg" />
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{font-family:"Inter",system-ui,sans-serif;background:#111114;color:#f4f4f5;display:flex;align-items:center;justify-content:center;min-height:100vh;padding:24px}}
.bar{{position:fixed;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,#e55935 0%,#f4a158 100%)}}
.card{{max-width:440px;width:100%;background:#17171b;border:1px solid #2b2b33;border-radius:16px;padding:30px;text-align:center;box-shadow:0 24px 60px rgba(0,0,0,.45)}}
.logo{{width:44px;height:44px;margin:0 auto 14px;display:block}}
.pill{{display:inline-block;font-size:11.5px;font-weight:600;color:{accent};background:{accent}22;padding:4px 12px;border-radius:999px;margin-bottom:12px}}
h1{{font-size:18px;font-weight:600;margin-bottom:8px}}
p{{font-size:13px;color:#a1a1aa;line-height:1.5;margin-bottom:16px}}
.hint{{font-size:11.5px;color:#71717a}}
</style></head>
<body><div class="bar"></div><div class="card">
<img class="logo" src="/icons/savia.svg" alt="Savia" />
<div class="pill">{e(badge)}</div>
<h1>{e(title)}</h1>
<p>{e(subtitle)}</p>
<div class="hint">Você já pode fechar esta aba e voltar para o Savia.</div>
</div>
<script>{"setTimeout(()=>{try{window.close()}catch{}},1800);" if ok else ""}</script>
</body></html>"""
