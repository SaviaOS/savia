#!/usr/bin/env python3
"""Savia OS shared i18n module (GTK desktop apps + Backend + Web UI /i18n.js)."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

HOME = Path.home()
LOCALE_PATH = HOME / ".config/saviaos/locale.json"

SUPPORTED_LOCALES: dict[str, tuple[str, str]] = {
    "pt_BR.UTF-8": ("pt-BR", "Português (Brasil)"),
    "en_US.UTF-8": ("en-US", "English (US)"),
    "es_ES.UTF-8": ("es-ES", "Español"),
    "fr_FR.UTF-8": ("fr-FR", "Français"),
    "de_DE.UTF-8": ("de-DE", "Deutsch"),
    "it_IT.UTF-8": ("it-IT", "Italiano"),
    "ja_JP.UTF-8": ("ja-JP", "日本語"),
    "zh_CN.UTF-8": ("zh-CN", "简体中文"),
}


def read_locale() -> tuple[str, str]:
    """Return (normalized_locale, source) following locale.json -> env -> /etc/default/locale."""
    raw = ""
    src = "default"
    try:
        if LOCALE_PATH.exists():
            saved = json.loads(LOCALE_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                v = str(saved.get("locale", "")).strip()
                if v and v.lower() != "auto":
                    raw, src = v, "locale.json"
    except Exception:
        pass
    if not raw:
        for k in ("LC_ALL", "LC_MESSAGES", "LANG"):
            v = (os.environ.get(k) or "").strip()
            if v and v.upper() not in ("C", "POSIX", "C.UTF-8", "C.UTF8"):
                raw, src = v, f"env:{k}"
                break
    if not raw:
        try:
            etc = Path("/etc/default/locale")
            if etc.exists():
                for line in etc.read_text(encoding="utf-8", errors="replace").splitlines():
                    s = line.strip()
                    if s.startswith("LANG="):
                        val = s.split("=", 1)[1].strip().strip("\"'")
                        if val and val.upper() not in ("C", "POSIX", "C.UTF-8", "C.UTF8"):
                            raw, src = val, "/etc/default/locale"
                            break
        except Exception:
            pass
    if not raw:
        raw, src = "en_US.UTF-8", "fallback"
    norm = raw.replace(".utf8", ".UTF-8")
    if "." not in norm and "_" in norm:
        norm = norm + ".UTF-8"
    return norm, src


def get_lang(locale_str: str | None = None) -> str:
    """Return short UI language code: pt, en, es, fr, de, it, ja, zh (defaults to en)."""
    loc = locale_str or read_locale()[0]
    code = loc.split(".", 1)[0].replace("-", "_").split("_", 1)[0].lower()
    return code if code in ("pt", "en", "es", "fr", "de", "it", "ja", "zh") else "en"


def locale_to_bcp47(locale_str: str) -> str:
    if locale_str in SUPPORTED_LOCALES:
        return SUPPORTED_LOCALES[locale_str][0]
    base = locale_str.split(".", 1)[0].split("@", 1)[0]
    return base.replace("_", "-") if base else "en-US"


def locale_display_name(locale_str: str) -> str:
    if locale_str in SUPPORTED_LOCALES:
        return SUPPORTED_LOCALES[locale_str][1]
    base = locale_str.split(".", 1)[0]
    return base.replace("_", " ")


def list_installed_utf8_locales() -> list[str]:
    try:
        out = subprocess.check_output(["locale", "-a"], text=True, stderr=subprocess.DEVNULL, timeout=3)
        res = []
        seen = set()
        for line in out.splitlines():
            s = line.strip()
            if not s or s.upper() in ("C", "POSIX", "C.UTF8", "C.UTF-8"):
                continue
            if ".utf8" in s.lower() or ".utf-8" in s.lower():
                norm = s.replace(".utf8", ".UTF-8").replace(".UTF8", ".UTF-8")
                if norm not in seen:
                    seen.add(norm)
                    res.append(norm)
        return sorted(res)
    except Exception:
        return list(SUPPORTED_LOCALES.keys())


# ---------------------------------------------------------------------------
# Native GTK Desktop + Backend Translations
# ---------------------------------------------------------------------------

GTK_STRINGS: dict[str, dict[str, str]] = {
    "pt": {
        # Window titles & controls
        "win_settings": "Ajustes",
        "win_files": "Arquivos",
        "win_docs": "Savia Docs",
        "win_tasks": "Gerenciador de Tarefas",
        "win_inbox": "Inbox & Contatos",
        "menu_inbox": "Inbox & Contatos",
        "events_title": "Eventos & Respostas",
        "events_tip": "Zona de Eventos & Respostas da Savia",
        "events_tip_n": "Zona de Eventos · {n} aguardando resposta",
        "events_empty": "Nenhum evento capturado ainda",
        "events_empty_hint": "Notificações de WhatsApp, Slack, Gmail e Instagram aparecem aqui com rascunho pronto.",
        "events_ai_reply": "Resposta gerada pela Savia",
        "events_generating": "Gerando resposta...",
        "events_approve_copy": "Aprovar & Copiar",
        "events_edit": "Editar",
        "events_ignore": "Ignorar",
        "events_replied": "Respondida",
        "events_pending": "Pendente",
        "events_open_full": "Abrir Inbox & Contatos ↗",
        "events_test": "Simular evento",
        "events_os_activity": "ATIVIDADE DO OS",
        "win_chat": "Savia",
        "win_apps": "Aplicativos",
        "minimize": "Minimizar",
        "maximize": "Maximizar",
        "close": "Fechar",
        # Topbar
        "menu_files": "Arquivos",
        "menu_terminal": "Terminal",
        "menu_settings": "Ajustes",
        "menu_mcp": "Conectores MCP",
        "menu_apps": "Aplicativos",
        "menu_tasks": "Gerenciador de Tarefas",
        "menu_chat": "Chat",
        "light_mode": "Modo Claro",
        "dark_mode": "Modo Escuro",
        "restart": "Reiniciar",
        "shutdown": "Desligar",
        "documents": "Documentos",
        "downloads": "Downloads",
        "recent": "Recentes",
        "home_folder": "Pasta Pessoal",
        "trash": "Lixeira",
        "new_terminal": "Novo Terminal",
        "savia_cli": "Savia CLI",
        "open_chat": "Abrir Chat",
        "audio": "Áudio",
        "sound": "Som",
        "muted": "Mudo",
        "mute_toggle": "Silenciar / Ativar Som",
        "no_audio_playing": "Nenhum programa tocando áudio agora",
        "open_mixer": "Abrir Mixer por Programa...",
        "audio_tip": "Som & Mixer por Programa (role o scroll ou clique)",
        "agent_tip_idle": "Savia · Nenhuma execução ativa",
        "agent_tip_busy": "Savia · {n} em andamento",
        "agent_no_runs": "Nenhuma execução ativa",
        "agent_run_one": "1 execução em andamento",
        "agent_run_many": "{n} execuções em andamento",
        "system_settings_dots": "Ajustes do Sistema...",
        # Dock
        "open_apps": "Abrir Aplicativos",
        "show_desktop": "Mostrar Área de Trabalho",
        "open_savia": "Abrir Savia",
        "open_artcraft": "Abrir ArtCraft",
        "open_settings": "Abrir Ajustes",
        "open_browser": "Abrir Navegador",
        "new_window": "Nova Janela",
        "browser": "Navegador",
        "dock_resize_tip": "Arraste para cima/baixo ou role o scroll para redimensionar a Dock",
        "stack_tip": "Abertos & Documentos Recentes (clique para abrir lista)",
        "open_all_files": "Abrir tudo em Arquivos ↗",
        "close_all": "Fechar todos",
        "close_all_tip": "Fechar todas as janelas abertas",
        "open_windows": "Janelas abertas",
        "no_open_windows": "Nenhuma janela aberta",
        "recent_docs_swipe": "Documentos recentes · arraste p/ Lixeira",
        "no_recent_docs": "Nenhum documento recente",
        "drop_to_trash": "✕  Solte para Lixeira",
        "drop_to_close": "✕  Solte para fechar",
        "click_open_swipe_trash": "Clique para abrir · Arraste para o lado para enviar à Lixeira",
        "click_focus_swipe_close": "Clique para focar · Arraste para o lado para fechar",
        "close_all_open": "Fechar todos os abertos",
        "close_all_open_n": "Fechar todos os abertos ({n})",
        "open_stack_list": "Abrir lista (Abertos & Recentes)",
        "open_docs_folder": "Abrir pasta Documentos",
        "minimize_all": "Minimizar todas as janelas",
        "open_trash": "Abrir Lixeira",
        "empty_trash_n": "Esvaziar Lixeira ({n} itens)",
        "trash_empty": "Lixeira vazia",
        "trash_tip_full": "Lixeira ({n} itens)",
        "trash_tip_empty": "Lixeira (vazia)",
        "dock_size_sm": "Tamanho da Dock: Pequeno (32px)",
        "dock_size_md": "Tamanho da Dock: Médio (44px)",
        "dock_size_lg": "Tamanho da Dock: Grande (56px)",
        "dock_settings_dots": "Ajustar Dock nos Ajustes...",
        # Launchpad
        "search_dots": "Buscar...",
        # System / Backend
        "os_pretty": "Savia {ver} (Baseado em Debian {deb})",
        "os_title": "Savia {ver} · Baseado em Debian {deb} ({arch})",
        "os_base": "Distribuição Linux baseada em Debian {deb_full} ({codename})",
        "vpn_none": "Nenhuma interface WireGuard ativa.",
        "days_full": "Segunda,Terça,Quarta,Quinta,Sexta,Sábado,Domingo",
        "days_short": "Seg,Ter,Qua,Qui,Sex,Sáb,Dom",
    },
    "en": {
        "win_settings": "Settings",
        "win_files": "Files",
        "win_docs": "Savia Docs",
        "win_tasks": "Task Manager",
        "win_inbox": "Inbox & Contacts",
        "menu_inbox": "Inbox & Contacts",
        "events_title": "Events & Replies",
        "events_tip": "Savia Events & Replies Zone",
        "events_tip_n": "Events Zone · {n} awaiting reply",
        "events_empty": "No events captured yet",
        "events_empty_hint": "Notifications from WhatsApp, Slack, Gmail, and Instagram appear here with ready drafts.",
        "events_ai_reply": "Savia generated reply",
        "events_generating": "Drafting reply...",
        "events_approve_copy": "Approve & Copy",
        "events_edit": "Edit",
        "events_ignore": "Ignore",
        "events_replied": "Replied",
        "events_pending": "Pending",
        "events_open_full": "Open Inbox & Contacts ↗",
        "events_test": "Simulate event",
        "events_os_activity": "OS ACTIVITY",
        "win_chat": "Savia",
        "win_apps": "Applications",
        "minimize": "Minimize",
        "maximize": "Maximize",
        "close": "Close",
        "menu_files": "Files",
        "menu_terminal": "Terminal",
        "menu_settings": "Settings",
        "menu_mcp": "MCP Connectors",
        "menu_apps": "Applications",
        "menu_tasks": "Task Manager",
        "menu_chat": "Chat",
        "light_mode": "Light Mode",
        "dark_mode": "Dark Mode",
        "restart": "Restart",
        "shutdown": "Shut Down",
        "documents": "Documents",
        "downloads": "Downloads",
        "recent": "Recent",
        "home_folder": "Home",
        "trash": "Trash",
        "new_terminal": "New Terminal",
        "savia_cli": "Savia CLI",
        "open_chat": "Open Chat",
        "audio": "Audio",
        "sound": "Sound",
        "muted": "Muted",
        "mute_toggle": "Mute / Unmute",
        "no_audio_playing": "No app playing audio right now",
        "open_mixer": "Open Per-App Mixer...",
        "audio_tip": "Sound & Per-App Mixer (scroll or click)",
        "agent_tip_idle": "Savia · No active runs",
        "agent_tip_busy": "Savia · {n} running",
        "agent_no_runs": "No active runs",
        "agent_run_one": "1 active run",
        "agent_run_many": "{n} active runs",
        "system_settings_dots": "System Settings...",
        "open_apps": "Open Applications",
        "show_desktop": "Show Desktop",
        "open_savia": "Open Savia",
        "open_artcraft": "Open ArtCraft",
        "open_settings": "Open Settings",
        "open_browser": "Open Browser",
        "new_window": "New Window",
        "browser": "Browser",
        "dock_resize_tip": "Drag up/down or scroll to resize the Dock",
        "stack_tip": "Open Windows & Recent Documents (click to open list)",
        "open_all_files": "Open all in Files ↗",
        "close_all": "Close all",
        "close_all_tip": "Close all open windows",
        "open_windows": "Open windows",
        "no_open_windows": "No open windows",
        "recent_docs_swipe": "Recent documents · swipe to Trash",
        "no_recent_docs": "No recent documents",
        "drop_to_trash": "✕  Release to Trash",
        "drop_to_close": "✕  Release to close",
        "click_open_swipe_trash": "Click to open · Swipe sideways to move to Trash",
        "click_focus_swipe_close": "Click to focus · Swipe sideways to close",
        "close_all_open": "Close all open windows",
        "close_all_open_n": "Close all open windows ({n})",
        "open_stack_list": "Open list (Windows & Recent)",
        "open_docs_folder": "Open Documents folder",
        "minimize_all": "Minimize all windows",
        "open_trash": "Open Trash",
        "empty_trash_n": "Empty Trash ({n} items)",
        "trash_empty": "Trash is empty",
        "trash_tip_full": "Trash ({n} items)",
        "trash_tip_empty": "Trash (empty)",
        "dock_size_sm": "Dock Size: Small (32px)",
        "dock_size_md": "Dock Size: Medium (44px)",
        "dock_size_lg": "Dock Size: Large (56px)",
        "dock_settings_dots": "Dock Settings...",
        "search_dots": "Search...",
        "os_pretty": "Savia {ver} (Based on Debian {deb})",
        "os_title": "Savia {ver} · Based on Debian {deb} ({arch})",
        "os_base": "Linux distribution based on Debian {deb_full} ({codename})",
        "vpn_none": "No active WireGuard interface.",
        "days_full": "Monday,Tuesday,Wednesday,Thursday,Friday,Saturday,Sunday",
        "days_short": "Mon,Tue,Wed,Thu,Fri,Sat,Sun",
    },
    "es": {
        "win_settings": "Ajustes",
        "win_files": "Archivos",
        "win_docs": "Savia Docs",
        "win_tasks": "Monitor de Tareas",
        "win_inbox": "Bandeja y Contactos",
        "menu_inbox": "Bandeja y Contactos",
        "events_title": "Eventos y Respuestas",
        "events_tip": "Zona de Eventos y Respuestas de Savia",
        "events_tip_n": "Zona de Eventos · {n} pendientes",
        "events_empty": "Sin eventos capturados aún",
        "events_empty_hint": "Las notificaciones de WhatsApp, Slack, Gmail e Instagram aparecen aquí con borrador listo.",
        "events_ai_reply": "Respuesta generada por Savia",
        "events_generating": "Generando respuesta...",
        "events_approve_copy": "Aprobar y Copiar",
        "events_edit": "Editar",
        "events_ignore": "Ignorar",
        "events_replied": "Respondida",
        "events_pending": "Pendiente",
        "events_open_full": "Abrir Bandeja y Contactos ↗",
        "events_test": "Simular evento",
        "events_os_activity": "ACTIVIDAD DEL OS",
        "win_chat": "Savia",
        "win_apps": "Aplicaciones",
        "minimize": "Minimizar",
        "maximize": "Maximizar",
        "close": "Cerrar",
        "menu_files": "Archivos",
        "menu_terminal": "Terminal",
        "menu_settings": "Ajustes",
        "menu_mcp": "Conectores MCP",
        "menu_apps": "Aplicaciones",
        "menu_tasks": "Monitor de Tareas",
        "menu_chat": "Chat",
        "light_mode": "Modo Claro",
        "dark_mode": "Modo Oscuro",
        "restart": "Reiniciar",
        "shutdown": "Apagar",
        "documents": "Documentos",
        "downloads": "Descargas",
        "recent": "Recientes",
        "home_folder": "Carpeta Personal",
        "trash": "Papelera",
        "new_terminal": "Nueva Terminal",
        "savia_cli": "Savia CLI",
        "open_chat": "Abrir Chat",
        "audio": "Audio",
        "sound": "Sonido",
        "muted": "Silenciado",
        "mute_toggle": "Silenciar / Activar Sonido",
        "no_audio_playing": "Ninguna app reproduciendo audio ahora",
        "open_mixer": "Abrir Mezclador por App...",
        "audio_tip": "Sonido y Mezclador por App (desplaza o haz clic)",
        "agent_tip_idle": "Savia · Sin ejecuciones activas",
        "agent_tip_busy": "Savia · {n} en curso",
        "agent_no_runs": "Sin ejecuciones activas",
        "agent_run_one": "1 ejecución en curso",
        "agent_run_many": "{n} ejecuciones en curso",
        "system_settings_dots": "Ajustes del Sistema...",
        "open_apps": "Abrir Aplicaciones",
        "show_desktop": "Mostrar Escritorio",
        "open_savia": "Abrir Savia",
        "open_artcraft": "Abrir ArtCraft",
        "open_settings": "Abrir Ajustes",
        "open_browser": "Abrir Navegador",
        "new_window": "Nueva Ventana",
        "browser": "Navegador",
        "dock_resize_tip": "Arrastra arriba/abajo o desplaza para cambiar el tamaño del Dock",
        "stack_tip": "Ventanas Abiertas y Documentos Recientes",
        "open_all_files": "Abrir todo en Archivos ↗",
        "close_all": "Cerrar todo",
        "close_all_tip": "Cerrar todas las ventanas abiertas",
        "open_windows": "Ventanas abiertas",
        "no_open_windows": "Sin ventanas abiertas",
        "recent_docs_swipe": "Documentos recientes · desliza a la Papelera",
        "no_recent_docs": "Sin documentos recientes",
        "drop_to_trash": "✕  Suelta para Papelera",
        "drop_to_close": "✕  Suelta para cerrar",
        "click_open_swipe_trash": "Clic para abrir · Desliza a un lado para mover a la Papelera",
        "click_focus_swipe_close": "Clic para enfocar · Desliza a un lado para cerrar",
        "close_all_open": "Cerrar todas las abiertas",
        "close_all_open_n": "Cerrar todas las abiertas ({n})",
        "open_stack_list": "Abrir lista (Abiertas y Recientes)",
        "open_docs_folder": "Abrir carpeta Documentos",
        "minimize_all": "Minimizar todas las ventanas",
        "open_trash": "Abrir Papelera",
        "empty_trash_n": "Vaciar Papelera ({n} elementos)",
        "trash_empty": "Papelera vacía",
        "trash_tip_full": "Papelera ({n} elementos)",
        "trash_tip_empty": "Papelera (vacía)",
        "dock_size_sm": "Tamaño del Dock: Pequeño (32px)",
        "dock_size_md": "Tamaño del Dock: Mediano (44px)",
        "dock_size_lg": "Tamaño del Dock: Grande (56px)",
        "dock_settings_dots": "Ajustar Dock en Ajustes...",
        "search_dots": "Buscar...",
        "os_pretty": "Savia {ver} (Basado en Debian {deb})",
        "os_title": "Savia {ver} · Basado en Debian {deb} ({arch})",
        "os_base": "Distribución Linux basada en Debian {deb_full} ({codename})",
        "vpn_none": "No hay interfaz WireGuard activa.",
        "days_full": "Lunes,Martes,Miércoles,Jueves,Viernes,Sábado,Domingo",
        "days_short": "Lun,Mar,Mié,Jue,Vie,Sáb,Dom",
    },
    "fr": {
        "win_settings": "Paramètres",
        "win_files": "Fichiers",
        "win_docs": "Savia Docs",
        "win_tasks": "Gestionnaire de tâches",
        "win_inbox": "Boîte & Contacts",
        "menu_inbox": "Boîte & Contacts",
        "events_title": "Événements & Réponses",
        "events_tip": "Zone d'événements et réponses Savia",
        "events_tip_n": "Événements · {n} en attente",
        "events_empty": "Aucun événement capturé",
        "events_empty_hint": "Les notifications WhatsApp, Slack, Gmail et Instagram apparaissent ici avec un brouillon.",
        "events_ai_reply": "Réponse générée par Savia",
        "events_generating": "Rédaction en cours...",
        "events_approve_copy": "Approuver & Copier",
        "events_edit": "Modifier",
        "events_ignore": "Ignorer",
        "events_replied": "Répondue",
        "events_pending": "En attente",
        "events_open_full": "Ouvrir Boîte & Contacts ↗",
        "events_test": "Simuler",
        "events_os_activity": "ACTIVITÉ OS",
        "win_chat": "Savia",
        "win_apps": "Applications",
        "minimize": "Réduire",
        "maximize": "Agrandir",
        "close": "Fermer",
        "menu_files": "Fichiers",
        "menu_terminal": "Terminal",
        "menu_settings": "Paramètres",
        "menu_mcp": "Connecteurs MCP",
        "menu_apps": "Applications",
        "menu_tasks": "Gestionnaire de tâches",
        "menu_chat": "Chat",
        "light_mode": "Mode Clair",
        "dark_mode": "Mode Sombre",
        "restart": "Redémarrer",
        "shutdown": "Éteindre",
        "documents": "Documents",
        "downloads": "Téléchargements",
        "recent": "Récents",
        "home_folder": "Dossier personnel",
        "trash": "Corbeille",
        "new_terminal": "Nouveau Terminal",
        "savia_cli": "Savia CLI",
        "open_chat": "Ouvrir le Chat",
        "audio": "Audio",
        "sound": "Son",
        "muted": "Muet",
        "mute_toggle": "Couper / Rétablir le son",
        "no_audio_playing": "Aucune application ne joue de son",
        "open_mixer": "Ouvrir le mixeur...",
        "audio_tip": "Son et mixeur par application",
        "agent_tip_idle": "Savia · Aucune tâche active",
        "agent_tip_busy": "Savia · {n} en cours",
        "agent_no_runs": "Aucune tâche active",
        "agent_run_one": "1 tâche en cours",
        "agent_run_many": "{n} tâches en cours",
        "system_settings_dots": "Paramètres système...",
        "open_apps": "Ouvrir Applications",
        "show_desktop": "Afficher le bureau",
        "open_savia": "Ouvrir Savia",
        "open_artcraft": "Ouvrir ArtCraft",
        "open_settings": "Ouvrir Paramètres",
        "open_browser": "Ouvrir le navigateur",
        "new_window": "Nouvelle fenêtre",
        "browser": "Navigateur",
        "dock_resize_tip": "Glissez ou faites défiler pour redimensionner le Dock",
        "stack_tip": "Fenêtres ouvertes et documents récents",
        "open_all_files": "Tout ouvrir dans Fichiers ↗",
        "close_all": "Tout fermer",
        "close_all_tip": "Fermer toutes les fenêtres ouvertes",
        "open_windows": "Fenêtres ouvertes",
        "no_open_windows": "Aucune fenêtre ouverte",
        "recent_docs_swipe": "Documents récents · glisser vers Corbeille",
        "no_recent_docs": "Aucun document récent",
        "drop_to_trash": "✕  Relâcher pour la Corbeille",
        "drop_to_close": "✕  Relâcher pour fermer",
        "click_open_swipe_trash": "Cliquer pour ouvrir · Glisser pour mettre à la Corbeille",
        "click_focus_swipe_close": "Cliquer pour activer · Glisser pour fermer",
        "close_all_open": "Fermer toutes les fenêtres",
        "close_all_open_n": "Fermer toutes les fenêtres ({n})",
        "open_stack_list": "Ouvrir la liste (Fenêtres & Récents)",
        "open_docs_folder": "Ouvrir le dossier Documents",
        "minimize_all": "Réduire toutes les fenêtres",
        "open_trash": "Ouvrir la Corbeille",
        "empty_trash_n": "Vider la Corbeille ({n} éléments)",
        "trash_empty": "Corbeille vide",
        "trash_tip_full": "Corbeille ({n} éléments)",
        "trash_tip_empty": "Corbeille (vide)",
        "dock_size_sm": "Taille du Dock : Petit (32px)",
        "dock_size_md": "Taille du Dock : Moyen (44px)",
        "dock_size_lg": "Taille du Dock : Grand (56px)",
        "dock_settings_dots": "Paramètres du Dock...",
        "search_dots": "Rechercher...",
        "os_pretty": "Savia {ver} (Basé sur Debian {deb})",
        "os_title": "Savia {ver} · Basé sur Debian {deb} ({arch})",
        "os_base": "Distribution Linux basée sur Debian {deb_full} ({codename})",
        "vpn_none": "Aucune interface WireGuard active.",
        "days_full": "Lundi,Mardi,Mercredi,Jeudi,Vendredi,Samedi,Dimanche",
        "days_short": "Lun,Mar,Mer,Jeu,Ven,Sam,Dim",
    },
    "de": {
        "win_settings": "Einstellungen",
        "win_files": "Dateien",
        "win_docs": "Savia Docs",
        "win_tasks": "Task-Manager",
        "win_inbox": "Posteingang & Kontakte",
        "menu_inbox": "Posteingang & Kontakte",
        "events_title": "Ereignisse & Antworten",
        "events_tip": "Savia Ereignis- & Antwortzone",
        "events_tip_n": "Ereignisse · {n} ausstehend",
        "events_empty": "Noch keine Ereignisse erfasst",
        "events_empty_hint": "Benachrichtigungen von WhatsApp, Slack, Gmail und Instagram erscheinen hier mit Entwurf.",
        "events_ai_reply": "Von Savia generierte Antwort",
        "events_generating": "Antwort wird erstellt...",
        "events_approve_copy": "Genehmigen & Kopieren",
        "events_edit": "Bearbeiten",
        "events_ignore": "Ignorieren",
        "events_replied": "Beantwortet",
        "events_pending": "Ausstehend",
        "events_open_full": "Posteingang öffnen ↗",
        "events_test": "Simulieren",
        "events_os_activity": "OS-AKTIVITÄT",
        "win_chat": "Savia",
        "win_apps": "Anwendungen",
        "minimize": "Minimieren",
        "maximize": "Maximieren",
        "close": "Schließen",
        "menu_files": "Dateien",
        "menu_terminal": "Terminal",
        "menu_settings": "Einstellungen",
        "menu_mcp": "MCP-Konnektoren",
        "menu_apps": "Anwendungen",
        "menu_tasks": "Task-Manager",
        "menu_chat": "Chat",
        "light_mode": "Heller Modus",
        "dark_mode": "Dunkler Modus",
        "restart": "Neu starten",
        "shutdown": "Ausschalten",
        "documents": "Dokumente",
        "downloads": "Downloads",
        "recent": "Zuletzt",
        "home_folder": "Persönlicher Ordner",
        "trash": "Papierkorb",
        "new_terminal": "Neues Terminal",
        "savia_cli": "Savia CLI",
        "open_chat": "Chat öffnen",
        "audio": "Audio",
        "sound": "Ton",
        "muted": "Stumm",
        "mute_toggle": "Stumm schalten / Aktivieren",
        "no_audio_playing": "Derzeit spielt keine App Audio ab",
        "open_mixer": "App-Mixer öffnen...",
        "audio_tip": "Ton & App-Mixer (scrollen oder klicken)",
        "agent_tip_idle": "Savia · Keine aktiven Aufgaben",
        "agent_tip_busy": "Savia · {n} aktiv",
        "agent_no_runs": "Keine aktiven Aufgaben",
        "agent_run_one": "1 aktive Aufgabe",
        "agent_run_many": "{n} aktive Aufgaben",
        "system_settings_dots": "Systemeinstellungen...",
        "open_apps": "Anwendungen öffnen",
        "show_desktop": "Desktop anzeigen",
        "open_savia": "Savia öffnen",
        "open_artcraft": "ArtCraft öffnen",
        "open_settings": "Einstellungen öffnen",
        "open_browser": "Browser öffnen",
        "new_window": "Neues Fenster",
        "browser": "Browser",
        "dock_resize_tip": "Ziehen oder scrollen, um die Dock-Größe zu ändern",
        "stack_tip": "Offene Fenster & Aktuelle Dokumente",
        "open_all_files": "Alle in Dateien öffnen ↗",
        "close_all": "Alle schließen",
        "close_all_tip": "Alle offenen Fenster schließen",
        "open_windows": "Offene Fenster",
        "no_open_windows": "Keine offenen Fenster",
        "recent_docs_swipe": "Aktuelle Dokumente · zum Papierkorb wischen",
        "no_recent_docs": "Keine aktuellen Dokumente",
        "drop_to_trash": "✕  Loslassen für Papierkorb",
        "drop_to_close": "✕  Loslassen zum Schließen",
        "click_open_swipe_trash": "Klicken zum Öffnen · Seitlich wischen für Papierkorb",
        "click_focus_swipe_close": "Klicken zum Fokussieren · Seitlich wischen zum Schließen",
        "close_all_open": "Alle offenen Fenster schließen",
        "close_all_open_n": "Alle offenen Fenster schließen ({n})",
        "open_stack_list": "Liste öffnen (Fenster & Zuletzt)",
        "open_docs_folder": "Ordner Dokumente öffnen",
        "minimize_all": "Alle Fenster minimieren",
        "open_trash": "Papierkorb öffnen",
        "empty_trash_n": "Papierkorb leeren ({n} Elemente)",
        "trash_empty": "Papierkorb ist leer",
        "trash_tip_full": "Papierkorb ({n} Elemente)",
        "trash_tip_empty": "Papierkorb (leer)",
        "dock_size_sm": "Dock-Größe: Klein (32px)",
        "dock_size_md": "Dock-Größe: Mittel (44px)",
        "dock_size_lg": "Dock-Größe: Groß (56px)",
        "dock_settings_dots": "Dock-Einstellungen...",
        "search_dots": "Suchen...",
        "os_pretty": "Savia {ver} (Basiert auf Debian {deb})",
        "os_title": "Savia {ver} · Basiert auf Debian {deb} ({arch})",
        "os_base": "Linux-Distribution basierend auf Debian {deb_full} ({codename})",
        "vpn_none": "Keine aktive WireGuard-Schnittstelle.",
        "days_full": "Montag,Dienstag,Mittwoch,Donnerstag,Freitag,Samstag,Sonntag",
        "days_short": "Mo,Di,Mi,Do,Fr,Sa,So",
    },
    "it": {
        "win_settings": "Impostazioni",
        "win_files": "File",
        "win_docs": "Savia Docs",
        "win_tasks": "Monitor attività",
        "win_inbox": "Posta & Contatti",
        "menu_inbox": "Posta & Contatti",
        "events_title": "Eventi & Risposte",
        "events_tip": "Zona Eventi e Risposte Savia",
        "events_tip_n": "Eventi · {n} in attesa",
        "events_empty": "Nessun evento catturato",
        "events_empty_hint": "Le notifiche di WhatsApp, Slack, Gmail e Instagram appaiono qui con bozza pronta.",
        "events_ai_reply": "Risposta generata da Savia",
        "events_generating": "Generazione risposta...",
        "events_approve_copy": "Approva & Copia",
        "events_edit": "Modifica",
        "events_ignore": "Ignora",
        "events_replied": "Risposta",
        "events_pending": "In attesa",
        "events_open_full": "Apri Posta & Contatti ↗",
        "events_test": "Simula",
        "events_os_activity": "ATTIVITÀ OS",
        "win_chat": "Savia",
        "win_apps": "Applicazioni",
        "minimize": "Riduci a icona",
        "maximize": "Massimizza",
        "close": "Chiudi",
        "menu_files": "File",
        "menu_terminal": "Terminale",
        "menu_settings": "Impostazioni",
        "menu_mcp": "Connettori MCP",
        "menu_apps": "Applicazioni",
        "menu_tasks": "Monitor attività",
        "menu_chat": "Chat",
        "light_mode": "Modalità Chiara",
        "dark_mode": "Modalità Scura",
        "restart": "Riavvia",
        "shutdown": "Spegni",
        "documents": "Documenti",
        "downloads": "Download",
        "recent": "Recenti",
        "home_folder": "Cartella Home",
        "trash": "Cestino",
        "new_terminal": "Nuovo Terminale",
        "savia_cli": "Savia CLI",
        "open_chat": "Apri Chat",
        "audio": "Audio",
        "sound": "Suono",
        "muted": "Muto",
        "mute_toggle": "Disattiva / Attiva audio",
        "no_audio_playing": "Nessuna app riproduce audio ora",
        "open_mixer": "Apri Mixer per App...",
        "audio_tip": "Suono e Mixer per App (scorri o clicca)",
        "agent_tip_idle": "Savia · Nessuna esecuzione attiva",
        "agent_tip_busy": "Savia · {n} in corso",
        "agent_no_runs": "Nessuna esecuzione attiva",
        "agent_run_one": "1 esecuzione in corso",
        "agent_run_many": "{n} esecuzioni in corso",
        "system_settings_dots": "Impostazioni di sistema...",
        "open_apps": "Apri Applicazioni",
        "show_desktop": "Mostra Scrivania",
        "open_savia": "Apri Savia",
        "open_artcraft": "Apri ArtCraft",
        "open_settings": "Apri Impostazioni",
        "open_browser": "Apri Browser",
        "new_window": "Nuova Finestra",
        "browser": "Browser",
        "dock_resize_tip": "Trascina o scorri per ridimensionare il Dock",
        "stack_tip": "Finestre aperte e Documenti recenti",
        "open_all_files": "Apri tutto in File ↗",
        "close_all": "Chiudi tutto",
        "close_all_tip": "Chiudi tutte le finestre aperte",
        "open_windows": "Finestre aperte",
        "no_open_windows": "Nessuna finestra aperta",
        "recent_docs_swipe": "Documenti recenti · trascina nel Cestino",
        "no_recent_docs": "Nessun documento recente",
        "drop_to_trash": "✕  Rilascia per il Cestino",
        "drop_to_close": "✕  Rilascia per chiudere",
        "click_open_swipe_trash": "Clicca per aprire · Trascina di lato per il Cestino",
        "click_focus_swipe_close": "Clicca per attivare · Trascina di lato per chiudere",
        "close_all_open": "Chiudi tutte le finestre",
        "close_all_open_n": "Chiudi tutte le finestre ({n})",
        "open_stack_list": "Apri elenco (Finestre e Recenti)",
        "open_docs_folder": "Apri cartella Documenti",
        "minimize_all": "Riduci a icona tutte le finestre",
        "open_trash": "Apri Cestino",
        "empty_trash_n": "Svuota Cestino ({n} elementi)",
        "trash_empty": "Cestino vuoto",
        "trash_tip_full": "Cestino ({n} elementi)",
        "trash_tip_empty": "Cestino (vuoto)",
        "dock_size_sm": "Dimensione Dock: Piccolo (32px)",
        "dock_size_md": "Dimensione Dock: Medio (44px)",
        "dock_size_lg": "Dimensione Dock: Grande (56px)",
        "dock_settings_dots": "Impostazioni Dock...",
        "search_dots": "Cerca...",
        "os_pretty": "Savia {ver} (Basato su Debian {deb})",
        "os_title": "Savia {ver} · Basato su Debian {deb} ({arch})",
        "os_base": "Distribuzione Linux basata su Debian {deb_full} ({codename})",
        "vpn_none": "Nessuna interfaccia WireGuard attiva.",
        "days_full": "Lunedì,Martedì,Mercoledì,Giovedì,Venerdì,Sabato,Domenica",
        "days_short": "Lun,Mar,Mer,Gio,Ven,Sab,Dom",
    },
    "ja": {
        "win_settings": "設定",
        "win_files": "ファイル",
        "win_docs": "Savia Docs",
        "win_tasks": "タスクマネージャー",
        "win_inbox": "受信トレイと連絡先",
        "menu_inbox": "受信トレイと連絡先",
        "events_title": "イベントと返信",
        "events_tip": "Savia イベント・返信ゾーン",
        "events_tip_n": "イベント · {n} 件待機中",
        "events_empty": "イベントはまだありません",
        "events_empty_hint": "WhatsApp・Slack・Gmail・Instagram の通知と下書きがここに表示されます。",
        "events_ai_reply": "Savia が生成した返信",
        "events_generating": "返信を生成中...",
        "events_approve_copy": "承認してコピー",
        "events_edit": "編集",
        "events_ignore": "無視",
        "events_replied": "返信済み",
        "events_pending": "保留中",
        "events_open_full": "受信トレイを開く ↗",
        "events_test": "テスト通知",
        "events_os_activity": "OS アクティビティ",
        "win_chat": "Savia",
        "win_apps": "アプリケーション",
        "minimize": "最小化",
        "maximize": "最大化",
        "close": "閉じる",
        "menu_files": "ファイル",
        "menu_terminal": "ターミナル",
        "menu_settings": "設定",
        "menu_mcp": "MCP コネクタ",
        "menu_apps": "アプリケーション",
        "menu_tasks": "タスクマネージャー",
        "menu_chat": "チャット",
        "light_mode": "ライトモード",
        "dark_mode": "ダークモード",
        "restart": "再起動",
        "shutdown": "シャットダウン",
        "documents": "ドキュメント",
        "downloads": "ダウンロード",
        "recent": "最近使った項目",
        "home_folder": "ホーム",
        "trash": "ゴミ箱",
        "new_terminal": "新しいターミナル",
        "savia_cli": "Savia CLI",
        "open_chat": "チャットを開く",
        "audio": "オーディオ",
        "sound": "サウンド",
        "muted": "ミュート",
        "mute_toggle": "ミュート切替",
        "no_audio_playing": "音声を再生中のアプリはありません",
        "open_mixer": "アプリ別ミキサーを開く...",
        "audio_tip": "サウンド & ミキサー",
        "agent_tip_idle": "Savia · 実行中のタスクなし",
        "agent_tip_busy": "Savia · {n} 件実行中",
        "agent_no_runs": "実行中のタスクなし",
        "agent_run_one": "1 件実行中",
        "agent_run_many": "{n} 件実行中",
        "system_settings_dots": "システム設定...",
        "open_apps": "アプリを開く",
        "show_desktop": "デスクトップを表示",
        "open_savia": "Savia を開く",
        "open_artcraft": "ArtCraft を開く",
        "open_settings": "設定を開く",
        "open_browser": "ブラウザを開く",
        "new_window": "新しいウィンドウ",
        "browser": "ブラウザ",
        "dock_resize_tip": "上下ドラッグまたはスクロールで Dock サイズ変更",
        "stack_tip": "開いているウィンドウと最近のドキュメント",
        "open_all_files": "ファイルですべて開く ↗",
        "close_all": "すべて閉じる",
        "close_all_tip": "すべてのウィンドウを閉じる",
        "open_windows": "開いているウィンドウ",
        "no_open_windows": "開いているウィンドウはありません",
        "recent_docs_swipe": "最近のドキュメント · スワイプでゴミ箱へ",
        "no_recent_docs": "最近のドキュメントはありません",
        "drop_to_trash": "✕  離してゴミ箱へ",
        "drop_to_close": "✕  離して閉じる",
        "click_open_swipe_trash": "クリックで開く · 横スワイプでゴミ箱へ",
        "click_focus_swipe_close": "クリックで表示 · 横スワイプで閉じる",
        "close_all_open": "開いているウィンドウをすべて閉じる",
        "close_all_open_n": "開いているウィンドウをすべて閉じる ({n})",
        "open_stack_list": "一覧を開く",
        "open_docs_folder": "ドキュメントフォルダを開く",
        "minimize_all": "すべて最小化",
        "open_trash": "ゴミ箱を開く",
        "empty_trash_n": "ゴミ箱を空にする ({n} 件)",
        "trash_empty": "ゴミ箱は空です",
        "trash_tip_full": "ゴミ箱 ({n} 件)",
        "trash_tip_empty": "ゴミ箱 (空)",
        "dock_size_sm": "Dock サイズ: 小 (32px)",
        "dock_size_md": "Dock サイズ: 中 (44px)",
        "dock_size_lg": "Dock サイズ: 大 (56px)",
        "dock_settings_dots": "Dock 設定...",
        "search_dots": "検索...",
        "os_pretty": "Savia {ver} (Debian {deb} ベース)",
        "os_title": "Savia {ver} · Debian {deb} ベース ({arch})",
        "os_base": "Debian {deb_full} ({codename}) ベースの Linux ディストリビューション",
        "vpn_none": "アクティブな WireGuard インターフェースはありません。",
        "days_full": "月曜日,火曜日,水曜日,木曜日,金曜日,土曜日,日曜日",
        "days_short": "月,火,水,木,金,土,日",
    },
    "zh": {
        "win_settings": "设置",
        "win_files": "文件",
        "win_docs": "Savia Docs",
        "win_tasks": "任务管理器",
        "win_inbox": "收件箱与联系人",
        "menu_inbox": "收件箱与联系人",
        "events_title": "事件与回复",
        "events_tip": "Savia 事件与回复中心",
        "events_tip_n": "事件中心 · {n} 条待处理",
        "events_empty": "暂无捕获事件",
        "events_empty_hint": "WhatsApp、Slack、Gmail、Instagram 的通知和生成回复会显示在这里。",
        "events_ai_reply": "Savia 生成的回复",
        "events_generating": "正在生成回复...",
        "events_approve_copy": "批准并复制",
        "events_edit": "编辑",
        "events_ignore": "忽略",
        "events_replied": "已回复",
        "events_pending": "待处理",
        "events_open_full": "打开收件箱与联系人 ↗",
        "events_test": "模拟事件",
        "events_os_activity": "系统活动",
        "win_chat": "Savia",
        "win_apps": "应用程序",
        "minimize": "最小化",
        "maximize": "最大化",
        "close": "关闭",
        "menu_files": "文件",
        "menu_terminal": "终端",
        "menu_settings": "设置",
        "menu_mcp": "MCP 连接器",
        "menu_apps": "应用程序",
        "menu_tasks": "任务管理器",
        "menu_chat": "聊天",
        "light_mode": "浅色模式",
        "dark_mode": "深色模式",
        "restart": "重启",
        "shutdown": "关机",
        "documents": "文档",
        "downloads": "下载",
        "recent": "最近",
        "home_folder": "主目录",
        "trash": "回收站",
        "new_terminal": "新建终端",
        "savia_cli": "Savia CLI",
        "open_chat": "打开聊天",
        "audio": "音频",
        "sound": "声音",
        "muted": "静音",
        "mute_toggle": "静音 / 取消静音",
        "no_audio_playing": "当前没有应用播放音频",
        "open_mixer": "打开应用混音器...",
        "audio_tip": "声音与应用混音器",
        "agent_tip_idle": "Savia · 无活动任务",
        "agent_tip_busy": "Savia · {n} 个任务运行中",
        "agent_no_runs": "无活动任务",
        "agent_run_one": "1 个任务运行中",
        "agent_run_many": "{n} 个任务运行中",
        "system_settings_dots": "系统设置...",
        "open_apps": "打开应用程序",
        "show_desktop": "显示桌面",
        "open_savia": "打开 Savia",
        "open_artcraft": "打开 ArtCraft",
        "open_settings": "打开设置",
        "open_browser": "打开浏览器",
        "new_window": "新建窗口",
        "browser": "浏览器",
        "dock_resize_tip": "上下拖动或滚动以调整 Dock 大小",
        "stack_tip": "已打开窗口与最近文档",
        "open_all_files": "在文件中全部打开 ↗",
        "close_all": "全部关闭",
        "close_all_tip": "关闭所有打开的窗口",
        "open_windows": "已打开窗口",
        "no_open_windows": "没有打开的窗口",
        "recent_docs_swipe": "最近文档 · 侧滑移至回收站",
        "no_recent_docs": "没有最近文档",
        "drop_to_trash": "✕  松开移至回收站",
        "drop_to_close": "✕  松开关闭",
        "click_open_swipe_trash": "点击打开 · 侧滑移至回收站",
        "click_focus_swipe_close": "点击聚焦 · 侧滑关闭",
        "close_all_open": "关闭所有打开的窗口",
        "close_all_open_n": "关闭所有打开的窗口 ({n})",
        "open_stack_list": "打开列表",
        "open_docs_folder": "打开文档文件夹",
        "minimize_all": "最小化所有窗口",
        "open_trash": "打开回收站",
        "empty_trash_n": "清空回收站 ({n} 项)",
        "trash_empty": "回收站为空",
        "trash_tip_full": "回收站 ({n} 项)",
        "trash_tip_empty": "回收站 (空)",
        "dock_size_sm": "Dock 大小：小 (32px)",
        "dock_size_md": "Dock 大小：中 (44px)",
        "dock_size_lg": "Dock 大小：大 (56px)",
        "dock_settings_dots": "Dock 设置...",
        "search_dots": "搜索...",
        "os_pretty": "Savia {ver} (基于 Debian {deb})",
        "os_title": "Savia {ver} · 基于 Debian {deb} ({arch})",
        "os_base": "基于 Debian {deb_full} ({codename}) 的 Linux 发行版",
        "vpn_none": "没有活动的 WireGuard 接口。",
        "days_full": "星期一,星期二,星期三,星期四,星期五,星期六,星期日",
        "days_short": "周一,周二,周三,周四,周五,周六,周日",
    },
}


def t(key: str, lang: str | None = None, **kwargs) -> str:
    lg = lang or get_lang()
    tbl = GTK_STRINGS.get(lg) or GTK_STRINGS["en"]
    val = tbl.get(key) or GTK_STRINGS["en"].get(key) or GTK_STRINGS["pt"].get(key) or key
    if kwargs:
        try:
            return val.format(**kwargs)
        except Exception:
            return val
    return val


def format_clock_short(dt: datetime | None = None, lang: str | None = None) -> str:
    now = dt or datetime.now()
    lg = lang or get_lang()
    days = t("days_short", lg).split(",")
    d = days[now.weekday()] if 0 <= now.weekday() < len(days) else ""
    return f"{d} {now.strftime('%H:%M')}"


def format_clock_full(dt: datetime | None = None, lang: str | None = None) -> str:
    now = dt or datetime.now()
    lg = lang or get_lang()
    days = t("days_full", lg).split(",")
    d = days[now.weekday()] if 0 <= now.weekday() < len(days) else ""
    if lg in ("en",):
        return f"{d}, {now.strftime('%b %d, %Y')}"
    if lg in ("ja", "zh"):
        return f"{now.strftime('%Y/%m/%d')} ({d})"
    return f"{d}, {now.strftime('%d/%m/%Y')}"


# ---------------------------------------------------------------------------
# Web UI Translation Dictionary (Canonical Portuguese -> Target Languages)
# Covers: settings.html, index.html, files.html, docs.html, tasks.html
# ---------------------------------------------------------------------------

WEB_DICT: dict[str, dict[str, str]] = {
    # --- Settings Sidebar & General ---
    "Ajustes": {"en": "Settings", "es": "Ajustes", "fr": "Paramètres", "de": "Einstellungen", "it": "Impostazioni", "ja": "設定", "zh": "设置"},
    "Motores de IA": {"en": "AI Engines", "es": "Motores de IA", "fr": "Moteurs d'IA", "de": "KI-Engines", "it": "Motori IA", "ja": "AI エンジン", "zh": "AI 引擎"},
    "Conectores MCP": {"en": "MCP Connectors", "es": "Conectores MCP", "fr": "Connecteurs MCP", "de": "MCP-Konnektoren", "it": "Connettori MCP", "ja": "MCP コネクタ", "zh": "MCP 连接器"},
    "Aparência & Dock": {"en": "Appearance & Dock", "es": "Apariencia y Dock", "fr": "Apparence & Dock", "de": "Darstellung & Dock", "it": "Aspetto e Dock", "ja": "外観と Dock", "zh": "外观与 Dock"},
    "Containers": {"en": "Containers", "es": "Contenedores", "fr": "Conteneurs", "de": "Container", "it": "Container", "ja": "コンテナ", "zh": "容器"},
    "VPN": {"en": "VPN", "es": "VPN", "fr": "VPN", "de": "VPN", "it": "VPN", "ja": "VPN", "zh": "VPN"},
    "Rede & SSH": {"en": "Network & SSH", "es": "Red y SSH", "fr": "Réseau & SSH", "de": "Netzwerk & SSH", "it": "Rete e SSH", "ja": "ネットワークと SSH", "zh": "网络与 SSH"},
    "Sistema": {"en": "System", "es": "Sistema", "fr": "Système", "de": "System", "it": "Sistema", "ja": "システム", "zh": "系统"},

    # --- Settings: System & Locale ---
    "Idioma do Sistema (Linux LANG)": {
        "en": "System Language (Linux LANG)",
        "es": "Idioma del Sistema (Linux LANG)",
        "fr": "Langue du système (Linux LANG)",
        "de": "Systemsprache (Linux LANG)",
        "it": "Lingua di sistema (Linux LANG)",
        "ja": "システム言語 (Linux LANG)",
        "zh": "系统语言 (Linux LANG)",
    },
    "Sandbox": {"en": "Sandbox", "es": "Sandbox", "fr": "Bac à sable", "de": "Sandbox", "it": "Sandbox", "ja": "サンドボックス", "zh": "沙盒"},

    # --- Settings: AI Engines & Mesh ---
    "Savia Mesh · Híbrida Automática (Blocos RTT)": {
        "en": "Savia Mesh · Automatic Hybrid (RTT Blocks)",
        "es": "Savia Mesh · Híbrida Automática (Bloques RTT)",
        "fr": "Savia Mesh · Hybride automatique (Blocs RTT)",
        "de": "Savia Mesh · Automatisch Hybrid (RTT-Blöcke)",
        "it": "Savia Mesh · Ibrida Automatica (Blocchi RTT)",
        "ja": "Savia Mesh · 自動ハイブリッド (RTT ブロック)",
        "zh": "Savia Mesh · 自动混合 (RTT 区块)",
    },
    "Modo de distribuição": {"en": "Distribution mode", "es": "Modo de distribución", "fr": "Mode de distribution", "de": "Verteilungsmodus", "it": "Modalità di distribuzione", "ja": "分散モード", "zh": "分发模式"},
    "Híbrido": {"en": "Hybrid", "es": "Híbrido", "fr": "Hybride", "de": "Hybrid", "it": "Ibrido", "ja": "ハイブリッド", "zh": "混合"},
    "Híbrido Auto": {"en": "Auto Hybrid", "es": "Híbrido Auto", "fr": "Hybride Auto", "de": "Auto-Hybrid", "it": "Ibrido Auto", "ja": "自動ハイブリッド", "zh": "自动混合"},
    "Fatiamento LAN (RPC)": {"en": "LAN Sharding (RPC)", "es": "Segmentación LAN (RPC)", "fr": "Partitionnement LAN (RPC)", "de": "LAN-Sharding (RPC)", "it": "Sharding LAN (RPC)", "ja": "LAN 分割 (RPC)", "zh": "局域网分片 (RPC)"},
    "Roteamento por Prompt": {"en": "Prompt Routing", "es": "Enrutamiento por Prompt", "fr": "Routage par Prompt", "de": "Prompt-Routing", "it": "Routing per Prompt", "ja": "プロンプトルーティング", "zh": "提示词路由"},
    "Local Direto": {"en": "Direct Local", "es": "Local Directo", "fr": "Local Direct", "de": "Direkt Lokal", "it": "Locale Diretto", "ja": "直接ローカル", "zh": "直接本地"},
    "Compartilhar nó (GPU/CPU/RPC)": {"en": "Share node (GPU/CPU/RPC)", "es": "Compartir nodo (GPU/CPU/RPC)", "fr": "Partager le nœud (GPU/CPU/RPC)", "de": "Knoten teilen (GPU/CPU/RPC)", "it": "Condividi nodo (GPU/CPU/RPC)", "ja": "ノードを共有 (GPU/CPU/RPC)", "zh": "共享节点 (GPU/CPU/RPC)"},
    "IP:porta de outro nó Savia (ex: 192.168.1.50:7777)": {
        "en": "IP:port of another Savia node (e.g. 192.168.1.50:7777)",
        "es": "IP:puerto de otro nodo Savia (ej.: 192.168.1.50:7777)",
        "fr": "IP:port d'un autre nœud Savia (ex. 192.168.1.50:7777)",
        "de": "IP:Port eines anderen Savia-Knotens (z. B. 192.168.1.50:7777)",
        "it": "IP:porta di un altro nodo Savia (es. 192.168.1.50:7777)",
        "ja": "他の Savia ノードの IP:ポート (例: 192.168.1.50:7777)",
        "zh": "其他 Savia 节点的 IP:端口 (如 192.168.1.50:7777)",
    },
    "Token do cluster ativo (digite para trocar)": {
        "en": "Cluster token active (type to replace)",
        "es": "Token del clúster activo (escribe para cambiar)",
        "fr": "Jeton de cluster actif (tapez pour modifier)",
        "de": "Cluster-Token aktiv (eingeben zum Ändern)",
        "it": "Token cluster attivo (digita per cambiare)",
        "ja": "クラスタートークン有効 (入力して変更)",
        "zh": "集群令牌已激活 (输入以更换)",
    },
    "Token do cluster (opcional em LAN, obrigatório em VPS)": {
        "en": "Cluster token (optional on LAN, required on VPS)",
        "es": "Token del clúster (opcional en LAN, obligatorio en VPS)",
        "fr": "Jeton de cluster (optionnel en LAN, requis sur VPS)",
        "de": "Cluster-Token (optional im LAN, Pflicht auf VPS)",
        "it": "Token cluster (opzionale in LAN, obbligatorio su VPS)",
        "ja": "クラスタートークン (LAN では任意、VPS では必須)",
        "zh": "集群令牌 (局域网可选，VPS 必填)",
    },
    "Adicionar": {"en": "Add", "es": "Añadir", "fr": "Ajouter", "de": "Hinzufügen", "it": "Aggiungi", "ja": "追加", "zh": "添加"},
    "Atualizar": {"en": "Refresh", "es": "Actualizar", "fr": "Actualiser", "de": "Aktualisieren", "it": "Aggiorna", "ja": "更新", "zh": "刷新"},
    "Salvar token": {"en": "Save token", "es": "Guardar token", "fr": "Enregistrer le jeton", "de": "Token speichern", "it": "Salva token", "ja": "トークンを保存", "zh": "保存令牌"},
    "Catálogo Git → Torrent (aria2c)": {"en": "Git → Torrent Catalog (aria2c)", "es": "Catálogo Git → Torrent (aria2c)", "fr": "Catalogue Git → Torrent (aria2c)", "de": "Git → Torrent-Katalog (aria2c)", "it": "Catalogo Git → Torrent (aria2c)", "ja": "Git → Torrent カタログ (aria2c)", "zh": "Git → Torrent 目录 (aria2c)"},
    "P2P Pronto": {"en": "P2P Ready", "es": "P2P Listo", "fr": "P2P Prêt", "de": "P2P Bereit", "it": "P2P Pronto", "ja": "P2P 準備完了", "zh": "P2P 就绪"},
    "Externos": {"en": "External Engines", "es": "Externos", "fr": "Externes", "de": "Extern", "it": "Esterni", "ja": "外部エンジン", "zh": "外部引擎"},
    "Instalado": {"en": "Installed", "es": "Instalado", "fr": "Installé", "de": "Installiert", "it": "Installato", "ja": "インストール済み", "zh": "已安装"},
    "Baixar": {"en": "Download", "es": "Descargar", "fr": "Télécharger", "de": "Herunterladen", "it": "Scarica", "ja": "ダウンロード", "zh": "下载"},
    "Tentar": {"en": "Retry", "es": "Reintentar", "fr": "Réessayer", "de": "Wiederholen", "it": "Riprova", "ja": "再試行", "zh": "重试"},
    "Conectado": {"en": "Connected", "es": "Conectado", "fr": "Connecté", "de": "Verbunden", "it": "Connesso", "ja": "接続済み", "zh": "已连接"},
    "Falta login": {"en": "Sign in required", "es": "Falta inicio de sesión", "fr": "Connexion requise", "de": "Anmeldung nötig", "it": "Accesso richiesto", "ja": "ログインが必要", "zh": "需要登录"},
    "Gerenciar": {"en": "Manage", "es": "Gestionar", "fr": "Gérer", "de": "Verwalten", "it": "Gestisci", "ja": "管理", "zh": "管理"},
    "Entrar": {"en": "Sign in", "es": "Iniciar sesión", "fr": "Se connecter", "de": "Anmelden", "it": "Accedi", "ja": "ログイン", "zh": "登录"},
    "Instalar": {"en": "Install", "es": "Instalar", "fr": "Installer", "de": "Installieren", "it": "Installa", "ja": "インストール", "zh": "安装"},
    "Ativo": {"en": "Active", "es": "Activo", "fr": "Actif", "de": "Aktiv", "it": "Attivo", "ja": "有効", "zh": "已启用"},
    "Parado": {"en": "Stopped", "es": "Detenido", "fr": "Arrêté", "de": "Gestoppt", "it": "Fermo", "ja": "停止中", "zh": "已停止"},
    "Parar": {"en": "Stop", "es": "Detener", "fr": "Arrêter", "de": "Stoppen", "it": "Ferma", "ja": "停止", "zh": "停止"},
    "Ativar": {"en": "Enable", "es": "Activar", "fr": "Activer", "de": "Aktivieren", "it": "Attiva", "ja": "有効化", "zh": "启用"},
    "Conectada": {"en": "Connected", "es": "Conectada", "fr": "Connecté", "de": "Verbunden", "it": "Connessa", "ja": "接続済み", "zh": "已连接"},
    "Desconectada": {"en": "Disconnected", "es": "Desconectada", "fr": "Déconnecté", "de": "Getrennt", "it": "Disconnessa", "ja": "未接続", "zh": "未连接"},
    "Nenhum container.": {"en": "No containers.", "es": "Ningún contenedor.", "fr": "Aucun conteneur.", "de": "Keine Container.", "it": "Nessun container.", "ja": "コンテナなし。", "zh": "无容器。"},
    "Sem interface ativa.": {"en": "No active interface.", "es": "Sin interfaz activa.", "fr": "Aucune interface active.", "de": "Keine aktive Schnittstelle.", "it": "Nessuna interfaccia attiva.", "ja": "アクティブなインターフェースなし。", "zh": "无活动接口。"},

    # --- Settings: Appearance & Dock ---
    "Tema & Papel de Parede (Savia Terracota)": {
        "en": "Theme & Wallpaper (Savia Terracota)",
        "es": "Tema y Fondo de Pantalla (Savia Terracota)",
        "fr": "Thème & Fond d'écran (Savia Terracota)",
        "de": "Design & Hintergrundbild (Savia Terracota)",
        "it": "Tema e Sfondo (Savia Terracota)",
        "ja": "テーマと壁紙 (Savia Terracota)",
        "zh": "主题与壁纸 (Savia Terracota)",
    },
    "Escuro": {"en": "Dark", "es": "Oscuro", "fr": "Sombre", "de": "Dunkel", "it": "Scuro", "ja": "ダーク", "zh": "深色"},
    "Claro": {"en": "Light", "es": "Claro", "fr": "Clair", "de": "Hell", "it": "Chiaro", "ja": "ライト", "zh": "浅色"},
    "Tamanho da Dock": {"en": "Dock Size", "es": "Tamaño del Dock", "fr": "Taille du Dock", "de": "Dock-Größe", "it": "Dimensione Dock", "ja": "Dock サイズ", "zh": "Dock 大小"},
    "Pequeno": {"en": "Small", "es": "Pequeño", "fr": "Petit", "de": "Klein", "it": "Piccolo", "ja": "小", "zh": "小"},
    "Padrão": {"en": "Default", "es": "Predeterminado", "fr": "Par défaut", "de": "Standard", "it": "Predefinito", "ja": "標準", "zh": "默认"},
    "Grande": {"en": "Large", "es": "Grande", "fr": "Grand", "de": "Groß", "it": "Grande", "ja": "大", "zh": "大"},

    # --- Settings: MCP Connectors ---
    "Conecte ferramentas externas (Jira, Cloudflare, Notion, Linear, GitHub, Stripe, Supabase ou MCP custom) direto ao Savia.": {
        "en": "Connect external tools (Jira, Cloudflare, Notion, Linear, GitHub, Stripe, Supabase, or custom MCP) directly to Savia.",
        "es": "Conecta herramientas externas (Jira, Cloudflare, Notion, Linear, GitHub, Stripe, Supabase o MCP personalizado) directo a Savia.",
        "fr": "Connectez des outils externes (Jira, Cloudflare, Notion, Linear, GitHub, Stripe, Supabase ou MCP personnalisé) à Savia.",
        "de": "Verbinde externe Tools (Jira, Cloudflare, Notion, Linear, GitHub, Stripe, Supabase oder eigenes MCP) direkt mit Savia.",
        "it": "Collega strumenti esterni (Jira, Cloudflare, Notion, Linear, GitHub, Stripe, Supabase o MCP personalizzati) direttamente a Savia.",
        "ja": "外部ツール (Jira, Cloudflare, Notion, Linear, GitHub, Stripe, Supabase またはカスタム MCP) を Savia に直接接続します。",
        "zh": "将外部工具（Jira、Cloudflare、Notion、Linear、GitHub、Stripe、Supabase 或自定义 MCP）直接连接到 Savia。",
    },
    "Importar JSON / CLI": {"en": "Import JSON / CLI", "es": "Importar JSON / CLI", "fr": "Importer JSON / CLI", "de": "JSON / CLI importieren", "it": "Importa JSON / CLI", "ja": "JSON / CLI をインポート", "zh": "导入 JSON / CLI"},
    "Importar JSON ou CLI": {"en": "Import JSON or CLI", "es": "Importar JSON o CLI", "fr": "Importer JSON ou CLI", "de": "JSON oder CLI importieren", "it": "Importa JSON o CLI", "ja": "JSON または CLI をインポート", "zh": "导入 JSON 或 CLI"},
    "+ Customizado": {"en": "+ Custom", "es": "+ Personalizado", "fr": "+ Personnalisé", "de": "+ Benutzerdefiniert", "it": "+ Personalizzato", "ja": "+ カスタム", "zh": "+ 自定义"},
    "Buscar conectores (Cloudflare, GitHub, Jira, Notion...)": {
        "en": "Search connectors (Cloudflare, GitHub, Jira, Notion...)",
        "es": "Buscar conectores (Cloudflare, GitHub, Jira, Notion...)",
        "fr": "Rechercher des connecteurs (Cloudflare, GitHub, Jira, Notion...)",
        "de": "Konnektoren suchen (Cloudflare, GitHub, Jira, Notion...)",
        "it": "Cerca connettori (Cloudflare, GitHub, Jira, Notion...)",
        "ja": "コネクタを検索 (Cloudflare, GitHub, Jira, Notion...)",
        "zh": "搜索连接器 (Cloudflare, GitHub, Jira, Notion...)",
    },
    "Código": {"en": "Code", "es": "Código", "fr": "Code", "de": "Code", "it": "Codice", "ja": "コード", "zh": "代码"},
    "← Voltar ao catálogo": {"en": "← Back to catalog", "es": "← Volver al catálogo", "fr": "← Retour au catalogue", "de": "← Zurück zum Katalog", "it": "← Torna al catalogo", "ja": "← カタログへ戻る", "zh": "← 返回目录"},
    "Conexão & Credenciais": {"en": "Connection & Credentials", "es": "Conexión y Credenciales", "fr": "Connexion & Identifiants", "de": "Verbindung & Zugangsdaten", "it": "Connessione e Credenziali", "ja": "接続と認証情報", "zh": "连接与凭据"},
    "Autenticação": {"en": "Authentication", "es": "Autenticación", "fr": "Authentification", "de": "Authentifizierung", "it": "Autenticazione", "ja": "認証", "zh": "身份验证"},
    "Desconectar OAuth": {"en": "Disconnect OAuth", "es": "Desconectar OAuth", "fr": "Déconnecter OAuth", "de": "OAuth trennen", "it": "Disconnetti OAuth", "ja": "OAuth を切断", "zh": "断开 OAuth"},
    "Cancelar": {"en": "Cancel", "es": "Cancelar", "fr": "Annuler", "de": "Abbrechen", "it": "Annulla", "ja": "キャンセル", "zh": "取消"},
    "Salvar": {"en": "Save", "es": "Guardar", "fr": "Enregistrer", "de": "Speichern", "it": "Salva", "ja": "保存", "zh": "保存"},
    "Salvo": {"en": "Saved", "es": "Guardado", "fr": "Enregistré", "de": "Gespeichert", "it": "Salvato", "ja": "保存済み", "zh": "已保存"},
    "Salvar e Testar": {"en": "Save & Test", "es": "Guardar y Probar", "fr": "Enregistrer & Tester", "de": "Speichern & Testen", "it": "Salva e Testa", "ja": "保存してテスト", "zh": "保存并测试"},
    "Testar": {"en": "Test", "es": "Probar", "fr": "Tester", "de": "Testen", "it": "Testa", "ja": "テスト", "zh": "测试"},
    "Remover": {"en": "Remove", "es": "Eliminar", "fr": "Supprimer", "de": "Entfernen", "it": "Rimuovi", "ja": "削除", "zh": "移除"},
    "Fechar": {"en": "Close", "es": "Cerrar", "fr": "Fermer", "de": "Schließen", "it": "Chiudi", "ja": "閉じる", "zh": "关闭"},
    "Confirmar": {"en": "Confirm", "es": "Confirmar", "fr": "Confirmer", "de": "Bestätigen", "it": "Conferma", "ja": "確認", "zh": "确认"},
    "Configurado": {"en": "Configured", "es": "Configurado", "fr": "Configuré", "de": "Konfiguriert", "it": "Configurato", "ja": "設定済み", "zh": "已配置"},
    "Não verificado": {"en": "Unverified", "es": "Sin verificar", "fr": "Non vérifié", "de": "Nicht verifiziert", "it": "Non verificato", "ja": "未確認", "zh": "未验证"},
    "Erro": {"en": "Error", "es": "Error", "fr": "Erreur", "de": "Fehler", "it": "Errore", "ja": "エラー", "zh": "错误"},
    "Novo": {"en": "New", "es": "Nuevo", "fr": "Nouveau", "de": "Neu", "it": "Nuovo", "ja": "新規", "zh": "新建"},
    "Leitura": {"en": "Read", "es": "Lectura", "fr": "Lecture", "de": "Lesen", "it": "Lettura", "ja": "読み取り", "zh": "只读"},
    "Escrita": {"en": "Write", "es": "Escritura", "fr": "Écriture", "de": "Schreiben", "it": "Scrittura", "ja": "書き込み", "zh": "写入"},
    "Revisão": {"en": "Review", "es": "Revisión", "fr": "Révision", "de": "Prüfen", "it": "Revisione", "ja": "確認", "zh": "审核"},
    "Permissão de Execução": {"en": "Execution Permission", "es": "Permiso de Ejecución", "fr": "Permission d'exécution", "de": "Ausführungsberechtigung", "it": "Permesso di esecuzione", "ja": "実行権限", "zh": "执行权限"},
    "Permissão padrão": {"en": "Default permission", "es": "Permiso predeterminado", "fr": "Permission par défaut", "de": "Standardberechtigung", "it": "Permesso predefinito", "ja": "デフォルト権限", "zh": "默认权限"},
    "Escopo no Chat": {"en": "Chat Scope", "es": "Alcance en el Chat", "fr": "Portée dans le Chat", "de": "Chat-Bereich", "it": "Ambito nella Chat", "ja": "チャット範囲", "zh": "聊天范围"},
    "Escopo inicial": {"en": "Initial scope", "es": "Alcance inicial", "fr": "Portée initiale", "de": "Anfangsbereich", "it": "Ambito iniziale", "ja": "初期範囲", "zh": "初始范围"},
    "Somente Leitura (mais seguro)": {"en": "Read-Only (safest)", "es": "Solo lectura (más seguro)", "fr": "Lecture seule (plus sûr)", "de": "Nur Lesen (am sichersten)", "it": "Solo lettura (più sicuro)", "ja": "読み取り専用 (最も安全)", "zh": "只读 (最安全)"},
    "Pedir Revisão antes de alterar": {"en": "Ask for review before changes", "es": "Pedir revisión antes de cambiar", "fr": "Demander validation avant modification", "de": "Vor Änderungen prüfen", "it": "Chiedi conferma prima di modificare", "ja": "変更前に確認を求める", "zh": "修改前请求确认"},
    "Automático (leitura e escrita)": {"en": "Automatic (read and write)", "es": "Automático (lectura y escritura)", "fr": "Automatique (lecture et écriture)", "de": "Automatisch (Lesen & Schreiben)", "it": "Automatico (lettura e scrittura)", "ja": "自動 (読み書き)", "zh": "自动 (读写)"},
    "Global (ativo por padrão nos chats)": {"en": "Global (enabled by default in chats)", "es": "Global (activo por defecto en chats)", "fr": "Global (actif par défaut dans les chats)", "de": "Global (standardmäßig in Chats aktiv)", "it": "Globale (attivo di default nelle chat)", "ja": "グローバル (チャットで既定有効)", "zh": "全局 (聊天中默认启用)"},
    "Global (disponível em todos os chats)": {"en": "Global (available in all chats)", "es": "Global (disponible en todos los chats)", "fr": "Global (disponible dans tous les chats)", "de": "Global (in allen Chats verfügbar)", "it": "Globale (disponibile in tutte le chat)", "ja": "グローバル (全チャットで利用可能)", "zh": "全局 (所有聊天可用)"},
    "Sob demanda (ativar no chat)": {"en": "On demand (enable in chat)", "es": "Bajo demanda (activar en el chat)", "fr": "À la demande (activer dans le chat)", "de": "Bei Bedarf (im Chat aktivieren)", "it": "Su richiesta (attiva nella chat)", "ja": "オンデマンド (チャットで有効化)", "zh": "按需 (在聊天中启用)"},
    "Sob demanda (ativar no seletor MCP)": {"en": "On demand (enable in MCP selector)", "es": "Bajo demanda (activar en el selector MCP)", "fr": "À la demande (sélecteur MCP)", "de": "Bei Bedarf (im MCP-Auswahlmenü)", "it": "Su richiesta (selettore MCP)", "ja": "オンデマンド (MCP セレクタで有効化)", "zh": "按需 (在 MCP 选择器启用)"},
    "Sem autenticação": {"en": "No authentication", "es": "Sin autenticación", "fr": "Sans authentification", "de": "Keine Authentifizierung", "it": "Nessuna autenticazione", "ja": "認証なし", "zh": "无认证"},
    "Sem autenticação (servidor público ou protegido por rede interna).": {"en": "No authentication (public server or protected by internal network).", "es": "Sin autenticación (servidor público o protegido por red interna).", "fr": "Sans authentification (serveur public ou réseau interne).", "de": "Keine Authentifizierung (öffentlicher oder interner Server).", "it": "Nessuna autenticazione (server pubblico o rete interna).", "ja": "認証なし (公開サーバーまたは内部ネットワーク保護)。", "zh": "无认证（公共服务器或内网保护）。"},
    "Nome do conector": {"en": "Connector name", "es": "Nombre del conector", "fr": "Nom du connecteur", "de": "Konnektorname", "it": "Nome connettore", "ja": "コネクタ名", "zh": "连接器名称"},
    "Transporte": {"en": "Transport", "es": "Transporte", "fr": "Transport", "de": "Transport", "it": "Trasporto", "ja": "トランスポート", "zh": "传输方式"},
    "URL do servidor MCP": {"en": "MCP server URL", "es": "URL del servidor MCP", "fr": "URL du serveur MCP", "de": "MCP-Server-URL", "it": "URL server MCP", "ja": "MCP サーバー URL", "zh": "MCP 服务器 URL"},
    "Comando": {"en": "Command", "es": "Comando", "fr": "Commande", "de": "Befehl", "it": "Comando", "ja": "コマンド", "zh": "命令"},
    "Argumentos (separados por espaço)": {"en": "Arguments (space-separated)", "es": "Argumentos (separados por espacio)", "fr": "Arguments (séparés par espace)", "de": "Argumente (durch Leerzeichen getrennt)", "it": "Argomenti (separati da spazio)", "ja": "引数 (スペース区切り)", "zh": "参数 (空格分隔)"},
    "Headers customizados": {"en": "Custom headers", "es": "Cabeceras personalizadas", "fr": "En-têtes personnalisés", "de": "Benutzerdefinierte Header", "it": "Header personalizzati", "ja": "カスタムヘッダー", "zh": "自定义请求头"},
    "Usuário": {"en": "User", "es": "Usuario", "fr": "Utilisateur", "de": "Benutzer", "it": "Utente", "ja": "ユーザー", "zh": "用户"},
    "Senha / API Token": {"en": "Password / API Token", "es": "Contraseña / API Token", "fr": "Mot de passe / Jeton API", "de": "Passwort / API-Token", "it": "Password / API Token", "ja": "パスワード / API トークン", "zh": "密码 / API 令牌"},
    "Opções avançadas (URL, transporte, escopo e rede local)": {"en": "Advanced options (URL, transport, scope & local network)", "es": "Opciones avanzadas (URL, transporte, alcance y red local)", "fr": "Options avancées (URL, transport, portée et réseau local)", "de": "Erweiterte Optionen (URL, Transport, Bereich & lokales Netz)", "it": "Opzioni avanzate (URL, trasporto, ambito e rete locale)", "ja": "詳細オプション (URL、トランスポート、範囲、ローカルネット)", "zh": "高级选项（URL、传输、范围与局域网）"},
    "Filtrar ferramentas por nome ou descrição...": {"en": "Filter tools by name or description...", "es": "Filtrar herramientas por nombre o descripción...", "fr": "Filtrer les outils par nom ou description...", "de": "Tools nach Name oder Beschreibung filtern...", "it": "Filtra strumenti per nome o descrizione...", "ja": "名前や説明でツールを絞り込む...", "zh": "按名称或描述筛选工具..."},
    "Configuração JSON ou comandos CLI": {"en": "JSON configuration or CLI commands", "es": "Configuración JSON o comandos CLI", "fr": "Configuration JSON ou commandes CLI", "de": "JSON-Konfiguration oder CLI-Befehle", "it": "Configurazione JSON o comandi CLI", "ja": "JSON 設定または CLI コマンド", "zh": "JSON 配置或 CLI 命令"},
    "Streamable HTTP (recomendado)": {"en": "Streamable HTTP (recommended)", "es": "Streamable HTTP (recomendado)", "fr": "Streamable HTTP (recommandé)", "de": "Streamable HTTP (empfohlen)", "it": "Streamable HTTP (consigliato)", "ja": "Streamable HTTP (推奨)", "zh": "Streamable HTTP (推荐)"},
    "SSE Remoto (legado)": {"en": "Remote SSE (legacy)", "es": "SSE Remoto (legado)", "fr": "SSE distant (hérité)", "de": "Remote-SSE (Legacy)", "it": "SSE Remoto (legacy)", "ja": "リモート SSE (レガシー)", "zh": "远程 SSE (旧版)"},
    "Stdio Local (subprocesso)": {"en": "Local Stdio (subprocess)", "es": "Stdio Local (subproceso)", "fr": "Stdio local (sous-processus)", "de": "Lokales Stdio (Subprozess)", "it": "Stdio Locale (sottoprocesso)", "ja": "ローカル Stdio (サブプロセス)", "zh": "本地 Stdio (子进程)"},
    "OAuth 2.1 (1 clique)": {"en": "OAuth 2.1 (1 click)", "es": "OAuth 2.1 (1 clic)", "fr": "OAuth 2.1 (1 clic)", "de": "OAuth 2.1 (1 Klick)", "it": "OAuth 2.1 (1 clic)", "ja": "OAuth 2.1 (1 クリック)", "zh": "OAuth 2.1 (一键)"},
    "Autenticação OAuth 2.1 (PKCE + DCR)": {"en": "OAuth 2.1 Authentication (PKCE + DCR)", "es": "Autenticación OAuth 2.1 (PKCE + DCR)", "fr": "Authentification OAuth 2.1 (PKCE + DCR)", "de": "OAuth 2.1-Authentifizierung (PKCE + DCR)", "it": "Autenticazione OAuth 2.1 (PKCE + DCR)", "ja": "OAuth 2.1 認証 (PKCE + DCR)", "zh": "OAuth 2.1 认证 (PKCE + DCR)"},
    "Variáveis de ambiente extras (CHAVE=VALOR, uma por linha)": {"en": "Extra environment variables (KEY=VALUE, one per line)", "es": "Variables de entorno extra (CLAVE=VALOR, una por línea)", "fr": "Variables d'environnement supplémentaires (CLÉ=VALEUR)", "de": "Zusätzliche Umgebungsvariablen (KEY=VALUE, eine pro Zeile)", "it": "Variabili d'ambiente extra (CHIAVE=VALORE, una per riga)", "ja": "追加の環境変数 (KEY=VALUE、1行に1つ)", "zh": "额外环境变量 (KEY=VALUE，每行一个)"},

    # --- Chat / Shell (index.html) ---
    "O que vamos fazer?": {"en": "What shall we build?", "es": "¿Qué vamos a hacer?", "fr": "Que faisons-nous ?", "de": "Was wollen wir tun?", "it": "Cosa facciamo?", "ja": "何をしましょうか？", "zh": "我们做什么？"},
    "Digite uma mensagem...": {"en": "Type a message...", "es": "Escribe un mensaje...", "fr": "Tapez un message...", "de": "Nachricht eingeben...", "it": "Scrivi un messaggio...", "ja": "メッセージを入力...", "zh": "输入消息..."},
    "Enviar": {"en": "Send", "es": "Enviar", "fr": "Envoyer", "de": "Senden", "it": "Invia", "ja": "送信", "zh": "发送"},
    "Áudio": {"en": "Voice", "es": "Voz", "fr": "Voix", "de": "Sprache", "it": "Voce", "ja": "音声", "zh": "语音"},
    "Recentes": {"en": "Recent", "es": "Recientes", "fr": "Récents", "de": "Zuletzt", "it": "Recenti", "ja": "最近", "zh": "最近"},
    "Recolher": {"en": "Collapse", "es": "Contraer", "fr": "Réduire", "de": "Einklappen", "it": "Comprimi", "ja": "折りたたむ", "zh": "收起"},
    "Mostrar barra": {"en": "Show sidebar", "es": "Mostrar barra", "fr": "Afficher la barre", "de": "Seitenleiste anzeigen", "it": "Mostra barra", "ja": "サイドバーを表示", "zh": "显示侧边栏"},
    "+ Motores": {"en": "+ Engines", "es": "+ Motores", "fr": "+ Moteurs", "de": "+ Engines", "it": "+ Motori", "ja": "+ エンジン", "zh": "+ 引擎"},
    "Savia Local": {"en": "Savia Local", "es": "Savia Local", "fr": "Savia Local", "de": "Savia Lokal", "it": "Savia Locale", "ja": "Savia ローカル", "zh": "Savia 本地"},
    "Copiar": {"en": "Copy", "es": "Copiar", "fr": "Copier", "de": "Kopieren", "it": "Copia", "ja": "コピー", "zh": "复制"},
    "Copiado": {"en": "Copied", "es": "Copiado", "fr": "Copié", "de": "Kopiert", "it": "Copiato", "ja": "コピー済み", "zh": "已复制"},
    "Copiar resposta": {"en": "Copy response", "es": "Copiar respuesta", "fr": "Copier la réponse", "de": "Antwort kopieren", "it": "Copia risposta", "ja": "回答をコピー", "zh": "复制回复"},
    "Limpar": {"en": "Clear", "es": "Limpiar", "fr": "Effacer", "de": "Leeren", "it": "Pulisci", "ja": "クリア", "zh": "清除"},
    "Abrir Arquivos": {"en": "Open Files", "es": "Abrir Archivos", "fr": "Ouvrir Fichiers", "de": "Dateien öffnen", "it": "Apri File", "ja": "ファイルを開く", "zh": "打开文件"},
    "Abrir Documentos": {"en": "Open Documents", "es": "Abrir Documentos", "fr": "Ouvrir Documents", "de": "Dokumente öffnen", "it": "Apri Documenti", "ja": "ドキュメントを開く", "zh": "打开文档"},
    "Conectores MCP ativos nesta conversa": {"en": "Active MCP connectors in this chat", "es": "Conectores MCP activos en este chat", "fr": "Connecteurs MCP actifs dans ce chat", "de": "Aktive MCP-Konnektoren in diesem Chat", "it": "Connettori MCP attivi in questa chat", "ja": "このチャットで有効な MCP コネクタ", "zh": "此会话中启用的 MCP 连接器"},
    "Gerenciar Conectores MCP": {"en": "Manage MCP Connectors", "es": "Gestionar Conectores MCP", "fr": "Gérer les connecteurs MCP", "de": "MCP-Konnektoren verwalten", "it": "Gestisci Connettori MCP", "ja": "MCP コネクタを管理", "zh": "管理 MCP 连接器"},
    "Conecte Jira, Cloudflare, Notion, Linear, GitHub ou servidores MCP customizados em 1 clique.": {
        "en": "Connect Jira, Cloudflare, Notion, Linear, GitHub, or custom MCP servers in 1 click.",
        "es": "Conecta Jira, Cloudflare, Notion, Linear, GitHub o servidores MCP personalizados en 1 clic.",
        "fr": "Connectez Jira, Cloudflare, Notion, Linear, GitHub ou des serveurs MCP personnalisés en 1 clic.",
        "de": "Verbinde Jira, Cloudflare, Notion, Linear, GitHub oder eigene MCP-Server mit 1 Klick.",
        "it": "Collega Jira, Cloudflare, Notion, Linear, GitHub o server MCP personalizzati in 1 clic.",
        "ja": "Jira、Cloudflare、Notion、Linear、GitHub やカスタム MCP サーバーを1クリックで接続。",
        "zh": "一键连接 Jira、Cloudflare、Notion、Linear、GitHub 或自定义 MCP 服务器。",
    },
    "Cálculo verificado em sandbox": {"en": "Calculation verified in sandbox", "es": "Cálculo verificado en sandbox", "fr": "Calcul vérifié en bac à sable", "de": "Berechnung in Sandbox verifiziert", "it": "Calcolo verificato in sandbox", "ja": "サンドボックスで計算検証済み", "zh": "已在沙盒中验证计算"},
    "Quebrar linhas longas": {"en": "Wrap long lines", "es": "Ajustar líneas largas", "fr": "Retour à la ligne", "de": "Lange Zeilen umbrechen", "it": "A capo automatico", "ja": "長い行を折り返す", "zh": "自动换行"},
    "Nova conversa": {"en": "New chat", "es": "Nuevo chat", "fr": "Nouveau chat", "de": "Neuer Chat", "it": "Nuova chat", "ja": "新しいチャット", "zh": "新建对话"},

    # --- Files (files.html) ---
    "Arquivos — Savia": {"en": "Files — Savia", "es": "Archivos — Savia", "fr": "Fichiers — Savia", "de": "Dateien — Savia", "it": "File — Savia", "ja": "ファイル — Savia", "zh": "文件 — Savia"},
    "Favoritos": {"en": "Favorites", "es": "Favoritos", "fr": "Favoris", "de": "Favoriten", "it": "Preferiti", "ja": "お気に入り", "zh": "收藏夹"},
    "Documentos": {"en": "Documents", "es": "Documentos", "fr": "Documents", "de": "Dokumente", "it": "Documenti", "ja": "ドキュメント", "zh": "文档"},
    "Downloads": {"en": "Downloads", "es": "Descargas", "fr": "Téléchargements", "de": "Downloads", "it": "Download", "ja": "ダウンロード", "zh": "下载"},
    "Pasta Pessoal": {"en": "Home", "es": "Carpeta Personal", "fr": "Dossier personnel", "de": "Persönlicher Ordner", "it": "Home", "ja": "ホーム", "zh": "主目录"},
    "Lixeira": {"en": "Trash", "es": "Papelera", "fr": "Corbeille", "de": "Papierkorb", "it": "Cestino", "ja": "ゴミ箱", "zh": "回收站"},
    "Sistema (/)": {"en": "System (/)", "es": "Sistema (/)", "fr": "Système (/)", "de": "System (/)", "it": "Sistema (/)", "ja": "システム (/)", "zh": "系统 (/)"},
    "Voltar": {"en": "Back", "es": "Atrás", "fr": "Précédent", "de": "Zurück", "it": "Indietro", "ja": "戻る", "zh": "返回"},
    "Avançar": {"en": "Forward", "es": "Adelante", "fr": "Suivant", "de": "Vorwärts", "it": "Avanti", "ja": "進む", "zh": "前进"},
    "Buscar": {"en": "Search", "es": "Buscar", "fr": "Rechercher", "de": "Suchen", "it": "Cerca", "ja": "検索", "zh": "搜索"},
    "+ Nova Pasta": {"en": "+ New Folder", "es": "+ Nueva Carpeta", "fr": "+ Nouveau dossier", "de": "+ Neuer Ordner", "it": "+ Nuova Cartella", "ja": "+ 新しいフォルダ", "zh": "+ 新建文件夹"},
    "+ Pasta": {"en": "+ Folder", "es": "+ Carpeta", "fr": "+ Dossier", "de": "+ Ordner", "it": "+ Cartella", "ja": "+ フォルダ", "zh": "+ 文件夹"},
    "Nova pasta": {"en": "New folder", "es": "Nueva carpeta", "fr": "Nouveau dossier", "de": "Neuer Ordner", "it": "Nuova cartella", "ja": "新しいフォルダ", "zh": "新建文件夹"},
    "Ajustes de Arquivos": {"en": "File Settings", "es": "Ajustes de Archivos", "fr": "Paramètres des fichiers", "de": "Dateieinstellungen", "it": "Impostazioni File", "ja": "ファイル設定", "zh": "文件设置"},
    "Caminho": {"en": "Path", "es": "Ruta", "fr": "Chemin", "de": "Pfad", "it": "Percorso", "ja": "パス", "zh": "路径"},
    "Nome": {"en": "Name", "es": "Nombre", "fr": "Nom", "de": "Name", "it": "Nome", "ja": "名前", "zh": "名称"},
    "Tamanho": {"en": "Size", "es": "Tamaño", "fr": "Taille", "de": "Größe", "it": "Dimensione", "ja": "サイズ", "zh": "大小"},
    "Tipo": {"en": "Type", "es": "Tipo", "fr": "Type", "de": "Typ", "it": "Tipo", "ja": "種類", "zh": "类型"},
    "Modificado": {"en": "Modified", "es": "Modificado", "fr": "Modifié", "de": "Geändert", "it": "Modificato", "ja": "更新日時", "zh": "修改时间"},
    "Grade de ícones": {"en": "Icon grid", "es": "Cuadrícula de iconos", "fr": "Grille d'icônes", "de": "Symbolraster", "it": "Griglia icone", "ja": "アイコングリッド", "zh": "图标网格"},
    "Lista detalhada": {"en": "Detailed list", "es": "Lista detallada", "fr": "Liste détaillée", "de": "Detailansicht", "it": "Elenco dettagliato", "ja": "詳細リスト", "zh": "详细列表"},
    "Modo de visualização": {"en": "View mode", "es": "Modo de vista", "fr": "Mode d'affichage", "de": "Ansichtsmodus", "it": "Modalità vista", "ja": "表示モード", "zh": "视图模式"},
    "Pré-visualização (Espaço)": {"en": "Quick Look (Space)", "es": "Vista previa (Espacio)", "fr": "Aperçu rapide (Espace)", "de": "Vorschau (Leertaste)", "it": "Anteprima (Spazio)", "ja": "クイックルック (Space)", "zh": "快速预览 (空格)"},
    "Carregando...": {"en": "Loading...", "es": "Cargando...", "fr": "Chargement...", "de": "Laden...", "it": "Caricamento...", "ja": "読み込み中...", "zh": "加载中..."},
    "Carregando pré-visualização...": {"en": "Loading preview...", "es": "Cargando vista previa...", "fr": "Chargement de l'aperçu...", "de": "Vorschau wird geladen...", "it": "Caricamento anteprima...", "ja": "プレビューを読み込み中...", "zh": "正在加载预览..."},
    "Renomear": {"en": "Rename", "es": "Renombrar", "fr": "Renommer", "de": "Umbenennen", "it": "Rinomina", "ja": "名前を変更", "zh": "重命名"},
    "Duplicar": {"en": "Duplicate", "es": "Duplicar", "fr": "Dupliquer", "de": "Duplizieren", "it": "Duplica", "ja": "複製", "zh": "复制"},
    "Mover para Lixeira": {"en": "Move to Trash", "es": "Mover a la Papelera", "fr": "Mettre à la Corbeille", "de": "In den Papierkorb", "it": "Sposta nel Cestino", "ja": "ゴミ箱へ移動", "zh": "移至回收站"},
    "Restaurar Arquivo": {"en": "Restore File", "es": "Restaurar Archivo", "fr": "Restaurer le fichier", "de": "Datei wiederherstellen", "it": "Ripristina File", "ja": "ファイルを復元", "zh": "恢复文件"},
    "Excluir Permanentemente": {"en": "Delete Permanently", "es": "Eliminar Permanentemente", "fr": "Supprimer définitivement", "de": "Endgültig löschen", "it": "Elimina definitivamente", "ja": "完全に削除", "zh": "永久删除"},
    "Esvaziar Lixeira": {"en": "Empty Trash", "es": "Vaciar Papelera", "fr": "Vider la Corbeille", "de": "Papierkorb leeren", "it": "Svuota Cestino", "ja": "ゴミ箱を空にする", "zh": "清空回收站"},
    "Itens na Lixeira podem ser restaurados ou apagados permanentemente.": {
        "en": "Items in Trash can be restored or permanently deleted.",
        "es": "Los elementos en la Papelera pueden restaurarse o eliminarse permanentemente.",
        "fr": "Les éléments de la Corbeille peuvent être restaurés ou supprimés définitivement.",
        "de": "Elemente im Papierkorb können wiederhergestellt oder endgültig gelöscht werden.",
        "it": "Gli elementi nel Cestino possono essere ripristinati o eliminati definitivamente.",
        "ja": "ゴミ箱内の項目は復元するか完全に削除できます。",
        "zh": "回收站中的项目可以还原或永久删除。",
    },

    # --- Docs (docs.html) ---
    "+ Novo": {"en": "+ New", "es": "+ Nuevo", "fr": "+ Nouveau", "de": "+ Neu", "it": "+ Nuovo", "ja": "+ 新規", "zh": "+ 新建"},
    "+ Novo Documento (.md)": {"en": "+ New Document (.md)", "es": "+ Nuevo Documento (.md)", "fr": "+ Nouveau document (.md)", "de": "+ Neues Dokument (.md)", "it": "+ Nuovo Documento (.md)", "ja": "+ 新規ドキュメント (.md)", "zh": "+ 新建文档 (.md)"},
    "+ Nova Planilha (.csv)": {"en": "+ New Spreadsheet (.csv)", "es": "+ Nueva Hoja (.csv)", "fr": "+ Nouvelle feuille (.csv)", "de": "+ Neue Tabelle (.csv)", "it": "+ Nuovo Foglio (.csv)", "ja": "+ 新規スプレッドシート (.csv)", "zh": "+ 新建表格 (.csv)"},
    "+ Linha": {"en": "+ Row", "es": "+ Fila", "fr": "+ Ligne", "de": "+ Zeile", "it": "+ Riga", "ja": "+ 行", "zh": "+ 行"},
    "+ Coluna": {"en": "+ Column", "es": "+ Columna", "fr": "+ Colonne", "de": "+ Spalte", "it": "+ Colonna", "ja": "+ 列", "zh": "+ 列"},
    "Filtrar documentos...": {"en": "Filter documents...", "es": "Filtrar documentos...", "fr": "Filtrer les documents...", "de": "Dokumente filtern...", "it": "Filtra documenti...", "ja": "ドキュメントを絞り込む...", "zh": "筛选文档..."},
    "Nenhum documento encontrado": {"en": "No documents found", "es": "No se encontraron documentos", "fr": "Aucun document trouvé", "de": "Keine Dokumente gefunden", "it": "Nessun documento trovato", "ja": "ドキュメントが見つかりません", "zh": "未找到文档"},
    "Novo documento": {"en": "New document", "es": "Nuevo documento", "fr": "Nouveau document", "de": "Neues Dokument", "it": "Nuovo documento", "ja": "新規ドキュメント", "zh": "新建文档"},
    "Documento": {"en": "Document", "es": "Documento", "fr": "Document", "de": "Dokument", "it": "Documento", "ja": "ドキュメント", "zh": "文档"},
    "Planilha": {"en": "Spreadsheet", "es": "Hoja de cálculo", "fr": "Feuille de calcul", "de": "Tabelle", "it": "Foglio di calcolo", "ja": "スプレッドシート", "zh": "电子表格"},
    "Nota de texto": {"en": "Text note", "es": "Nota de texto", "fr": "Note texte", "de": "Textnotiz", "it": "Nota di testo", "ja": "テキストメモ", "zh": "文本笔记"},
    "Criar": {"en": "Create", "es": "Crear", "fr": "Créer", "de": "Erstellen", "it": "Crea", "ja": "作成", "zh": "创建"},
    "Pronto": {"en": "Ready", "es": "Listo", "fr": "Prêt", "de": "Bereit", "it": "Pronto", "ja": "準備完了", "zh": "就绪"},
    "Formatar": {"en": "Format", "es": "Formatear", "fr": "Formater", "de": "Formatieren", "it": "Formatta", "ja": "フォーマット", "zh": "格式化"},
    "Exportar .docx": {"en": "Export .docx", "es": "Exportar .docx", "fr": "Exporter .docx", "de": ".docx exportieren", "it": "Esporta .docx", "ja": ".docx エクスポート", "zh": "导出 .docx"},
    "Copiar p/ Google": {"en": "Copy for Google", "es": "Copiar para Google", "fr": "Copier pour Google", "de": "Für Google kopieren", "it": "Copia per Google", "ja": "Google 用にコピー", "zh": "复制到 Google"},
    "Abrir Google Docs": {"en": "Open Google Docs", "es": "Abrir Google Docs", "fr": "Ouvrir Google Docs", "de": "Google Docs öffnen", "it": "Apri Google Docs", "ja": "Google Docs を開く", "zh": "打开 Google Docs"},
    "Google Documentos": {"en": "Google Docs", "es": "Google Docs", "fr": "Google Docs", "de": "Google Docs", "it": "Google Docs", "ja": "Google ドキュメント", "zh": "Google 文档"},
    "Google Planilhas": {"en": "Google Sheets", "es": "Google Sheets", "fr": "Google Sheets", "de": "Google Sheets", "it": "Google Fogli", "ja": "Google スプレッドシート", "zh": "Google 表格"},
    "Nuvem (Web Apps)": {"en": "Cloud (Web Apps)", "es": "Nube (Web Apps)", "fr": "Cloud (Web Apps)", "de": "Cloud (Web-Apps)", "it": "Cloud (Web App)", "ja": "クラウド (Web アプリ)", "zh": "云端 (Web 应用)"},
    "Alterações não salvas": {"en": "Unsaved changes", "es": "Cambios sin guardar", "fr": "Modifications non enregistrées", "de": "Ungespeicherte Änderungen", "it": "Modifiche non salvate", "ja": "未保存の変更", "zh": "未保存的更改"},
    "Ctrl+S para salvar": {"en": "Ctrl+S to save", "es": "Ctrl+S para guardar", "fr": "Ctrl+S pour enregistrer", "de": "Strg+S zum Speichern", "it": "Ctrl+S per salvare", "ja": "Ctrl+S で保存", "zh": "Ctrl+S 保存"},
    "Alternar barra lateral": {"en": "Toggle sidebar", "es": "Alternar barra lateral", "fr": "Afficher/masquer la barre", "de": "Seitenleiste umschalten", "it": "Mostra/nascondi barra", "ja": "サイドバー切替", "zh": "切换侧边栏"},
    "Pré-visualização de documento Word (.docx). Para edição colaborativa na nuvem, abra no Google Documentos.": {
        "en": "Word document (.docx) preview. For collaborative cloud editing, open in Google Docs.",
        "es": "Vista previa de documento Word (.docx). Para edición colaborativa en la nube, ábrelo en Google Docs.",
        "fr": "Aperçu du document Word (.docx). Pour l'édition collaborative, ouvrez dans Google Docs.",
        "de": "Word-Dokumentvorschau (.docx). Für gemeinsames Bearbeiten in Google Docs öffnen.",
        "it": "Anteprima documento Word (.docx). Per la modifica collaborativa, apri in Google Docs.",
        "ja": "Word (.docx) のプレビューです。共同編集は Google ドキュメントで開いてください。",
        "zh": "Word (.docx) 文档预览。如需云端协作编辑，请在 Google 文档中打开。",
    },

    # --- Task Manager (tasks.html) ---
    "Gerenciador de Tarefas — Savia": {"en": "Task Manager — Savia", "es": "Monitor de Tareas — Savia", "fr": "Gestionnaire de tâches — Savia", "de": "Task-Manager — Savia", "it": "Monitor attività — Savia", "ja": "タスクマネージャー — Savia", "zh": "任务管理器 — Savia"},
    "Janelas Abertas": {"en": "Open Windows", "es": "Ventanas Abiertas", "fr": "Fenêtres ouvertes", "de": "Offene Fenster", "it": "Finestre aperte", "ja": "開いているウィンドウ", "zh": "已打开窗口"},
    "Processos & IA": {"en": "Processes & AI", "es": "Procesos e IA", "fr": "Processus & IA", "de": "Prozesse & KI", "it": "Processi e IA", "ja": "プロセスと AI", "zh": "进程与 AI"},
    "IA & Serviços": {"en": "AI & Services", "es": "IA y Servicios", "fr": "IA & Services", "de": "KI & Dienste", "it": "IA e Servizi", "ja": "AI とサービス", "zh": "AI 与服务"},
    "Processos": {"en": "Processes", "es": "Procesos", "fr": "Processus", "de": "Prozesse", "it": "Processi", "ja": "プロセス", "zh": "进程"},
    "Memória RAM": {"en": "RAM Memory", "es": "Memoria RAM", "fr": "Mémoire RAM", "de": "Arbeitsspeicher", "it": "Memoria RAM", "ja": "RAM メモリ", "zh": "内存 RAM"},
    "Ao vivo (2s)": {"en": "Live (2s)", "es": "En vivo (2s)", "fr": "En direct (2s)", "de": "Live (2s)", "it": "Live (2s)", "ja": "ライブ (2秒)", "zh": "实时 (2秒)"},
    "Mesh pronta": {"en": "Mesh ready", "es": "Mesh lista", "fr": "Mesh prêt", "de": "Mesh bereit", "it": "Mesh pronta", "ja": "Mesh 準備完了", "zh": "Mesh 就绪"},
    "Savia Mesh Híbrida": {"en": "Savia Hybrid Mesh", "es": "Savia Mesh Híbrida", "fr": "Savia Mesh Hybride", "de": "Savia Hybrid-Mesh", "it": "Savia Mesh Ibrida", "ja": "Savia ハイブリッド Mesh", "zh": "Savia 混合 Mesh"},
    "Fechar todas": {"en": "Close all", "es": "Cerrar todas", "fr": "Tout fermer", "de": "Alle schließen", "it": "Chiudi tutte", "ja": "すべて閉じる", "zh": "全部关闭"},
    "Fechar todos os aplicativos": {"en": "Close all applications", "es": "Cerrar todas las aplicaciones", "fr": "Fermer toutes les applications", "de": "Alle Apps schließen", "it": "Chiudi tutte le applicazioni", "ja": "すべてのアプリを閉じる", "zh": "关闭所有应用"},
    "Arraste uma janela p/ lado para fechar": {"en": "Swipe a window sideways to close", "es": "Desliza una ventana para cerrar", "fr": "Glissez une fenêtre pour la fermer", "de": "Fenster seitlich wischen zum Schließen", "it": "Trascina di lato una finestra per chiuderla", "ja": "ウィンドウを横にスワイプして閉じる", "zh": "侧滑窗口以关闭"},
    "Filtrar janela ou processo…": {"en": "Filter window or process…", "es": "Filtrar ventana o proceso…", "fr": "Filtrer fenêtre ou processus…", "de": "Fenster oder Prozess filtern…", "it": "Filtra finestra o processo…", "ja": "ウィンドウやプロセスを絞り込む…", "zh": "筛选窗口或进程…"},
    "Mostrar sistema": {"en": "Show system", "es": "Mostrar sistema", "fr": "Afficher système", "de": "System anzeigen", "it": "Mostra sistema", "ja": "システムを表示", "zh": "显示系统"},
    "Focar": {"en": "Focus", "es": "Enfocar", "fr": "Activer", "de": "Fokus", "it": "Attiva", "ja": "表示", "zh": "聚焦"},
    "Minimizar": {"en": "Minimize", "es": "Minimizar", "fr": "Réduire", "de": "Minimieren", "it": "Riduci", "ja": "最小化", "zh": "最小化"},
    "Encerrar": {"en": "Terminate", "es": "Terminar", "fr": "Terminer", "de": "Beenden", "it": "Termina", "ja": "終了", "zh": "结束"},
    "Forçar": {"en": "Force kill", "es": "Forzar", "fr": "Forcer", "de": "Erzwingen", "it": "Forza", "ja": "強制終了", "zh": "强制结束"},
    "Esta janela": {"en": "This window", "es": "Esta ventana", "fr": "Cette fenêtre", "de": "Dieses Fenster", "it": "Questa finestra", "ja": "このウィンドウ", "zh": "当前窗口"},
    "Protegido": {"en": "Protected", "es": "Protegido", "fr": "Protégé", "de": "Geschützt", "it": "Protetto", "ja": "保護済み", "zh": "受保护"},
    "Estado": {"en": "Status", "es": "Estado", "fr": "État", "de": "Status", "it": "Stato", "ja": "状態", "zh": "状态"},
    "Ação": {"en": "Action", "es": "Acción", "fr": "Action", "de": "Aktion", "it": "Azione", "ja": "操作", "zh": "操作"},
    "Carregando núcleos…": {"en": "Loading cores…", "es": "Cargando núcleos…", "fr": "Chargement des cœurs…", "de": "Kerne werden geladen…", "it": "Caricamento core…", "ja": "コア読み込み中…", "zh": "正在加载核心…"},
    "Modelos carregados no Ollama": {"en": "Models loaded in Ollama", "es": "Modelos cargados en Ollama", "fr": "Modèles chargés dans Ollama", "de": "In Ollama geladene Modelle", "it": "Modelli caricati in Ollama", "ja": "Ollama に読み込まれたモデル", "zh": "Ollama 已加载的模型"},
    "Nenhum modelo residente em RAM no momento (sobe sob demanda).": {
        "en": "No model resident in RAM right now (loads on demand).",
        "es": "Ningún modelo en RAM ahora mismo (carga bajo demanda).",
        "fr": "Aucun modèle en RAM actuellement (chargement à la demande).",
        "de": "Derzeit kein Modell im RAM (wird bei Bedarf geladen).",
        "it": "Nessun modello in RAM al momento (si carica su richiesta).",
        "ja": "現在 RAM に常駐しているモデルはありません (オンデマンドで読み込み)。",
        "zh": "当前内存中没有常驻模型（按需加载）。",
    },
    "Nenhum processo de IA ativo.": {"en": "No active AI processes.", "es": "Ningún proceso de IA activo.", "fr": "Aucun processus IA actif.", "de": "Keine aktiven KI-Prozesse.", "it": "Nessun processo IA attivo.", "ja": "アクティブな AI プロセスはありません。", "zh": "无活动 AI 进程。"},
    "Nenhuma janela aberta correspondente.": {"en": "No matching open windows.", "es": "No hay ventanas abiertas coincidentes.", "fr": "Aucune fenêtre ouverte correspondante.", "de": "Keine passenden offenen Fenster.", "it": "Nessuna finestra aperta corrispondente.", "ja": "一致する開いているウィンドウはありません。", "zh": "没有匹配的打开窗口。"},
    "Serviço / Processo de IA": {"en": "AI Service / Process", "es": "Servicio / Proceso de IA", "fr": "Service / Processus IA", "de": "KI-Dienst / Prozess", "it": "Servizio / Processo IA", "ja": "AI サービス / プロセス", "zh": "AI 服务 / 进程"},

    # --- Reactive Inbox & Contacts (inbox.html) ---
    "Inbox & Contatos — Savia": {"en": "Inbox & Contacts — Savia", "es": "Bandeja y Contactos — Savia", "fr": "Boîte & Contacts — Savia", "de": "Posteingang & Kontakte — Savia", "it": "Posta & Contatti — Savia", "ja": "受信トレイと連絡先 — Savia", "zh": "收件箱与联系人 — Savia"},
    "Inbox Reativa": {"en": "Reactive Inbox", "es": "Bandeja Reactiva", "fr": "Boîte réactive", "de": "Reaktiver Posteingang", "it": "Posta Reattiva", "ja": "リアクティブ受信箱", "zh": "响应式收件箱"},
    "Inbox & Respostas": {"en": "Inbox & Replies", "es": "Bandeja y Respuestas", "fr": "Boîte & Réponses", "de": "Posteingang & Antworten", "it": "Posta & Risposte", "ja": "受信トレイと返信", "zh": "收件箱与回复"},
    "Contatos": {"en": "Contacts", "es": "Contactos", "fr": "Contacts", "de": "Kontakte", "it": "Contatti", "ja": "連絡先", "zh": "联系人"},
    "Contatos Cadastrados": {"en": "Registered Contacts", "es": "Contactos Registrados", "fr": "Contacts enregistrés", "de": "Registrierte Kontakte", "it": "Contatti Registrati", "ja": "登録済み連絡先", "zh": "已登记联系人"},
    "Canais": {"en": "Channels", "es": "Canales", "fr": "Canaux", "de": "Kanäle", "it": "Canali", "ja": "チャネル", "zh": "渠道"},
    "Todos os canais": {"en": "All channels", "es": "Todos los canales", "fr": "Tous les canaux", "de": "Alle Kanäle", "it": "Tutti i canali", "ja": "すべてのチャネル", "zh": "所有渠道"},
    "Outros": {"en": "Other", "es": "Otros", "fr": "Autres", "de": "Andere", "it": "Altri", "ja": "その他", "zh": "其他"},
    "Respondidas": {"en": "Replied", "es": "Respondidas", "fr": "Répondues", "de": "Beantwortet", "it": "Risposte", "ja": "返信済み", "zh": "已回复"},
    "Todas": {"en": "All", "es": "Todas", "fr": "Toutes", "de": "Alle", "it": "Tutte", "ja": "すべて", "zh": "全部"},
    "Semi-automático": {"en": "Semi-automatic", "es": "Semiautomático", "fr": "Semi-automatique", "de": "Halbautomatisch", "it": "Semi-automatico", "ja": "半自動", "zh": "半自动"},
    "Semi-automático (Aprovar)": {"en": "Semi-automatic (Approve)", "es": "Semiautomático (Aprobar)", "fr": "Semi-automatique (Approuver)", "de": "Halbautomatisch (Genehmigen)", "it": "Semi-automatico (Approva)", "ja": "半自動 (承認制)", "zh": "半自动 (需审批)"},
    "Automático": {"en": "Automatic", "es": "Automático", "fr": "Automatique", "de": "Automatisch", "it": "Automatico", "ja": "自動", "zh": "自动"},
    "Ignorar": {"en": "Ignore", "es": "Ignorar", "fr": "Ignorer", "de": "Ignorieren", "it": "Ignora", "ja": "無視", "zh": "忽略"},
    "Novo contato": {"en": "New contact", "es": "Nuevo contacto", "fr": "Nouveau contact", "de": "Neuer Kontakt", "it": "Nuovo contatto", "ja": "新規連絡先", "zh": "新联系人"},
    "+ Novo Contato": {"en": "+ New Contact", "es": "+ Nuevo Contacto", "fr": "+ Nouveau contact", "de": "+ Neuer Kontakt", "it": "+ Nuovo Contatto", "ja": "+ 新規連絡先", "zh": "+ 新建联系人"},
    "Editar Contato": {"en": "Edit Contact", "es": "Editar Contacto", "fr": "Modifier le contact", "de": "Kontakt bearbeiten", "it": "Modifica Contatto", "ja": "連絡先を編集", "zh": "编辑联系人"},
    "Salvar Contato": {"en": "Save Contact", "es": "Guardar Contacto", "fr": "Enregistrer le contact", "de": "Kontakt speichern", "it": "Salva Contatto", "ja": "連絡先を保存", "zh": "保存联系人"},
    "Editar": {"en": "Edit", "es": "Editar", "fr": "Modifier", "de": "Bearbeiten", "it": "Modifica", "ja": "編集", "zh": "编辑"},
    "Regerar": {"en": "Regenerate", "es": "Regenerar", "fr": "Régénérer", "de": "Neu generieren", "it": "Rigenera", "ja": "再生成", "zh": "重新生成"},
    "Aprovada": {"en": "Approved", "es": "Aprobada", "fr": "Approuvée", "de": "Genehmigt", "it": "Approvata", "ja": "承認済み", "zh": "已批准"},
    "Aprovar & Copiar + Focar App": {"en": "Approve & Copy + Focus App", "es": "Aprobar, Copiar y Enfocar App", "fr": "Approuver, Copier & Ouvrir l'App", "de": "Genehmigen, Kopieren & App fokussieren", "it": "Approva, Copia e Apri App", "ja": "承認してコピー＋アプリ表示", "zh": "批准、复制并聚焦应用"},
    "Testar Notificação": {"en": "Test Notification", "es": "Probar Notificación", "fr": "Tester la notification", "de": "Benachrichtigung testen", "it": "Testa Notifica", "ja": "通知をテスト", "zh": "测试通知"},
    "Testar Notificação Agora": {"en": "Test Notification Now", "es": "Probar Notificación Ahora", "fr": "Tester maintenant", "de": "Jetzt testen", "it": "Testa Ora", "ja": "今すぐテスト", "zh": "立即测试通知"},
    "D-Bus Reativo · Ativo": {"en": "Reactive D-Bus · Active", "es": "D-Bus Reactivo · Activo", "fr": "D-Bus réactif · Actif", "de": "Reaktives D-Bus · Aktiv", "it": "D-Bus Reattivo · Attivo", "ja": "D-Bus リアクティブ · 有効", "zh": "D-Bus 响应 · 已启用"},
    "D-Bus Reativo · Off": {"en": "Reactive D-Bus · Off", "es": "D-Bus Reactivo · Off", "fr": "D-Bus réactif · Off", "de": "Reaktives D-Bus · Aus", "it": "D-Bus Reattivo · Off", "ja": "D-Bus リアクティブ · オフ", "zh": "D-Bus 响应 · 关闭"},
    "Buscar contato...": {"en": "Search contact...", "es": "Buscar contacto...", "fr": "Rechercher un contact...", "de": "Kontakt suchen...", "it": "Cerca contatto...", "ja": "連絡先を検索...", "zh": "搜索联系人..."},
    "Ajuste (ex: mais curto, pedir pra amanhã)...": {"en": "Tweak (e.g. shorter, ask for tomorrow)...", "es": "Ajuste (ej.: más corto, pedir para mañana)...", "fr": "Ajuster (ex. plus court, reporter à demain)...", "de": "Anpassen (z. B. kürzer, auf morgen verschieben)...", "it": "Modifica (es. più breve, sposta a domani)...", "ja": "調整指示 (例: 短く、明日に変更)...", "zh": "微调指令 (如：简短点、约明天)..."},
    "Aguardando rascunho ou digite sua resposta...": {"en": "Waiting for draft or type your reply...", "es": "Esperando borrador o escribe tu respuesta...", "fr": "En attente du brouillon ou tapez votre réponse...", "de": "Warte auf Entwurf oder Antwort eingeben...", "it": "In attesa della bozza o scrivi la risposta...", "ja": "下書き待機中、または返信を入力...", "zh": "等待草稿或直接输入回复..."},
    "Gerando rascunho com Savia IA...": {"en": "Drafting reply with Savia AI...", "es": "Generando borrador con Savia IA...", "fr": "Rédaction avec Savia IA...", "de": "Entwurf wird mit Savia KI erstellt...", "it": "Generazione bozza con Savia IA...", "ja": "Savia AI で下書きを生成中...", "zh": "正在使用 Savia AI 生成草稿..."},
    "Rascunho pronto": {"en": "Draft ready", "es": "Borrador listo", "fr": "Brouillon prêt", "de": "Entwurf bereit", "it": "Bozza pronta", "ja": "下書き完了", "zh": "草稿就绪"},
    "Nenhuma mensagem nesta fila": {"en": "No messages in this queue", "es": "No hay mensajes en esta cola", "fr": "Aucun message dans cette file", "de": "Keine Nachrichten in dieser Warteschlange", "it": "Nessun messaggio in questa coda", "ja": "キューにメッセージはありません", "zh": "当前队列中没有消息"},
    "Nenhum contato cadastrado ainda": {"en": "No contacts registered yet", "es": "Aún no hay contactos registrados", "fr": "Aucun contact enregistré", "de": "Noch keine Kontakte registriert", "it": "Nessun contatto registrato", "ja": "登録済みの連絡先はまだありません", "zh": "尚无已登记联系人"},
    "Captura notificações dos apps logados, cadastra quem mandou mensagem e prepara rascunhos semi-automáticos.": {
        "en": "Captures notifications from logged-in apps, registers senders automatically, and prepares semi-automatic reply drafts.",
        "es": "Captura notificaciones de apps conectadas, registra quién escribió y prepara borradores semiautomáticos.",
        "fr": "Capture les notifications des apps connectées, enregistre les expéditeurs et prépare des réponses semi-automatiques.",
        "de": "Erfasst Benachrichtigungen eingeloggter Apps, registriert Absender und erstellt halbautomatische Antwortentwürfe.",
        "it": "Cattura le notifiche delle app connesse, registra i mittenti e prepara bozze di risposta semi-automatiche.",
        "ja": "ログイン済みアプリの通知を検知し、送信者を自動登録して半自動返信の下書きを作成します。",
        "zh": "捕获已登录应用的通知，自动登记发件人并生成半自动回复草稿。",
    },
    "Quem manda mensagem é cadastrado automaticamente no cofre local (0% P2P). Defina notas e política por pessoa.": {
        "en": "Senders are automatically registered in your local private vault (0% P2P). Set context notes and reply policy per person.",
        "es": "Quien envía mensajes se registra automáticamente en tu bóveda local (0% P2P). Define notas y política por persona.",
        "fr": "Les expéditeurs sont enregistrés automatiquement dans votre coffre local (0% P2P). Définissez notes et politique par contact.",
        "de": "Absender werden automatisch im lokalen Tresor (0% P2P) gespeichert. Lege Notizen und Regeln pro Person fest.",
        "it": "I mittenti vengono registrati automaticamente nel vault locale (0% P2P). Imposta note e policy per persona.",
        "ja": "送信者はローカル保管庫 (0% P2P) に自動登録されます。人ごとにメモと応答ポリシーを設定できます。",
        "zh": "发件人会自动登记在本地私密库中（0% P2P）。可按联系人设置备注与回复策略。",
    },
    "Canal": {"en": "Channel", "es": "Canal", "fr": "Canal", "de": "Kanal", "it": "Canale", "ja": "チャネル", "zh": "渠道"},
    "Identificador / Grupo / E-mail": {"en": "Handle / Group / Email", "es": "Usuario / Grupo / Correo", "fr": "Identifiant / Groupe / E-mail", "de": "Handle / Gruppe / E-Mail", "it": "Handle / Gruppo / Email", "ja": "ID / グループ / メール", "zh": "账号 / 群组 / 邮箱"},
    "Modo de Resposta": {"en": "Reply Mode", "es": "Modo de Respuesta", "fr": "Mode de réponse", "de": "Antwortmodus", "it": "Modalità Risposta", "ja": "返信モード", "zh": "回复模式"},
    "Tag / Relação": {"en": "Tag / Relationship", "es": "Etiqueta / Relación", "fr": "Tag / Relation", "de": "Tag / Beziehung", "it": "Tag / Relazione", "ja": "タグ / 関係", "zh": "标签 / 关系"},
    "Tom de voz": {"en": "Tone", "es": "Tono", "fr": "Ton", "de": "Tonfall", "it": "Tono", "ja": "トーン", "zh": "语气"},
    "Notas de contexto para a IA": {"en": "Context notes for AI", "es": "Notas de contexto para la IA", "fr": "Notes de contexte pour l'IA", "de": "Kontextnotizen für die KI", "it": "Note di contesto per l'IA", "ja": "AI 向けコンテキストメモ", "zh": "给 AI 的上下文备注"},
    "Histórico recente": {"en": "Recent history", "es": "Historial reciente", "fr": "Historique récent", "de": "Letzter Verlauf", "it": "Cronologia recente", "ja": "最近の履歴", "zh": "最近记录"},
    "Simular WhatsApp": {"en": "Simulate WhatsApp", "es": "Simular WhatsApp", "fr": "Simuler WhatsApp", "de": "WhatsApp simulieren", "it": "Simula WhatsApp", "ja": "WhatsApp をテスト", "zh": "模拟 WhatsApp"},
    "Simular Slack": {"en": "Simulate Slack", "es": "Simular Slack", "fr": "Simuler Slack", "de": "Slack simulieren", "it": "Simula Slack", "ja": "Slack をテスト", "zh": "模拟 Slack"},
    "Simular Gmail": {"en": "Simulate Gmail", "es": "Simular Gmail", "fr": "Simuler Gmail", "de": "Gmail simulieren", "it": "Simula Gmail", "ja": "Gmail をテスト", "zh": "模拟 Gmail"},
    "Simular Instagram": {"en": "Simulate Instagram", "es": "Simular Instagram", "fr": "Simuler Instagram", "de": "Instagram simulieren", "it": "Simula Instagram", "ja": "Instagram をテスト", "zh": "模拟 Instagram"},
}


# Regex-based dynamic templates (matched against canonical PT source strings)
WEB_PATTERNS: list[dict] = [
    {
        "re": r"^Origem:\s*(.+?)\s*·\s*A IA responde sempre no idioma do OS(.*)$",
        "map": {
            "en": "Source: $1 · AI always replies in the OS language$2",
            "es": "Origen: $1 · La IA siempre responde en el idioma del OS$2",
            "fr": "Source : $1 · L'IA répond toujours dans la langue de l'OS$2",
            "de": "Quelle: $1 · KI antwortet immer in der OS-Sprache$2",
            "it": "Origine: $1 · L'IA risponde sempre nella lingua dell'OS$2",
            "ja": "ソース: $1 · AI は常に OS 言語で応答します$2",
            "zh": "来源：$1 · AI 始终使用系统语言回复$2",
        },
    },
    {
        "re": r"^Savia\s+([0-9.]+)\s*·\s*Baseado em Debian\s+([^\s(]+)\s*\(([^)]+)\)$",
        "map": {
            "en": "Savia $1 · Based on Debian $2 ($3)",
            "es": "Savia $1 · Basado en Debian $2 ($3)",
            "fr": "Savia $1 · Basé sur Debian $2 ($3)",
            "de": "Savia $1 · Basiert auf Debian $2 ($3)",
            "it": "Savia $1 · Basato su Debian $2 ($3)",
            "ja": "Savia $1 · Debian $2 ベース ($3)",
            "zh": "Savia $1 · 基于 Debian $2 ($3)",
        },
    },
    {
        "re": r"^Distribuição Linux baseada em Debian\s+(.+)$",
        "map": {
            "en": "Linux distribution based on Debian $1",
            "es": "Distribución Linux basada en Debian $1",
            "fr": "Distribution Linux basée sur Debian $1",
            "de": "Linux-Distribution basierend auf Debian $1",
            "it": "Distribuzione Linux basata su Debian $1",
            "ja": "Debian $1 ベースの Linux ディストリビューション",
            "zh": "基于 Debian $1 的 Linux 发行版",
        },
    },
    {
        "re": r"^(.+?)\s*·\s*([0-9.,]+\s*[GMK]B)\s+livres$",
        "map": {
            "en": "$1 · $2 free",
            "es": "$1 · $2 libres",
            "fr": "$1 · $2 libres",
            "de": "$1 · $2 frei",
            "it": "$1 · $2 liberi",
            "ja": "$1 · 空き $2",
            "zh": "$1 · 可用 $2",
        },
    },
    {
        "re": r"^Pendentes\s*\((\d+)\)$",
        "map": {
            "en": "Pending ($1)",
            "es": "Pendientes ($1)",
            "fr": "En attente ($1)",
            "de": "Ausstehend ($1)",
            "it": "In attesa ($1)",
            "ja": "保留中 ($1)",
            "zh": "待处理 ($1)",
        },
    },
    {
        "re": r"^Rascunho\s*\((.+)\)$",
        "map": {
            "en": "Draft ($1)",
            "es": "Borrador ($1)",
            "fr": "Brouillon ($1)",
            "de": "Entwurf ($1)",
            "it": "Bozza ($1)",
            "ja": "下書き ($1)",
            "zh": "草稿 ($1)",
        },
    },
    {
        "re": r"^Todos\s*\((\d+)\)$",
        "map": {
            "en": "All ($1)",
            "es": "Todos ($1)",
            "fr": "Tous ($1)",
            "de": "Alle ($1)",
            "it": "Tutti ($1)",
            "ja": "すべて ($1)",
            "zh": "全部 ($1)",
        },
    },
    {
        "re": r"^Conectados\s*\((\d+)\)$",
        "map": {
            "en": "Connected ($1)",
            "es": "Conectados ($1)",
            "fr": "Connectés ($1)",
            "de": "Verbunden ($1)",
            "it": "Connessi ($1)",
            "ja": "接続済み ($1)",
            "zh": "已连接 ($1)",
        },
    },
    {
        "re": r"^Estratégia ativa agora\s*·\s*Pool LAN:\s*(.+?)\s*·\s*Modelo pede\s*(.+)$",
        "map": {
            "en": "Active strategy · LAN Pool: $1 · Model needs $2",
            "es": "Estrategia activa · Pool LAN: $1 · El modelo requiere $2",
            "fr": "Stratégie active · Pool LAN : $1 · Modèle requis $2",
            "de": "Aktive Strategie · LAN-Pool: $1 · Modell benötigt $2",
            "it": "Strategia attiva · Pool LAN: $1 · Il modello richiede $2",
            "ja": "現在の戦略 · LAN プール: $1 · モデル必要量 $2",
            "zh": "当前策略 · 局域网池：$1 · 模型需要 $2",
        },
    },
    {
        "re": r"^LAN ≤2\.5ms fatia camadas \(RPC\) · Regional/WAN roteia por prompt$",
        "map": {
            "en": "LAN ≤2.5ms shards layers (RPC) · Regional/WAN routes per prompt",
            "es": "LAN ≤2.5ms divide capas (RPC) · Regional/WAN enruta por prompt",
            "fr": "LAN ≤2.5ms découpe les couches (RPC) · Régional/WAN route par prompt",
            "de": "LAN ≤2.5ms teilt Layer (RPC) · Regional/WAN routet pro Prompt",
            "it": "LAN ≤2.5ms suddivide i layer (RPC) · Regionale/WAN instrada per prompt",
            "ja": "LAN ≤2.5ms はレイヤー分割 (RPC) · 広域/WAN はプロンプト単位ルーティング",
            "zh": "LAN ≤2.5ms 分片分层 (RPC) · 广域网按提示词路由",
        },
    },
    {
        "re": r"^Este nó:\s*(.+?)\s*·\s*0ms\s*·\s*bloco local$",
        "map": {
            "en": "This node: $1 · 0ms · local block",
            "es": "Este nodo: $1 · 0ms · bloque local",
            "fr": "Ce nœud : $1 · 0ms · bloc local",
            "de": "Dieser Knoten: $1 · 0ms · lokaler Block",
            "it": "Questo nodo: $1 · 0ms · blocco locale",
            "ja": "このノード: $1 · 0ms · ローカルブロック",
            "zh": "本节点：$1 · 0ms · 本地区块",
        },
    },
    {
        "re": r"^(\d+)%\s*·\s*baixando$",
        "map": {
            "en": "$1% · downloading",
            "es": "$1% · descargando",
            "fr": "$1% · téléchargement",
            "de": "$1% · lädt herunter",
            "it": "$1% · scaricamento",
            "ja": "$1% · ダウンロード中",
            "zh": "$1% · 下载中",
        },
    },
    {
        "re": r"^(\d+)\s+itens?$",
        "map": {
            "en": "$1 items",
            "es": "$1 elementos",
            "fr": "$1 éléments",
            "de": "$1 Elemente",
            "it": "$1 elementi",
            "ja": "$1 件",
            "zh": "$1 项",
        },
    },
    {
        "re": r"^Roteamento por prompt\s*→\s*(.+?);\s*fatiamento por camada reservado para LAN\s*\(≤2\.5ms\)$",
        "map": {
            "en": "Prompt routing → $1; layer sharding reserved for LAN (≤2.5ms)",
            "es": "Enrutamiento por prompt → $1; división de capas reservada para LAN (≤2.5ms)",
            "fr": "Routage par prompt → $1 ; découpage de couches réservé au LAN (≤2.5ms)",
            "de": "Prompt-Routing → $1; Layer-Sharding reserviert für LAN (≤2.5ms)",
            "it": "Routing per prompt → $1; sharding dei layer riservato alla LAN (≤2.5ms)",
            "ja": "プロンプトルーティング → $1; レイヤー分割は LAN (≤2.5ms) 専用",
            "zh": "提示词路由 → $1；分层分片仅限局域网 (≤2.5ms)",
        },
    },
    {
        "re": r"^(.+?)\s*·\s*→\s*Por Prompt$",
        "map": {
            "en": "$1 · → Per Prompt",
            "es": "$1 · → Por Prompt",
            "fr": "$1 · → Par Prompt",
            "de": "$1 · → Pro Prompt",
            "it": "$1 · → Per Prompt",
            "ja": "$1 · → プロンプト単位",
            "zh": "$1 · → 按提示词",
        },
    },
    {
        "re": r"^CPU local\s*·\s*(.+)$",
        "map": {
            "en": "Local CPU · $1",
            "es": "CPU local · $1",
            "fr": "CPU local · $1",
            "de": "Lokale CPU · $1",
            "it": "CPU locale · $1",
            "ja": "ローカル CPU · $1",
            "zh": "本地 CPU · $1",
        },
    },
]


def render_i18n_js(current_locale: str | None = None) -> str:
    """Generate live browser-side i18n script served at /i18n.js."""
    loc_str = current_locale or read_locale()[0]
    lang = get_lang(loc_str)
    bcp47 = locale_to_bcp47(loc_str)
    payload = {
        "locale": loc_str,
        "lang": lang,
        "bcp47": bcp47,
        "dict": WEB_DICT,
        "patterns": WEB_PATTERNS,
    }
    data_json = json.dumps(payload, ensure_ascii=False)
    return f"""(function () {{
  const DATA = {data_json};
  let curLang = DATA.lang || 'pt';
  let curBcp47 = DATA.bcp47 || 'pt-BR';
  const ORIG_TEXT = new WeakMap();
  const ORIG_ATTR = new WeakMap();
  const COMPILED = (DATA.patterns || []).map(p => ({{ re: new RegExp(p.re), map: p.map }}));
  const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'CODE', 'NOSCRIPT', 'SVG']);

  function isSkippedEl(el) {{
    if (!el || el.nodeType !== 1) return false;
    if (SKIP_TAGS.has(el.tagName)) return true;
    if (el.isContentEditable) return true;
    if (el.closest && el.closest('[data-no-i18n], .md, .msg-body, .bubble-user, .doc-editor, .editor-area, .cm-editor, #editor, .file-name, .entry-name, .doc-name')) {{
      return true;
    }}
    return false;
  }}

  function translateStr(raw) {{
    if (!raw || typeof raw !== 'string') return raw;
    if (curLang === 'pt') return raw;
    const lead = raw.match(/^\\s*/)[0];
    const trail = raw.match(/\\s*$/)[0];
    const core = raw.trim();
    if (!core) return raw;
    const entry = DATA.dict[core];
    if (entry && entry[curLang]) return lead + entry[curLang] + trail;
    if (entry && entry.en) return lead + entry.en + trail;
    for (let i = 0; i < COMPILED.length; i++) {{
      const p = COMPILED[i];
      if (p.re.test(core)) {{
        const repl = p.map[curLang] || p.map.en;
        if (repl) return lead + core.replace(p.re, repl) + trail;
      }}
    }}
    return raw;
  }}

  function translateTextNode(node) {{
    const parent = node.parentElement;
    if (!parent || isSkippedEl(parent)) return;
    if (!ORIG_TEXT.has(node)) {{
      ORIG_TEXT.set(node, node.nodeValue || '');
    }}
    const orig = ORIG_TEXT.get(node);
    const next = translateStr(orig);
    if (node.nodeValue !== next) node.nodeValue = next;
  }}

  function translateAttrs(el) {{
    if (!el || el.nodeType !== 1) return;
    if (el.tagName === 'SCRIPT' || el.tagName === 'STYLE' || el.tagName === 'SVG') return;
    if (el.closest && el.closest('[data-no-i18n], .md, .msg-body, .bubble-user, .doc-editor, .editor-area, .cm-editor')) return;
    const attrs = ['placeholder', 'title', 'aria-label'];
    let saved = ORIG_ATTR.get(el);
    for (let i = 0; i < attrs.length; i++) {{
      const a = attrs[i];
      if (!el.hasAttribute(a)) continue;
      if (!saved) {{ saved = {{}}; ORIG_ATTR.set(el, saved); }}
      if (!(a in saved)) saved[a] = el.getAttribute(a) || '';
      const next = translateStr(saved[a]);
      if (el.getAttribute(a) !== next) el.setAttribute(a, next);
    }}
  }}

  let applying = false;
  function applyI18n(root) {{
    if (applying) return;
    applying = true;
    try {{
      document.documentElement.lang = curBcp47;
      if (document.title) {{
        if (!window.__saviaOrigTitle) window.__saviaOrigTitle = document.title;
        document.title = translateStr(window.__saviaOrigTitle);
      }}
      const target = root || document.body;
      if (!target) return;
      if (target.nodeType === 1) translateAttrs(target);
      const walker = document.createTreeWalker(target, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
      let n;
      while ((n = walker.nextNode())) {{
        if (n.nodeType === 3) {{
          translateTextNode(n);
        }} else if (n.nodeType === 1) {{
          translateAttrs(n);
        }}
      }}
    }} finally {{
      applying = false;
    }}
  }}

  let rafPending = false;
  function scheduleApply() {{
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(() => {{
      rafPending = false;
      applyI18n(document.body);
    }});
  }}

  async function reloadLocale() {{
    try {{
      const r = await fetch('/api/locale', {{ cache: 'no-store' }});
      const d = await r.json();
      if (d && d.locale) {{
        const base = String(d.locale).split('.')[0].replace('-', '_').split('_')[0].toLowerCase();
        curLang = ['pt', 'en', 'es', 'fr', 'de', 'it', 'ja', 'zh'].includes(base) ? base : 'en';
        curBcp47 = d.lang_code || 'en-US';
      }}
    }} catch (_) {{}}
    if (typeof window.load === 'function') {{
      try {{ await window.load(); }} catch (_) {{}}
    }}
    applyI18n(document.body);
  }}

  window.__saviaT = translateStr;
  window.__saviaApplyI18n = applyI18n;
  window.__saviaReloadLocale = reloadLocale;

  // Keep browser tabs in sync immediately when POST /api/settings/locale completes
  const origFetch = window.fetch;
  if (typeof origFetch === 'function') {{
    window.fetch = async function (input, init) {{
      const res = await origFetch.apply(this, arguments);
      try {{
        const url = typeof input === 'string' ? input : (input && input.url) || '';
        if (url.includes('/api/settings/locale') && init && String(init.method || '').toUpperCase() === 'POST') {{
          const clone = res.clone();
          const d = await clone.json();
          if (d && d.locale) {{
            const base = String(d.locale).split('.')[0].replace('-', '_').split('_')[0].toLowerCase();
            curLang = ['pt', 'en', 'es', 'fr', 'de', 'it', 'ja', 'zh'].includes(base) ? base : 'en';
            curBcp47 = d.lang_code || 'en-US';
            scheduleApply();
          }}
        }}
      }} catch (_) {{}}
      return res;
    }};
  }}

  function boot() {{
    applyI18n(document.body);
    const obs = new MutationObserver((muts) => {{
      if (applying) return;
      for (const m of muts) {{
        if (m.type === 'childList' && m.addedNodes.length) {{
          scheduleApply();
          return;
        }}
        if (m.type === 'characterData') {{
          const nd = m.target;
          if (!ORIG_TEXT.has(nd)) ORIG_TEXT.set(nd, nd.nodeValue || '');
          scheduleApply();
          return;
        }}
      }}
    }});
    if (document.body) {{
      obs.observe(document.body, {{ childList: true, subtree: true }});
    }}
  }}

  if (document.readyState === 'loading') {{
    document.addEventListener('DOMContentLoaded', boot);
  }} else {{
    boot();
  }}
}})();
"""
