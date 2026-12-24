<p align="center">
  <a href="../RFC-001-architecture.md">English</a> · <a href="../pt-BR/RFC-001-architecture.md">Português (Brasil)</a> · <strong>Español</strong> · <a href="../../README.es.md">README</a>
</p>

# RFC-001: Arquitectura de SaviaOS (v0.1)

- **Estado:** Draft / v0.1
- **Enfoque inicial:** Uso personal (escritorio ligero + desarrollo + uso diario), con perfil `enterprise` activable en la instalación/imagen.
- **Base Linux:** Debian Minimal (vía `mkosi`, cero Snap, cero legado Ubuntu).
- **Núcleo:** Rust (`std`-first, daemon/shell ligero + aislamiento nativo de Linux).

---

## 1. Problema y Tesis

Los sistemas de escritorio tradicionales fueron diseñados en torno a decenas de apps aisladas y menús manuales. Por otro lado, intentar integrar IA propietaria mediante scraping de GUI web falla con los anti-bot, infringe los Términos de Servicio y expone datos privados.

**SaviaOS** resuelve esto con una arquitectura abierta en dos frentes:

1. **Base Linux mínima y limpia:** Debian Minimal reproducible vía `mkosi`, audio moderno (`PipeWire`), Wayland ligero, apps aisladas vía `Flatpak` y entornos de desarrollo vía `Podman`/`Distrobox`.
2. **Cerebro Híbrido (1 Motor Local Gratuito + 3 Slots Nativos):**
   - **Motor Local Gratuito (predeterminado):** corre localmente (`ollama` / `llama.cpp`), costo cero, offline, privado — atiende el día a día del OS y mejora mediante memoria local + skills/playbooks verificados + red open-source.
   - **3 Slots Nativos (BYO Official CLI):** slots de primera clase para **Antigravity (`agy`)**, **Codex (`codex`)** y **Claude Code (`claude`)**. El usuario autentica directamente las CLIs oficiales que ya usa; el OS solo expone MCPs y sandbox con seguridad uniforme.

---

## 2. Arquitectura en Capas

```text
┌────────────────────────────────────────────────────────────────────┐
│ 4. Shell Amigable (Wayland ligero + Texto y Voz Offline)           │
│    PipeWire → Silero VAD → whisper.cpp → Router → Piper/Kokoro     │
│    Apps bajo demanda vía Flatpak (Krita/GIMP/Photopea, Zed, Web)   │
├────────────────────────────────────────────────────────────────────┤
│ 3. SaviaOS Core (Rust — saviaos / saviaosd)                        │
│    • Router Híbrido: Local Free | @antigravity | @codex | @claude  │
│    • Tienda de Skills/Playbooks (versionada y firmada)             │
│    • Policy Gate (Safe / NeedsApproval / Blocked)                  │
├────────────────────────────────────────────────────────────────────┤
│ 2. Aislamiento Nativo de Linux (Frontera Real de Seguridad)        │
│    UID/GID por rol, systemd hardening, namespaces, Landlock,       │
│    seccomp, Polkit (confirmación humana en acciones críticas)      │
├────────────────────────────────────────────────────────────────────┤
│ 1. Base Debian Minimal (mkosi)                                     │
│    Kernel Linux LTS, systemd, PipeWire, Wayland, Flatpak, Podman   │
│    Perfiles declarativos: personal (predeterminado) | enterprise   │
└────────────────────────────────────────────────────────────────────┘
```

---

## 3. Perfiles de Instalación (`personal` vs `enterprise`)

El mismo repositorio genera ambas variantes mediante perfiles `mkosi`:

| Aspecto | `personal` (enfoque v0.1) | `enterprise` |
| :--- | :--- | :--- |
| **Objetivo** | Ligereza, desarrollo, creación y uso diario | Seguridad, auditoría y gestión de flotas |
| **Roles Linux** | Usuario principal + sandbox para ejecución de la IA | Roles por cargo (`UID/GID`, `Landlock`, `Polkit`, SSO) |
| **Red de IA** | Local + **opt-in** en la red open-source de skills/LoRAs | **Mesh privado** solo en la LAN/VPN de la empresa (cero salida externa) |
| **Aprobaciones** | Confirmación local rápida para comandos riesgosos | Políticas centrales + log inmutable (`auditd`/journald) |

---

## 4. Cerebro Híbrido: Motor Local Gratuito + 3 Slots Nativos

### 4.1 Reglas de Enrutamiento
1. **Override explícito:** el prefijo `@antigravity` (`@agy`), `@codex`, `@claude` o `@local` envía la solicitud directamente al motor indicado.
2. **Predeterminado (Local-First):** comandos cotidianos del OS, archivos, voz, resúmenes y rutinas rápidas van al **Motor Local Gratuito** (costo cero, baja latencia, los datos no salen del equipo).
3. **Escalamiento a Frontier (opcional):** tareas complejas (ej.: arquitectura, refactorizaciones grandes, auditorías profundas) pueden escalar al slot configurado por el usuario — respetando los términos de cada CLI oficial autenticada localmente.

### 4.2 Cómo "Aprende" el Motor Local con Seguridad y Legalidad
Los proveedores frontier prohíben usar sus respuestas para destilar/entrenar pesos de modelos competidores. Por ello, el aprendizaje de SaviaOS funciona en tres capas legítimas:

1. **Skills y Playbooks verificados:** los flujos útiles se convierten en scripts/workflows deterministas que el modelo local ejecuta con precisión en futuras llamadas.
2. **Memoria local privada:** preferencias, directorios y contexto permanecen exclusivamente en el disco del usuario (cifrable con LUKS/TPM2).
3. **Red Open-Source de Conocimiento:** intercambio opcional de skills públicas y adaptadores LoRA entrenados sobre modelos open-weights y datos abiertos.

### 4.3 Catálogo Vivo de Modelos de la Distro y Almacenamiento del Conocimiento P2P
Para operar como proyecto open-source global sin costos centrales prohibitivos ni comprometer la privacidad del usuario, el almacenamiento se divide en **3 capas físicas independientes**:

| Capa | Contenido | Dónde se guarda | Regla de Privacidad |
| :--- | :--- | :--- | :--- |
| **1. Bóveda Privada Local** | Correos, contraseñas (`chmod 600`), archivos personales, conversaciones, preferencias y auditoría | Exclusivamente en el disco del usuario (`~/.config/saviaos/` y `~/.local/share/saviaos/`) | **Nunca sale del equipo** (0% sincronizado en el P2P). |
| **2. Pesos de Modelos Open-Source** (`qwen3:8b`, `gemma3:4b`, `llama3.2:3b`, etc.) | Binarios GGUF/Ollama actualizados conforme la comunidad publica modelos mejores | Descargados bajo demanda desde registros abiertos (Ollama / Hugging Face) o compartidos en LAN/WireGuard vía **SaviaOS Mesh**. La distro solo publica un **manifiesto ligero de catálogo** (`models-catalog.json`, pocos KB, firmado). | Elección libre en Ajustes con detección de RAM/disco y actualización en 1 clic. |
| **3. Conocimiento Colectivo P2P** (Skills, Playbooks de Agentes, Workflows, LoRAs) | Paquetes públicos de automatización (ej.: clasificación de facturas, recetas de apps, adaptadores LoRA open-weights) | **Content-Addressed Storage (`sha256` / CID):** caché local distribuida en `~/.local/share/saviaos/p2p-knowledge/` (límite configurable en disco, ej.: 512 MB) sincronizada entre nodos opt-in vía **SaviaOS Mesh / IPFS / BitTorrent** + mirrors Git comunitarios para bootstrap. | **Opt-in**, inmutable por hash `sha256`, firmado con **Ed25519** y validado por `saviaos check-skill` antes de ejecutarse. |

---

## 5. Navegación por Texto y Voz (100% Offline)

Flujo pensado para funcionar incluso en portátiles sin GPU dedicada:

1. Captura vía **PipeWire** con atajo global (*push-to-talk*) o **Silero VAD** (cero grabación continua fuera de la activación).
2. Transcripción local vía **`whisper.cpp`** (o `sherpa-onnx`).
3. Despacho al **Router** (`saviaos`), mostrando el plan y solicitando confirmación antes de cualquier acción mutable o destructiva.
4. Respuesta breve hablada opcional vía **`Piper`** o **`Kokoro`** + retroalimentación visual en la shell.

---

## 6. Seguridad: Frontera en el Kernel + 4 Salvaguardas de la Red Abierta

### 6.1 Seguridad Local (el modelo nunca es la frontera)
- Toda ejecución pasa por una clasificación determinista (`Safe` / `NeedsApproval` / `Blocked`).
- En Linux, los procesos corren bajo aislamiento nativo (`systemd` hardening, `bwrap`/`unshare`, evolucionando hacia `Landlock` + `seccomp` + `Polkit`). Incluso ante un *prompt injection*, el kernel niega el acceso fuera del sandbox.

### 6.2 Las 4 Salvaguardas Iniciales contra Envenenamiento en la Red Open-Source
1. **Sin escritura directa en los pesos base:** en la fase inicial, la red abierta solo distribuye **Skills/Playbooks y adaptadores LoRA versionados y firmados** (Ed25519).
2. **Gate automático en sandbox (CI de la inteligencia):** toda contribución corre aislada contra **benchmarks de regresión + pruebas *canary* de prompt-injection/exfiltración** antes de publicarse.
3. **Agregación resistente a ataques (fase P2P/DiLoCo):** cuando exista entrenamiento colaborativo distribuido, usar filtros robustos contra outliers (*trimmed mean* / *Krum*) y validación en conjunto *holdout* antes de promover checkpoints.
4. **Opt-in y aislamiento de datos:** los datos privados del equipo nunca entran en la red pública; el kernel Linux sigue exigiendo permisos locales para cualquier efecto secundario.

---

## 7. Roadmap Conciso

- **v0.1 (actual):** RFC + configs `mkosi`/`systemd` + binario Rust `saviaos` con `doctor`, enrutador híbrido (Local + 3 slots nativos), hook de voz y sandbox/guardrails probados.
- **v0.2:** Shell gráfica ligera (Wayland + barra de comandos texto/voz) + daemon `saviaosd` en socket Unix + servidor MCP nativo del OS para exponer herramientas a los 3 slots.
- **v0.3:** Imagen ISO arrancable con instalador gráfico sencillo (`Personal` vs `Enterprise`) + instalación bajo demanda de apps Flatpak (Krita/GIMP/Photopea, herramientas dev).
- **v0.4:** Mesh P2P local (LAN/WireGuard para sumar RAM/GPU con `llama.cpp RPC`) + registro firmado de Skills/LoRAs con pipeline de validación anti-envenenamiento.
