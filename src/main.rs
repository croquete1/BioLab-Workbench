//! CLI exclusivamente local de validação de formato.
#![forbid(unsafe_code)]

use biolab_core::comparison::{compare_document, MAX_COMPARISON_BYTES};
use biolab_core::manifest::{parse_manifest, MAX_MANIFEST_BYTES};
use biolab_core::EvidenceReference;
use std::env;
use std::io::{self, Read};
use std::process::ExitCode;

const USAGE: &str = "Utilização: biolab-core check-reference <versão> <identificador> <sha256>\n       biolab-core check-manifest <versão> (TSV em stdin)\n       biolab-core compare-manifests <versão> (dois TSV separados por --- em stdin)";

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

    if command == "check-manifest" || command == "compare-manifests" {
        let Some(version) = args.next() else {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        };
        if args.next().is_some() {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
        let Some(version) = version.to_str() else {
            eprintln!("argumentos com codificação inválida");
            return ExitCode::from(2);
        };
        if command == "compare-manifests" {
            return compare_manifests(version);
        }
        return check_manifest(version);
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

fn check_manifest(version: &str) -> ExitCode {
    // Recusar versões desconhecidas antes de bloquear a leitura de stdin.
    if version != biolab_core::SCHEMA_VERSION {
        eprintln!("versão de contrato não suportada");
        return ExitCode::from(2);
    }

    // Ler apenas até ao limite mais um byte, suficiente para detetar excesso.
    let mut input = Vec::new();
    let mut reader = io::stdin().lock().take((MAX_MANIFEST_BYTES + 1) as u64);
    if reader.read_to_end(&mut input).is_err() {
        eprintln!("não foi possível ler o manifesto");
        return ExitCode::from(2);
    }

    match parse_manifest(version, &input) {
        Ok(references) => {
            println!(
                "{{\"schema_version\":1,\"format_valid\":true,\"reference_count\":{},\"content_verified\":false,\"review_verified\":false}}",
                references.len()
            );
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("{error}");
            ExitCode::from(2)
        }
    }
}

fn compare_manifests(version: &str) -> ExitCode {
    if version != biolab_core::SCHEMA_VERSION {
        eprintln!("versão de contrato não suportada");
        return ExitCode::from(2);
    }

    // O limite inclui as duas secções e o separador, sem normalizar os dados recebidos.
    let mut input = Vec::new();
    let mut reader = io::stdin().lock().take((MAX_COMPARISON_BYTES + 1) as u64);
    if reader.read_to_end(&mut input).is_err() {
        eprintln!("não foi possível ler a comparação");
        return ExitCode::from(2);
    }

    match compare_document(version, &input) {
        Ok(result) => {
            println!(
                "{{\"schema_version\":1,\"format_valid\":true,\"added\":{},\"removed\":{},\"changed\":{},\"unchanged\":{},\"content_verified\":false,\"review_verified\":false}}",
                result.added, result.removed, result.changed, result.unchanged
            );
            ExitCode::SUCCESS
        }
        Err(error) => {
            eprintln!("{error}");
            ExitCode::from(2)
        }
    }
}
