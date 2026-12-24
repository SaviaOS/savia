use std::env;
use std::path::PathBuf;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Engine {
    Local,
    Antigravity,
    Codex,
    Claude,
}

impl Engine {
    pub fn label(self) -> &'static str {
        match self {
            Engine::Local => "Local Free (ollama)",
            Engine::Antigravity => "Slot 1: Antigravity (agy)",
            Engine::Codex => "Slot 2: Codex (codex)",
            Engine::Claude => "Slot 3: Claude Code (claude)",
        }
    }

    pub fn from_name(s: &str) -> Option<Self> {
        match s.trim().to_ascii_lowercase().as_str() {
            "local" | "ollama" => Some(Engine::Local),
            "antigravity" | "agy" => Some(Engine::Antigravity),
            "codex" | "openai" => Some(Engine::Codex),
            "claude" | "claudecode" => Some(Engine::Claude),
            _ => None,
        }
    }

    pub fn build_command(self, prompt: &str, local_model: &str) -> (String, Vec<String>) {
        match self {
            Engine::Local => (
                "ollama".into(),
                vec!["run".into(), local_model.into(), prompt.into()],
            ),
            Engine::Antigravity => ("agy".into(), vec!["-p".into(), prompt.into()]),
            Engine::Codex => ("codex".into(), vec!["exec".into(), prompt.into()]),
            Engine::Claude => ("claude".into(), vec!["-p".into(), prompt.into()]),
        }
    }
}

#[derive(Debug, Clone, Copy, Default)]
pub struct AvailableEngines {
    pub local: bool,
    pub antigravity: bool,
    pub codex: bool,
    pub claude: bool,
}

impl AvailableEngines {
    pub fn detect() -> Self {
        Self {
            local: find_in_path("ollama") || find_in_path("llama-cli"),
            antigravity: find_in_path("agy"),
            codex: find_in_path("codex"),
            claude: find_in_path("claude"),
        }
    }

    pub fn has(self, engine: Engine) -> bool {
        match engine {
            Engine::Local => self.local,
            Engine::Antigravity => self.antigravity,
            Engine::Codex => self.codex,
            Engine::Claude => self.claude,
        }
    }

    pub fn first_frontier(self, preferred: Option<Engine>) -> Option<Engine> {
        if let Some(pref) = preferred {
            if pref != Engine::Local && self.has(pref) {
                return Some(pref);
            }
        }
        for slot in [Engine::Antigravity, Engine::Codex, Engine::Claude] {
            if self.has(slot) {
                return Some(slot);
            }
        }
        None
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RouteDecision {
    pub engine: Engine,
    pub prompt: String,
    pub reason: &'static str,
}

pub fn find_in_path(bin: &str) -> bool {
    let Some(paths) = env::var_os("PATH") else {
        return false;
    };
    env::split_paths(&paths).any(|dir| {
        let candidate: PathBuf = dir.join(bin);
        candidate.is_file()
    })
}

fn is_heavy_task(prompt: &str) -> bool {
    // ponytail: keyword heuristic in v0.1; swap for a tiny local classifier once real prompt traces exist
    let lower = prompt.to_ascii_lowercase();
    const HEAVY_KEYWORDS: &[&str] = &[
        "refator",
        "refactor",
        "arquitet",
        "architect",
        "auditoria",
        "security audit",
        "migra",
        "benchmark",
        "multi-arquivo",
    ];
    HEAVY_KEYWORDS.iter().any(|k| lower.contains(k))
}

pub fn route(
    raw: &str,
    avail: AvailableEngines,
    preferred_frontier: Option<Engine>,
) -> Result<RouteDecision, String> {
    let trimmed = raw.trim();
    if trimmed.is_empty() {
        return Err("demanda vazia".into());
    }

    if let Some(rest) = trimmed.strip_prefix('@') {
        let mut parts = rest.splitn(2, char::is_whitespace);
        let tag = parts.next().unwrap_or("");
        if let Some(engine) = Engine::from_name(tag) {
            let prompt = parts.next().unwrap_or("").trim();
            if prompt.is_empty() {
                return Err(format!("faltou a demanda após @{tag}"));
            }
            return Ok(RouteDecision {
                engine,
                prompt: prompt.into(),
                reason: "override explícito via @slot",
            });
        }
    }

    if is_heavy_task(trimmed) {
        if let Some(slot) = avail.first_frontier(preferred_frontier) {
            return Ok(RouteDecision {
                engine: slot,
                prompt: trimmed.into(),
                reason: "tarefa complexa -> slot frontier nativo",
            });
        }
    }

    if avail.local {
        return Ok(RouteDecision {
            engine: Engine::Local,
            prompt: trimmed.into(),
            reason: "padrão local-first (grátis e privado)",
        });
    }

    if let Some(slot) = avail.first_frontier(preferred_frontier) {
        return Ok(RouteDecision {
            engine: slot,
            prompt: trimmed.into(),
            reason: "motor local ausente -> fallback para slot nativo",
        });
    }

    Ok(RouteDecision {
        engine: Engine::Local,
        prompt: trimmed.into(),
        reason: "nenhum motor detectado no PATH (padrão local)",
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn routes_explicit_slots() {
        let avail = AvailableEngines {
            local: true,
            antigravity: true,
            codex: true,
            claude: true,
        };
        assert_eq!(
            route("@antigravity cria API", avail, None).unwrap().engine,
            Engine::Antigravity
        );
        assert_eq!(
            route("@codex gera testes", avail, None).unwrap().engine,
            Engine::Codex
        );
        assert_eq!(
            route("@claude revisa PR", avail, None).unwrap().engine,
            Engine::Claude
        );
        assert_eq!(
            route("@local organiza pasta", avail, None).unwrap().engine,
            Engine::Local
        );
    }

    #[test]
    fn defaults_to_local_for_daily_tasks_and_escalates_heavy() {
        let avail = AvailableEngines {
            local: true,
            antigravity: true,
            codex: false,
            claude: true,
        };
        let daily = route("organiza meus PDFs de Downloads", avail, None).unwrap();
        assert_eq!(daily.engine, Engine::Local);

        let heavy = route("refatora a arquitetura de rede", avail, Some(Engine::Claude)).unwrap();
        assert_eq!(heavy.engine, Engine::Claude);
    }

    #[test]
    fn falls_back_to_frontier_when_local_missing() {
        let avail = AvailableEngines {
            local: false,
            antigravity: false,
            codex: true,
            claude: false,
        };
        let decision = route("resumo rápido", avail, None).unwrap();
        assert_eq!(decision.engine, Engine::Codex);
    }

    #[test]
    fn rejects_empty_prompts() {
        let avail = AvailableEngines::default();
        assert!(route("   ", avail, None).is_err());
        assert!(route("@codex   ", avail, None).is_err());
    }
}
