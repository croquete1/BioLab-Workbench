//! CLI exclusivamente local de validação de formato.
#![forbid(unsafe_code)]

use biolab_core::EvidenceReference;
use std::env;
use std::process::ExitCode;

const USAGE: &str = "Utilização: biolab-core check-reference <versão> <identificador> <sha256>";

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let Some(command) = args.next() else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };

    if command == "--help" && args.next().is_none() {
        println!("{USAGE}");
        return ExitCode::SUCCESS;
    }

    if command != "check-reference" {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    }

    // Não interpretar argumentos como comandos, ficheiros ou opções de autorização.
    let values: Vec<_> = args.take(4).collect();
    let [version, identifier, sha256] = values.as_slice() else {
        eprintln!("{USAGE}");
        return ExitCode::from(2);
    };
    let (Some(version), Some(identifier), Some(sha256)) =
        (version.to_str(), identifier.to_str(), sha256.to_str())
    else {
        eprintln!("argumentos com codificação inválida");
        return ExitCode::from(2);
    };

    match EvidenceReference::parse(version, identifier, sha256) {
        Ok(_) => {
            // O sucesso é exclusivamente sintático. Não há transição de estado de revisão.
            println!(
                "{{\"schema_version\":1,\"format_valid\":true,\"content_verified\":false,\"review_verified\":false}}"
            );
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("{error}");
            ExitCode::from(2)
        }
    }
}
