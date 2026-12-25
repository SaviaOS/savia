#!/usr/bin/env python3
"""Savia OS Reactive Notification Inbox & Contacts Registry (100% local private vault).

Fluxo reativo:
  1. Apps logados (WhatsApp Web, Slack, Gmail, Instagram, Telegram, Discord...) disparam notificacao Linux (D-Bus).
  2. savia-notifyd intercepta org.freedesktop.Notifications e envia POST /api/inbox/ingest.
  3. savia_inbox cadastra/atualiza o contato automaticamente em ~/.config/saviaos/inbox_contacts.json (chmod 600).
  4. Conforme a politica do contato ('semi' | 'auto' | 'ignore'), gera rascunho de resposta reativo via LLM local/Mesh.
  5. Ao aprovar no modo semi-automatico, copia a resposta para o clipboard Wayland (wl-copy) e foca a janela do app.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

HOME = Path.home()
CFG_DIR = HOME / ".config/saviaos"
CONTACTS_PATH = CFG_DIR / "inbox_contacts.json"
MESSAGES_PATH = CFG_DIR / "inbox_messages.json"
INBOX_LOCK = threading.RLock()

CHANNELS = {
    "whatsapp": {"label": "WhatsApp", "color": "#22c55e", "window_hints": ["whatsapp", "chromium", "chrome"]},
    "slack": {"label": "Slack", "color": "#a855f7", "window_hints": ["slack", "chromium", "chrome"]},
    "gmail": {"label": "Gmail", "color": "#ef4444", "window_hints": ["gmail", "mail", "chromium", "chrome"]},
    "instagram": {"label": "Instagram", "color": "#ec4899", "window_hints": ["instagram", "chromium", "chrome"]},
    "telegram": {"label": "Telegram", "color": "#38bdf8", "window_hints": ["telegram", "chromium", "chrome"]},
    "discord": {"label": "Discord", "color": "#6366f1", "window_hints": ["discord", "chromium", "chrome"]},
    "other": {"label": "Outros", "color": "#f4a158", "window_hints": ["chromium", "chrome"]},
}

IGNORED_SYSTEM_APPS = {
    "savia", "saviaos", "aios", "savia-notifyd", "networkmanager", "nm-applet",
    "volume", "pipewire", "wireplumber", "systemd", "upower", "power",
}

CHANNEL_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("whatsapp", re.compile(r"whatsapp|web\.whatsapp\.com|wa\.me", re.I)),
    ("slack", re.compile(r"\bslack\b|app\.slack\.com|slack\.com", re.I)),
    ("gmail", re.compile(r"\bgmail\b|mail\.google\.com|google\s+mail|thunderbird|geary", re.I)),
    ("instagram", re.compile(r"instagram|instagram\.com", re.I)),
    ("telegram", re.compile(r"telegram|web\.telegram\.org", re.I)),
    ("discord", re.compile(r"discord|discord\.com", re.I)),
]


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _read_json(path: Path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _write_private_json(path: Path, data) -> None:
    CFG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, path)


def _strip_markup(text: str) -> str:
    if not text:
        return ""
    clean = re.sub(r"<[^>]+>", "", str(text))
    return re.sub(r"\s+", " ", clean).strip()


def _fix_mojibake(text: str) -> str:
    if not text:
        return ""
    # Corrige trechos UTF-8 decodificados como cp1252/latin-1 (ex: "ðŸ˜‰" -> "😉") sem quebrar acentos PT-BR validos.
    def _rep(m: re.Match) -> str:
        chunk = m.group(0)
        for enc in ("cp1252", "latin-1"):
            try:
                fixed = chunk.encode(enc).decode("utf-8")
                if fixed and fixed != chunk:
                    return fixed
            except Exception:
                continue
        return chunk

    out = re.sub(
        r"(?:[\xc2-\xf4][\x80-\xbf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013-\u203a\u20ac\u2122]+)+",
        _rep,
        str(text),
    )
    if any(seq in out for seq in ("Ã", "Â", "ðŸ", "â€")):
        for enc in ("cp1252", "latin-1"):
            try:
                fixed = out.encode(enc).decode("utf-8")
                if fixed:
                    return fixed
            except Exception:
                continue
    return out


def clean_selected_chat_text(raw: str) -> str:
    """Limpa horarios soltos (10:48, 10) e ruido de copia do WhatsApp/Slack/Instagram."""
    lines = []
    for ln in str(raw or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if re.fullmatch(r"\d{1,2}:\d{2}(?:\s*[AP]M)?", s, re.I):
            continue
        if re.fullmatch(r"\d{1,2}", s):
            continue
        # Remove timestamp grudado no fim da linha (ex: "ola como tu esta 10:48")
        s = re.sub(r"\s+\d{1,2}:\d{2}(?:\s*[AP]M)?$", "", s, flags=re.I).strip()
        if s:
            lines.append(s)
    return "\n".join(lines)[:1200]


def fast_local_ollama_reply(
    user_prompt: str,
    sys_prompt: str,
    ollama_url: str = "http://127.0.0.1:11434",
    temperature: float = 0.45,
    num_predict: int = 64,
) -> tuple[bool, str, str]:
    """Inferencia curta e rapida direto no Ollama local ja quente em RAM (sem pensar/CoT nem consulta pesada)."""
    import urllib.request
    model = ""
    try:
        with urllib.request.urlopen(f"{ollama_url.rstrip('/')}/api/ps", timeout=1.5) as r:
            ps = json.loads(r.read().decode("utf-8", "replace"))
            models = ps.get("models") or []
            if models:
                model = str(models[0].get("name") or "")
    except Exception:
        pass
    if not model:
        try:
            with urllib.request.urlopen(f"{ollama_url.rstrip('/')}/api/tags", timeout=1.5) as r:
                tags = json.loads(r.read().decode("utf-8", "replace"))
                models = sorted(tags.get("models") or [], key=lambda m: int(m.get("size", 0)))
                if models:
                    model = str(models[0].get("name") or "")
        except Exception:
            pass
    if not model:
        return False, "", ""
    payload = {
        "model": model,
        "stream": False,
        "keep_alive": "15m",
        "messages": [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "options": {
            "num_predict": num_predict,
            "num_ctx": 1024,
            "temperature": temperature,
            "top_p": 0.88,
            "repeat_penalty": 1.12,
        },
    }
    if any(k in model.lower() for k in ("qwen3", "deepseek-r1", "qwq")):
        payload["think"] = False
    try:
        req = urllib.request.Request(
            f"{ollama_url.rstrip('/')}/api/chat",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=25) as r:
            res = json.loads(r.read().decode("utf-8", "replace"))
        txt = ((res.get("message") or {}).get("content") or "").strip()
        txt = re.sub(r"<think>[\s\S]*?</think>", "", txt).strip()
        txt = _fix_mojibake(txt).strip().strip('"').strip("'").strip()
        txt = re.sub(r"^(?:Resposta|Rascunho|Coment[áa]rio|Draft|Reply|Comment|Você|Voce|Eu)\s*:\s*", "", txt, flags=re.I).strip()
        if txt:
            return True, txt, f"local:{model}"
    except Exception:
        pass
    return False, "", ""


def _detect_msg_lang(text: str, fallback_code: str = "pt-BR") -> str:
    s = str(text or "")
    low = s.lower()
    words = set(re.findall(r"[a-zà-ÿ']+", low))

    pt_words = {
        "voce", "você", "tu", "eu", "ele", "ela", "nos", "nós", "eles", "isso", "aquilo",
        "aqui", "hoje", "amanha", "amanhã", "sim", "nao", "não", "pra", "pro", "com", "por",
        "sem", "mas", "mais", "muito", "tudo", "bem", "bom", "boa", "ola", "olá", "oi",
        "fala", "beleza", "valeu", "obrigado", "obrigada", "ta", "tá", "to", "tô", "vai",
        "vao", "vão", "certo", "certa", "empresa", "empresas", "quebrar", "como", "esta",
        "está", "estou", "que", "uma", "uns", "das", "dos", "pelo", "pela", "gente",
        "proposta", "consegue", "enviar", "hahaha", "kkk", "kkkk", "rsrs",
    }
    en_words = {
        "the", "and", "that", "have", "has", "had", "for", "not", "with", "you", "your",
        "this", "but", "his", "her", "from", "they", "their", "she", "he", "says", "said",
        "will", "would", "could", "should", "can", "was", "were", "are", "is", "been",
        "how", "what", "why", "when", "where", "who", "about", "after", "before", "over",
        "today", "tomorrow", "thanks", "please", "think", "going", "just", "very", "more",
        "retired", "fighter", "suffered", "permanent", "brain", "damage", "report", "news",
        "years", "says", "team", "work", "update", "send", "review",
    }
    es_words = {
        "hola", "cómo", "estás", "estas", "qué", "pero", "porque", "para", "gracias",
        "mañana", "también", "muy", "todo", "bien", "puedes", "quiero", "nosotros",
        "donde", "cuando", "quien", "siempre", "ahora",
    }

    pt_score = len(words & pt_words) * 2
    en_score = len(words & en_words) * 2
    es_score = len(words & es_words) * 2

    if re.search(r"[ãõç]", low):
        pt_score += 4
    if re.search(r"[ñ¿¡]", low):
        es_score += 4
    # Morfologia inglesa tipica (-ed, -ing, -tion, 's, 't)
    en_score += len(re.findall(r"\b[a-z]{3,}(?:ed|ing|tion|ment|ness)\b|\b[a-z]+(?:'s|'t|'re|'ve|'ll)\b", low))

    if en_score > pt_score and en_score > es_score and en_score >= 2:
        return "en"
    if pt_score > en_score and pt_score >= es_score and pt_score >= 2:
        return "pt"
    if es_score > pt_score and es_score > en_score and es_score >= 2:
        return "es"

    fb = (fallback_code or "pt-BR").lower()
    if fb.startswith("en"):
        return "en"
    if fb.startswith("es"):
        return "es"
    return "pt"


def _infer_content_mode(mode: str, channel: str, site: str, cleaned_text: str) -> str:
    m = (mode or "").strip().lower()
    if m in ("chat", "page"):
        return m
    if channel in ("whatsapp", "slack", "gmail", "instagram", "telegram", "discord"):
        return "chat"
    site_low = (site or "").lower()
    if any(k in site_low for k in ("whatsapp", "slack", "mail.google", "instagram", "telegram", "discord", "messenger", "teams")):
        return "chat"
    if site_low:
        return "page"
    # Sem site (ex: selecao avulsa): heuristica para manchete/artigo em 3a pessoa vs mensagem direta
    low = cleaned_text.lower()
    has_headline_cue = bool(re.search(
        r"\b(says he|says she|said he|said she|announces|announced|reports|reported|ufc|nba|nfl|ceo|minister|president|fighter|retired|suffered|according to|diz que|afirma que|anuncia|revela que)\b",
        low,
    ))
    has_chat_cue = bool(re.search(
        r"\b(oi|ol[áa]|e ai|e aí|fala|tu|vc|voc[êe]|hey|hi|hello|can you|consegue|me envia|hahaha|kkk)\b|\?",
        low,
    ))
    if has_headline_cue and not has_chat_cue:
        return "page"
    return "chat"


def _build_reply_sys_prompt(lang: str, channel_label: str, mode: str = "chat") -> str:
    if mode == "page":
        if lang == "en":
            return (
                "Write 1 casual, sharp take (1-2 short sentences, 12-24 words) in English reacting to the news/text below.\n"
                "- Stick strictly to facts in the text and refer to people mentioned in third person.\n"
                "- Sound like a smart friend commenting, not a press release, and end with a quick question or hook.\n"
                "- Return only the text itself."
            )
        if lang == "es":
            return (
                "Escribe 1 comentario casual e inteligente (1-2 frases, 12-24 palabras) en español sobre la noticia/texto.\n"
                "- Apégate solo a los hechos del texto y habla en tercera persona sobre los citados.\n"
                "- Suena como alguien real comentando y cierra con una pregunta corta. Devuelve solo el texto."
            )
        return (
            "Escreva 1 comentário casual e inteligente (1-2 frases, 12-24 palavras) em português brasileiro sobre a notícia/texto.\n"
            "- Atenha-se estritamente aos fatos do texto e fale em 3ª pessoa sobre quem é citado.\n"
            "- Soe como alguém real comentando (sem formalidade) e feche com 1 pergunta curta sobre o tema. Retorne apenas o texto."
        )

    if lang == "en":
        return (
            f"Write 1 casual, natural {channel_label} reply (1-2 short sentences, 10-22 words) in English.\n"
            "- Stick strictly to facts in the conversation below.\n"
            "- Reply directly to what they said and ask 1 short, relevant follow-up question.\n"
            "- Sound like a real person texting. Return only the message text."
        )
    if lang == "es":
        return (
            f"Escribe 1 respuesta natural de {channel_label} (1-2 frases cortas, 10-22 palabras) en español.\n"
            "- Usa solo los hechos presentes en la conversación.\n"
            "- Responde directo a lo que dijeron y cierra con 1 pregunta corta relevante. Devuelve solo el mensaje."
        )
    return (
        f"Escreva 1 resposta espontânea de {channel_label} (1-2 frases curtas, 10-22 palavras) em português brasileiro.\n"
        "- Use apenas os fatos presentes na conversa abaixo (se faltou contexto, pergunte direto).\n"
        "- Reaja ao assunto real que a pessoa trouxe e devolva 1 pergunta curta natural para continuar o papo.\n"
        "- Fale como brasileiro conversando no dia a dia, direto e natural. Retorne apenas a mensagem."
    )


def _find_matching_contact(chat_title: str, cleaned_text: str) -> dict | None:
    contacts = load_contacts()
    title_norm = re.sub(r"\s+", " ", (chat_title or "").strip().lower())
    if title_norm and len(title_norm) >= 2:
        for c in contacts:
            cname = re.sub(r"\s+", " ", (c.get("name") or "").strip().lower())
            if cname and (cname == title_norm or cname in title_norm or title_norm in cname):
                return c
    sample_lines = [ln.strip().lower() for ln in cleaned_text.splitlines() if len(ln.strip()) >= 8]
    if sample_lines:
        for m in load_messages()[:30]:
            mtext = (m.get("text") or "").lower()
            if any(sl in mtext or mtext in sl for sl in sample_lines if len(mtext) >= 8):
                cid = m.get("contact_id")
                found = next((c for c in contacts if c.get("id") == cid), None)
                if found:
                    return found
        for c in contacts[:40]:
            for h in (c.get("history") or [])[-8:]:
                htext = (h.get("text") or "").lower()
                if len(htext) >= 8 and any(sl in htext or htext in sl for sl in sample_lines):
                    return c
    return None


def quick_reply_from_selection(
    raw_text: str,
    llm_fn: Callable | None = None,
    locale_fn: Callable | None = None,
    instruction: str = "",
    chat_title: str = "",
    site: str = "",
    channel: str = "",
    recent_messages: list | None = None,
    previous_reply: str = "",
    prefer_llm_fn: bool = False,
    mode: str = "",
    page_snippet: str = "",
) -> dict:
    """Gera resposta natural, rapida e com base no contexto real da conversa ou pagina aberta."""
    cleaned = clean_selected_chat_text(raw_text)
    if not cleaned:
        return {"ok": False, "error": "Nenhum texto selecionado."}
    loc = locale_fn() if callable(locale_fn) else {"lang_code": "pt-BR", "lang_name": "Brazilian Portuguese"}

    ch_key = (channel or "").strip().lower()
    if ch_key not in CHANNELS:
        site_low = (site or "").lower()
        for cid, pat in CHANNEL_PATTERNS:
            if pat.search(site_low):
                ch_key = cid
                break
    eff_mode = _infer_content_mode(mode, ch_key, site, cleaned)
    ch_label = CHANNELS.get(ch_key, {}).get("label") or (site.strip() if site else "WhatsApp/chat")

    contact = _find_matching_contact(chat_title, cleaned) if eff_mode == "chat" else None
    effective_title = (chat_title or (contact.get("name") if contact else "") or "").strip()

    thread_lines: list[str] = []
    if eff_mode == "chat":
        if isinstance(recent_messages, list) and recent_messages:
            for item in recent_messages[-8:]:
                if isinstance(item, dict):
                    who = str(item.get("who") or ("Você" if item.get("mine") else (effective_title or "Contato"))).strip()[:40]
                    txt = clean_selected_chat_text(str(item.get("text") or ""))
                    if txt:
                        thread_lines.append(f"- {who}: {txt.replace(chr(10), ' / ')[:200]}")
                elif isinstance(item, str) and item.strip():
                    txt = clean_selected_chat_text(item)
                    if txt:
                        thread_lines.append(f"- {txt.replace(chr(10), ' / ')[:200]}")
        elif contact and contact.get("history"):
            for h in (contact.get("history") or [])[-6:]:
                who = "Você" if h.get("dir") == "out" else (contact.get("name") or "Contato")
                txt = str(h.get("text") or "").strip()
                if txt:
                    thread_lines.append(f"- {who}: {txt[:200]}")

    snippet_clean = re.sub(r"\s+", " ", str(page_snippet or "")).strip()[:650]
    detect_sample = cleaned + ("\n" + snippet_clean[:250] if snippet_clean else "")
    msg_lang = _detect_msg_lang(detect_sample, loc.get("lang_code", "pt-BR"))
    sys_prompt = _build_reply_sys_prompt(msg_lang, ch_label, mode=eff_mode)

    parts = []
    if eff_mode == "page":
        if msg_lang == "pt":
            if site:
                parts.append(f"Site: {site}")
            if effective_title:
                parts.append(f"Título: {effective_title}")
            if snippet_clean:
                parts.append(f"Contexto da matéria:\n{snippet_clean}")
            parts.append(f"Trecho selecionado:\n{cleaned}")
        else:
            if site:
                parts.append(f"Source: {site}")
            if effective_title:
                parts.append(f"Headline: {effective_title}")
            if snippet_clean:
                parts.append(f"Article context:\n{snippet_clean}")
            parts.append(f"Selected text:\n{cleaned}")
    else:
        if msg_lang == "pt":
            if effective_title:
                meta = effective_title
                if contact:
                    tags = [t for t in (contact.get("role_tag"), contact.get("tone")) if t and t not in ("novo", "natural")]
                    if tags:
                        meta += f" ({', '.join(tags)})"
                parts.append(f"Conversa com: {meta} ({ch_label})")
            if contact and contact.get("notes"):
                parts.append(f"Notas: {contact.get('notes')}")
            if thread_lines:
                parts.append("Mensagens recentes:\n" + "\n".join(thread_lines))
            parts.append(f"Responder a:\n{cleaned}")
        else:
            if effective_title:
                meta = effective_title
                if contact:
                    tags = [t for t in (contact.get("role_tag"), contact.get("tone")) if t and t not in ("novo", "natural")]
                    if tags:
                        meta += f" ({', '.join(tags)})"
                parts.append(f"Chat with: {meta} ({ch_label})")
            if contact and contact.get("notes"):
                parts.append(f"Notes: {contact.get('notes')}")
            if thread_lines:
                parts.append("Recent thread:\n" + "\n".join(thread_lines))
            parts.append(f"Reply to:\n{cleaned}")

    if previous_reply.strip():
        parts.append(
            f"Gere outra opção bem diferente de: \"{previous_reply.strip()}\""
            if msg_lang == "pt"
            else f"Write a different option from: \"{previous_reply.strip()}\""
        )
    if instruction.strip():
        parts.append(
            f"Direcionamento do usuário: {instruction.strip()}"
            if msg_lang == "pt"
            else f"User direction: {instruction.strip()}"
        )
    user_prompt = "\n\n".join(parts) + "\n"

    temp = 0.65 if previous_reply.strip() else 0.45
    t0 = time.monotonic()
    ok, draft, eng = False, "", ""

    if prefer_llm_fn and callable(llm_fn):
        try:
            ok2, t2, e2 = llm_fn(user_prompt, sys_prompt)
            if ok2 and t2:
                draft = _fix_mojibake(t2.strip().strip('"').strip("'").strip())
                draft = re.sub(r"^(?:Resposta|Rascunho|Coment[áa]rio|Draft|Reply|Comment|Você|Voce|Eu)\s*:\s*", "", draft, flags=re.I).strip()
                eng = e2 or "cloud"
                ok = bool(draft)
        except Exception:
            pass

    if not ok:
        ok, draft, eng = fast_local_ollama_reply(user_prompt, sys_prompt, temperature=temp, num_predict=64)

    if (not ok or not draft) and callable(llm_fn) and not prefer_llm_fn:
        try:
            ok2, t2, e2 = llm_fn(user_prompt, sys_prompt)
            if ok2 and t2:
                draft = _fix_mojibake(t2.strip().strip('"').strip("'").strip())
                draft = re.sub(r"^(?:Resposta|Rascunho|Coment[áa]rio|Draft|Reply|Comment|Você|Voce|Eu)\s*:\s*", "", draft, flags=re.I).strip()
                eng = e2 or "mesh"
                ok = bool(draft)
        except Exception:
            pass
    if not ok or not draft:
        draft = _fallback_draft({"name": effective_title}, cleaned, loc.get("lang_code", "pt-BR"))
        eng = "fallback"

    return {
        "ok": True,
        "selected": cleaned,
        "reply": draft,
        "engine": eng,
        "mode": eff_mode,
        "lang": msg_lang,
        "chat_title": effective_title,
        "context_messages": len(thread_lines) if eff_mode == "chat" else (1 if snippet_clean else 0),
        "ms": int((time.monotonic() - t0) * 1000),
    }


def load_contacts() -> list[dict]:
    with INBOX_LOCK:
        data = _read_json(CONTACTS_PATH, [])
        return data if isinstance(data, list) else []


def save_contacts(contacts: list[dict]) -> None:
    with INBOX_LOCK:
        _write_private_json(CONTACTS_PATH, contacts[:500])


def load_messages() -> list[dict]:
    with INBOX_LOCK:
        data = _read_json(MESSAGES_PATH, [])
        return data if isinstance(data, list) else []


def save_messages(messages: list[dict]) -> None:
    with INBOX_LOCK:
        _write_private_json(MESSAGES_PATH, messages[:200])


def classify_notification(app_name: str, summary: str, body: str, hints: dict | None = None, explicit_channel: str = "") -> dict | None:
    """Classifica notificacao Linux recebida via D-Bus em {channel, sender, thread, text, app_name}."""
    hints = hints or {}
    app_raw = (app_name or "").strip()
    sum_raw = _strip_markup(summary or "")
    body_lines = [l.strip() for l in str(body or "").splitlines() if l.strip()]
    desktop_entry = str(hints.get("desktop-entry") or hints.get("x-kde-origin-name") or "").strip()
    origin_hint = str(hints.get("origin") or hints.get("url") or "").strip()

    # Ignora barulho de sistema se nao for canal explicito
    if not explicit_channel and app_raw.lower() in IGNORED_SYSTEM_APPS:
        return None
    if not sum_raw and not body_lines:
        return None

    # Chromium frequentemente coloca o dominio na primeira ou ultima linha do body (ex: "web.whatsapp.com")
    domain_line = ""
    filtered_body_lines = []
    for ln in body_lines:
        if re.fullmatch(r"(?:https?://)?[a-z0-9.-]+\.[a-z]{2,}(?:/[^\s]*)?", ln, re.I):
            domain_line = ln
        else:
            filtered_body_lines.append(ln)
    clean_body = _strip_markup("\n".join(filtered_body_lines) if filtered_body_lines else "\n".join(body_lines))

    haystack = " ".join([explicit_channel, app_raw, desktop_entry, origin_hint, domain_line, sum_raw, clean_body[:160]])
    channel = explicit_channel.lower().strip() if explicit_channel.lower().strip() in CHANNELS else ""
    if not channel:
        for ch_id, pat in CHANNEL_PATTERNS:
            if pat.search(haystack):
                channel = ch_id
                break
    if not channel:
        channel = "other"

    sender = sum_raw or app_raw or "Desconhecido"
    thread = ""

    # Limpeza inteligente por canal
    if channel == "whatsapp":
        # Formatos comuns: "Maria Silva", "Projeto X: João", "WhatsApp · Maria"
        sender = re.sub(r"^WhatsApp\s*[-·:]\s*", "", sender, flags=re.I).strip()
        if ":" in sender and len(sender.split(":", 1)[0]) <= 40:
            grp, who = [p.strip() for p in sender.split(":", 1)]
            if who:
                thread, sender = grp, who
        elif ":" in clean_body and sender.lower() in ("whatsapp", "web.whatsapp.com"):
            who, msg = [p.strip() for p in clean_body.split(":", 1)]
            if who and msg:
                sender, clean_body = who, msg
    elif channel == "slack":
        # Formatos comuns: "New message from Ana", "#geral · Carlos", "Slack - Pedro"
        sender = re.sub(r"^Slack\s*[-·:]\s*", "", sender, flags=re.I).strip()
        m_from = re.match(r"^(?:New\s+(?:direct\s+)?message\s+from|Nova\s+mensagem\s+de)\s+(.+)$", sender, re.I)
        if m_from:
            sender = m_from.group(1).strip()
        elif " · " in sender:
            left, right = [p.strip() for p in sender.split(" · ", 1)]
            if left.startswith("#"):
                thread, sender = left, right
    elif channel == "instagram":
        sender = re.sub(r"^Instagram\s*[-·:]\s*", "", sender, flags=re.I).strip()
        m_ig = re.match(r"^(@?[\w.]+)\s+(?:sent you a message|enviou uma mensagem|respondeu|comentou).*$", sender, re.I)
        if m_ig:
            sender = m_ig.group(1).strip()
        elif sender.lower() == "instagram" and clean_body:
            m_ig2 = re.match(r"^(@?[\w.]+)\s*[:\-]\s*(.+)$", clean_body)
            if m_ig2:
                sender, clean_body = m_ig2.group(1).strip(), m_ig2.group(2).strip()
    elif channel == "gmail":
        sender = re.sub(r"^Gmail\s*[-·:]\s*", "", sender, flags=re.I).strip()
        if " - " in sender:
            who, subj = [p.strip() for p in sender.split(" - ", 1)]
            if who:
                sender, thread = who, subj

    sender = sender[:80].strip() or "Desconhecido"
    text = clean_body or sum_raw

    return {
        "channel": channel,
        "sender": sender,
        "thread": thread[:80],
        "text": text[:2000],
        "app_name": app_raw or CHANNELS[channel]["label"],
        "origin": domain_line or origin_hint or desktop_entry,
    }


def _contact_key(channel: str, name: str) -> str:
    norm_name = re.sub(r"\s+", " ", (name or "").strip().lower())
    return f"{channel.lower()}::{norm_name}"


def upsert_contact_from_event(ev: dict) -> tuple[dict, bool]:
    """Cadastra automaticamente quem mandou mensagem ou atualiza o contato existente."""
    with INBOX_LOCK:
        contacts = load_contacts()
        key = _contact_key(ev["channel"], ev["sender"])
        existing = next((c for c in contacts if c.get("key") == key), None)
        now = _now_iso()
        if existing is None:
            contact = {
                "id": "ct-" + uuid.uuid4().hex[:8],
                "key": key,
                "name": ev["sender"],
                "channel": ev["channel"],
                "handle": ev.get("thread") or "",
                "policy": "semi",       # 'semi' (padrao) | 'auto' | 'ignore'
                "role_tag": "novo",     # novo | cliente | time | vip | pessoal
                "tone": "natural",      # natural | direto | formal | amigavel
                "notes": "",
                "auto_registered": True,
                "message_count": 1,
                "created_at": now,
                "last_seen": now,
                "history": [{"dir": "in", "text": ev["text"][:400], "at": now}],
            }
            contacts.insert(0, contact)
            save_contacts(contacts)
            return contact, True

        existing["last_seen"] = now
        existing["message_count"] = int(existing.get("message_count", 0)) + 1
        hist = existing.get("history") if isinstance(existing.get("history"), list) else []
        hist.append({"dir": "in", "text": ev["text"][:400], "at": now})
        existing["history"] = hist[-14:]
        # Move para o topo (mais recente)
        contacts = [existing] + [c for c in contacts if c.get("id") != existing.get("id")]
        save_contacts(contacts)
        return existing, False


def save_or_update_contact(payload: dict) -> dict:
    with INBOX_LOCK:
        contacts = load_contacts()
        cid = str(payload.get("id") or "").strip()
        name = str(payload.get("name") or "").strip()
        channel = str(payload.get("channel") or "whatsapp").strip().lower()
        if channel not in CHANNELS:
            channel = "other"
        if not name:
            return {"ok": False, "error": "Nome do contato é obrigatório."}
        policy = str(payload.get("policy") or "semi").strip().lower()
        if policy not in ("semi", "auto", "ignore"):
            policy = "semi"
        role_tag = str(payload.get("role_tag") or "novo").strip()[:30]
        tone = str(payload.get("tone") or "natural").strip()[:30]
        handle = str(payload.get("handle") or "").strip()[:120]
        notes = str(payload.get("notes") or "").strip()[:600]
        now = _now_iso()

        target = next((c for c in contacts if c.get("id") == cid), None) if cid else None
        if target is None:
            key = _contact_key(channel, name)
            target = next((c for c in contacts if c.get("key") == key), None)

        if target is None:
            target = {
                "id": "ct-" + uuid.uuid4().hex[:8],
                "key": _contact_key(channel, name),
                "name": name,
                "channel": channel,
                "handle": handle,
                "policy": policy,
                "role_tag": role_tag,
                "tone": tone,
                "notes": notes,
                "auto_registered": False,
                "message_count": 0,
                "created_at": now,
                "last_seen": now,
                "history": [],
            }
            contacts.insert(0, target)
        else:
            target["name"] = name
            target["channel"] = channel
            target["key"] = _contact_key(channel, name)
            target["handle"] = handle
            target["policy"] = policy
            target["role_tag"] = role_tag
            target["tone"] = tone
            target["notes"] = notes
        save_contacts(contacts)
        return {"ok": True, "contact": target}


def delete_contact(cid: str) -> dict:
    with INBOX_LOCK:
        contacts = load_contacts()
        nxt = [c for c in contacts if c.get("id") != cid]
        if len(nxt) == len(contacts):
            return {"ok": False, "error": "Contato não encontrado."}
        save_contacts(nxt)
        return {"ok": True}


def _fallback_draft(contact: dict, msg_text: str, lang_code: str) -> str:
    name = (contact.get("name") or "").split()[0] if contact.get("name") else ""
    greet = f"Oi {name}," if lang_code.startswith("pt") else (f"Hi {name}," if lang_code.startswith("en") else f"Hola {name},")
    if lang_code.startswith("en"):
        return f"{greet} thanks for reaching out! I just received your message and will get back to you with the full details shortly."
    if lang_code.startswith("es"):
        return f"{greet} ¡gracias por escribir! Acabo de recibir tu mensaje y te respondo con los detalles en breve."
    return f"{greet} obrigado pela mensagem! Acabei de ver por aqui e já te retorno com os detalhes."


def generate_reply_draft(
    msg_id: str,
    llm_fn: Callable | None,
    locale_fn: Callable | None,
    instruction: str = "",
) -> dict:
    """Gera rascunho contextualizado usando o perfil + historico do contato."""
    with INBOX_LOCK:
        messages = load_messages()
        msg = next((m for m in messages if m.get("id") == msg_id), None)
        if not msg:
            return {"ok": False, "error": "Mensagem não encontrada."}
        contacts = load_contacts()
        contact = next((c for c in contacts if c.get("id") == msg.get("contact_id")), None) or {
            "name": msg.get("sender", ""),
            "channel": msg.get("channel", "other"),
            "role_tag": "novo",
            "tone": "natural",
            "notes": "",
            "history": [],
        }
        msg["draft_status"] = "generating"
        save_messages(messages)

    loc = locale_fn() if callable(locale_fn) else {"lang_code": "pt-BR", "lang_name": "Brazilian Portuguese", "locale": "pt_BR.UTF-8"}
    lang_name = loc.get("lang_name", "Brazilian Portuguese")
    lang_code = loc.get("lang_code", "pt-BR")

    hist_lines = []
    for h in (contact.get("history") or [])[-6:]:
        who = contact.get("name") if h.get("dir") == "in" else "Você"
        hist_lines.append(f"- {who}: {h.get('text', '')}")
    hist_block = "\n".join(hist_lines) if hist_lines else "(primeira interação)"

    ch_label = CHANNELS.get(msg.get("channel", "other"), CHANNELS["other"])["label"]
    msg_lang = _detect_msg_lang(f"{msg.get('text', '')}\n{hist_block}", lang_code)
    sys_prompt = _build_reply_sys_prompt(msg_lang, ch_label)
    user_prompt = (
        f"Canal: {ch_label} | Conversa com: {contact.get('name')} ({contact.get('role_tag', 'novo')}, tom: {contact.get('tone', 'natural')})\n"
        f"Notas sobre o contato: {contact.get('notes') or '-'}\n"
        f"Histórico recente:\n{hist_block}\n\n"
        f"Última mensagem para responder agora:\n{msg.get('text', '')}\n"
    )
    if instruction.strip():
        user_prompt += f"\nDirecionamento do usuário: {instruction.strip()}\n"

    draft = ""
    engine_used = "fallback"
    ok_fast, txt_fast, eng_fast = fast_local_ollama_reply(user_prompt, sys_prompt, temperature=0.45, num_predict=64)
    if ok_fast and txt_fast:
        draft, engine_used = txt_fast, eng_fast
    elif callable(llm_fn):
        try:
            ok, text, eng = llm_fn(user_prompt, sys_prompt)
            if ok and text and text.strip():
                draft = _fix_mojibake(text.strip().strip('"').strip())
                draft = re.sub(r"^(?:Resposta|Rascunho|Draft|Reply)\s*:\s*", "", draft, flags=re.I).strip()
                engine_used = eng or "local"
        except Exception:
            pass

    if not draft:
        draft = _fallback_draft(contact, msg.get("text", ""), lang_code)

    with INBOX_LOCK:
        messages = load_messages()
        target = next((m for m in messages if m.get("id") == msg_id), None)
        if target:
            target["draft"] = draft
            target["draft_engine"] = engine_used
            target["draft_status"] = "ready"
            target["draft_updated_at"] = _now_iso()
            save_messages(messages)
            return {"ok": True, "message": target}
    return {"ok": False, "error": "Mensagem removida."}


def ingest_notification(
    payload: dict,
    llm_fn: Callable | None = None,
    locale_fn: Callable | None = None,
    audit_fn: Callable | None = None,
    async_draft: bool = True,
) -> dict:
    """Ingere uma notificacao D-Bus, cadastra o contato e dispara rascunho reativo."""
    ev = classify_notification(
        app_name=str(payload.get("app_name") or ""),
        summary=str(payload.get("summary") or ""),
        body=str(payload.get("body") or ""),
        hints=payload.get("hints") if isinstance(payload.get("hints"), dict) else {},
        explicit_channel=str(payload.get("channel") or ""),
    )
    if ev is None:
        return {"ok": True, "ignored": True, "reason": "system_or_empty"}

    dedup_raw = f"{ev['channel']}|{ev['sender'].lower()}|{ev['text'][:180].lower()}"
    dedup_hash = hashlib.sha256(dedup_raw.encode("utf-8")).hexdigest()[:16]
    now_ts = time.time()

    with INBOX_LOCK:
        messages = load_messages()
        for m in messages[:15]:
            if m.get("dedup") == dedup_hash and (now_ts - float(m.get("ts", 0))) < 15.0:
                return {"ok": True, "dedup": True, "message": m}

    contact, is_new = upsert_contact_from_event(ev)
    policy = contact.get("policy", "semi")
    status = "ignored" if policy == "ignore" else "pending"
    draft_status = "skipped" if policy == "ignore" else "generating"

    msg = {
        "id": "msg-" + uuid.uuid4().hex[:10],
        "dedup": dedup_hash,
        "ts": now_ts,
        "created_at": _now_iso(),
        "channel": ev["channel"],
        "app_name": ev["app_name"],
        "origin": ev.get("origin", ""),
        "sender": ev["sender"],
        "thread": ev.get("thread", ""),
        "text": ev["text"],
        "contact_id": contact["id"],
        "contact_is_new": is_new,
        "policy": policy,
        "status": status,               # pending | approved | dismissed | ignored
        "draft": "",
        "draft_status": draft_status,   # generating | ready | skipped
        "draft_engine": "",
    }

    with INBOX_LOCK:
        messages = load_messages()
        messages.insert(0, msg)
        save_messages(messages)

    if callable(audit_fn):
        try:
            tag = "Novo contato cadastrado" if is_new else "Entrada mapeada"
            audit_fn("Inbox", f"notify_{ev['channel']}", f"{tag}: {ev['sender']} ({ev['channel']})", "REGISTRADO")
        except Exception:
            pass

    if policy != "ignore":
        if async_draft:
            threading.Thread(
                target=generate_reply_draft,
                args=(msg["id"], llm_fn, locale_fn, ""),
                daemon=True,
            ).start()
        else:
            generate_reply_draft(msg["id"], llm_fn, locale_fn, "")
            with INBOX_LOCK:
                msg = next((m for m in load_messages() if m.get("id") == msg["id"]), msg)

    return {"ok": True, "contact": contact, "contact_is_new": is_new, "message": msg}


def _copy_to_clipboard(text: str, env: dict) -> bool:
    if not text:
        return False
    if shutil.which("wl-copy"):
        try:
            proc = subprocess.Popen(["wl-copy"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
            assert proc.stdin is not None
            proc.stdin.write(text.encode("utf-8"))
            proc.stdin.close()
            return True
        except Exception:
            pass
    return False


def _focus_channel_window(channel: str, env: dict) -> str:
    """Tenta focar a janela Wayland correspondente ao canal (ex: Chromium / Slack / Telegram)."""
    if not shutil.which("wlrctl"):
        return ""
    try:
        out = subprocess.check_output(["wlrctl", "toplevel", "list"], env=env, text=True, stderr=subprocess.DEVNULL, timeout=2)
    except Exception:
        return ""
    hints = CHANNELS.get(channel, CHANNELS["other"])["window_hints"]
    lines = [l.strip() for l in out.splitlines() if l.strip()]
    for h in hints:
        for ln in lines:
            if h in ln.lower():
                app_id = ln.split(":", 1)[0].strip()
                if app_id:
                    subprocess.run(["wlrctl", "toplevel", "focus", app_id], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2, check=False)
                    return app_id
    return ""


def approve_message(
    msg_id: str,
    reply_text: str,
    action: str = "copy_focus",
    env: dict | None = None,
    audit_fn: Callable | None = None,
) -> dict:
    """Aprova resposta semi-automatica: registra no historico do contato, copia p/ clipboard e foca app."""
    env = env or os.environ.copy()
    with INBOX_LOCK:
        messages = load_messages()
        msg = next((m for m in messages if m.get("id") == msg_id), None)
        if not msg:
            return {"ok": False, "error": "Mensagem não encontrada."}
        final_text = (reply_text or msg.get("draft") or "").strip()
        if not final_text:
            return {"ok": False, "error": "Texto de resposta vazio."}
        msg["draft"] = final_text
        msg["status"] = "approved"
        msg["approved_at"] = _now_iso()
        msg["delivery_action"] = action
        save_messages(messages)

        # Atualiza historico do contato com a resposta aprovada
        contacts = load_contacts()
        ct = next((c for c in contacts if c.get("id") == msg.get("contact_id")), None)
        if ct is not None:
            hist = ct.get("history") if isinstance(ct.get("history"), list) else []
            hist.append({"dir": "out", "text": final_text[:400], "at": _now_iso()})
            ct["history"] = hist[-14:]
            save_contacts(contacts)

    copied = _copy_to_clipboard(final_text, env)
    focused = _focus_channel_window(msg.get("channel", "other"), env) if action == "copy_focus" else ""

    if callable(audit_fn):
        try:
            audit_fn("Inbox", f"reply_{msg.get('channel')}", f"Resposta aprovada para {msg.get('sender')} (copied={copied})", "APROVADO")
        except Exception:
            pass

    return {
        "ok": True,
        "message": msg,
        "copied": copied,
        "focused_app": focused,
    }


def dismiss_message(msg_id: str) -> dict:
    with INBOX_LOCK:
        messages = load_messages()
        msg = next((m for m in messages if m.get("id") == msg_id), None)
        if not msg:
            return {"ok": False, "error": "Mensagem não encontrada."}
        msg["status"] = "dismissed"
        save_messages(messages)
        return {"ok": True, "message": msg}


def get_inbox_state() -> dict:
    contacts = load_contacts()
    messages = load_messages()
    by_id = {c["id"]: c for c in contacts}
    enriched = []
    for m in messages:
        ct = by_id.get(m.get("contact_id"))
        enriched.append({
            **m,
            "contact": {
                "id": ct["id"],
                "name": ct["name"],
                "role_tag": ct.get("role_tag", "novo"),
                "policy": ct.get("policy", "semi"),
                "tone": ct.get("tone", "natural"),
                "notes": ct.get("notes", ""),
                "message_count": ct.get("message_count", 1),
            } if ct else None,
        })
    pending = sum(1 for m in messages if m.get("status") == "pending")
    notifyd_running = False
    try:
        out = subprocess.check_output(["pgrep", "-f", "savia-notifyd"], text=True, stderr=subprocess.DEVNULL)
        notifyd_running = bool(out.strip())
    except Exception:
        pass
    return {
        "ok": True,
        "notifyd_active": notifyd_running,
        "pending_count": pending,
        "contacts_count": len(contacts),
        "messages": enriched,
        "contacts": contacts,
        "channels": CHANNELS,
    }
