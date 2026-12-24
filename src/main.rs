mod router;
mod sandbox;

use router::{find_in_path, route, AvailableEngines, Engine};
use sandbox::{classify_command, verify_skill_manifest, wrap_for_linux_sandbox, Risk};
use std::env;
use std::fs;
use std::io::{self, Write};
use std::process::{Command, ExitCode};

fn main() -> ExitCode {
    let args: Vec<String> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        None | Some("shell") => run_shell(),
        Some("doctor") => {
            run_doctor();
            ExitCode::SUCCESS
        }
        Some("ask") => run_ask(&args[1..]),
        Some("voice") => run_voice(&args[1..]),
        Some("check-skill") => run_check_skill(&args[1..]),
        Some("daemon") => {
            eprintln!("saviaos daemon: Unix-socket + MCP server chegam na v0.2 (use `saviaos shell` ou `saviaos ask` na v0.1).");
            ExitCode::from(2)
        }
        Some("-h" | "--help" | "help") => {
            print_help();
            ExitCode::SUCCESS
        }
        Some(other) => {
            eprintln!("comando desconhecido: {other}\n");
            print_help();
            ExitCode::from(2)
        }
    }
}

fn print_help() {
    println!(
        "\
SaviaOS v0.1 — Roteador Híbrido (Motor Local Free + 3 Slots Nativos)

USO:
  saviaos                        Inicia shell interativa de demandas
  saviaos doctor                 Detecta motor local, 3 slots nativos, voz e sandbox
  saviaos ask [--dry-run] <txt>  Roteia demanda (use @local, @antigravity, @codex ou @claude)
  saviaos voice [--dry-run] <wav> Transcreve áudio offline (whisper-cli) e envia ao roteador
  saviaos check-skill <arquivo>  Valida manifesto de skill com travas anti-envenenamento

VARIÁVEIS OPCIONAIS:
  SAVIAOS_LOCAL_MODEL            Modelo local no Ollama (padrão: qwen2.5:7b)
  SAVIAOS_FRONTIER_SLOT          Slot preferido para tarefas pesadas (antigravity|codex|claude)
  SAVIAOS_SANDBOX=1              Envolve execução em bubblewrap no Linux"
    );
}

fn status_mark(ok: bool) -> &'static str {
    if ok { "OK" } else { "ausente" }
}

fn run_doctor() {
    let avail = AvailableEngines::detect();
    println!("=== SaviaOS Doctor (v0.1) ===");
    println!("SO atual: {} / {}", env::consts::OS, env::consts::ARCH);
    println!();
    println!("Motores de IA:");
    println!(
        "  [{}] Motor Local Free (ollama / llama-cli)",
        status_mark(avail.local)
    );
    println!(
        "  [{}] Slot 1: Antigravity (agy)",
        status_mark(avail.antigravity)
    );
    println!("  [{}] Slot 2: Codex (codex)", status_mark(avail.codex));
    println!(
        "  [{}] Slot 3: Claude Code (claude)",
        status_mark(avail.claude)
    );
    println!();
    println!("Voz Offline:");
    println!(
        "  [{}] STT (whisper-cli)",
        status_mark(find_in_path("whisper-cli"))
    );
    println!("  [{}] TTS (piper)", status_mark(find_in_path("piper")));
    println!();
    println!("Sandbox Linux:");
    println!("  [{}] bubblewrap (bwrap)", status_mark(find_in_path("bwrap")));
    println!("  [{}] unshare", status_mark(find_in_path("unshare")));
    println!(
        "  [{}] systemd-run",
        status_mark(find_in_path("systemd-run"))
    );
}

fn dispatch_prompt(prompt: &str, dry_run: bool) -> ExitCode {
    if classify_command(prompt) == Risk::Blocked {
        eprintln!("[BLOQUEADO] Padrão destrutivo detectado na demanda.");
        return ExitCode::from(3);
    }

    let avail = AvailableEngines::detect();
    let preferred = env::var("SAVIAOS_FRONTIER_SLOT")
        .ok()
        .and_then(|v| Engine::from_name(&v));
    let decision = match route(prompt, avail, preferred) {
        Ok(d) => d,
        Err(e) => {
            eprintln!("erro: {e}");
            return ExitCode::from(2);
        }
    };

    let local_model = env::var("SAVIAOS_LOCAL_MODEL").unwrap_or_else(|_| "qwen2.5:7b".into());
    let (raw_bin, raw_args) = decision.engine.build_command(&decision.prompt, &local_model);
    let enable_sandbox = env::var("SAVIAOS_SANDBOX").as_deref() == Ok("1");
    let (bin, cmd_args) = wrap_for_linux_sandbox(&raw_bin, &raw_args, enable_sandbox);

    println!(
        "[saviaos] motor: {} ({})",
        decision.engine.label(),
        decision.reason
    );

    if dry_run {
        println!("[dry-run] {} {}", bin, cmd_args.join(" "));
        return ExitCode::SUCCESS;
    }

    if !find_in_path(&bin) {
        eprintln!(
            "binário `{bin}` não encontrado no PATH. Instale o motor oficial ou rode `saviaos doctor`."
        );
        return ExitCode::from(127);
    }

    match Command::new(&bin).args(&cmd_args).status() {
        Ok(status) if status.success() => ExitCode::SUCCESS,
        Ok(status) => ExitCode::from(status.code().unwrap_or(1) as u8),
        Err(e) => {
            eprintln!("falha ao executar `{bin}`: {e}");
            ExitCode::from(1)
        }
    }
}

fn run_ask(args: &[String]) -> ExitCode {
    let mut dry_run = false;
    let mut parts = Vec::new();
    for arg in args {
        if arg == "--dry-run" {
            dry_run = true;
        } else {
            parts.push(arg.as_str());
        }
    }
    dispatch_prompt(&parts.join(" "), dry_run)
}

fn run_voice(args: &[String]) -> ExitCode {
    let mut dry_run = false;
    let mut audio_path: Option<&str> = None;
    for arg in args {
        if arg == "--dry-run" {
            dry_run = true;
        } else {
            audio_path = Some(arg.as_str());
        }
    }
    let Some(path) = audio_path else {
        eprintln!("uso: saviaos voice [--dry-run] <arquivo.wav>");
        return ExitCode::from(2);
    };
    if !find_in_path("whisper-cli") {
        eprintln!("`whisper-cli` (whisper.cpp) não encontrado no PATH para transcrição offline.");
        return ExitCode::from(127);
    }
    let output = match Command::new("whisper-cli")
        .args(["-nt", "-f", path])
        .output()
    {
        Ok(o) if o.status.success() => o,
        Ok(o) => {
            eprintln!(
                "whisper-cli falhou: {}",
                String::from_utf8_lossy(&o.stderr)
            );
            return ExitCode::from(1);
        }
        Err(e) => {
            eprintln!("erro ao iniciar whisper-cli: {e}");
            return ExitCode::from(1);
        }
    };
    let transcript = String::from_utf8_lossy(&output.stdout).trim().to_string();
    println!("[voz] {transcript}");
    dispatch_prompt(&transcript, dry_run)
}

fn run_check_skill(args: &[String]) -> ExitCode {
    let Some(path) = args.first() else {
        eprintln!("uso: saviaos check-skill <manifesto>");
        return ExitCode::from(2);
    };
    let content = match fs::read_to_string(path) {
        Ok(c) => c,
        Err(e) => {
            eprintln!("erro ao ler {path}: {e}");
            return ExitCode::from(1);
        }
    };
    match verify_skill_manifest(&content) {
        Ok(()) => {
            println!("[OK] Manifesto aprovado nas travas iniciais: {path}");
            ExitCode::SUCCESS
        }
        Err(e) => {
            eprintln!("[REJEITADO] {e}");
            ExitCode::from(3)
        }
    }
}

fn run_shell() -> ExitCode {
    println!("SaviaOS v0.1 — digite sua demanda (@local, @antigravity, @codex, @claude) ou :doctor / :quit");
    let stdin = io::stdin();
    let mut line = String::new();
    loop {
        print!("saviaos> ");
        let _ = io::stdout().flush();
        line.clear();
        if stdin.read_line(&mut line).unwrap_or(0) == 0 {
            break;
        }
        let trimmed = line.trim();
        match trimmed {
            "" => continue,
            ":quit" | ":exit" => break,
            ":doctor" => run_doctor(),
            _ => {
                let _ = dispatch_prompt(trimmed, false);
            }
        }
    }
    ExitCode::SUCCESS
}
