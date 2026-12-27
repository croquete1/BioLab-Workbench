//! Contrato de referência de evidência, sem verificação do conteúdo ou aprovação.
#![forbid(unsafe_code)]

use std::fmt;

pub mod adapter;
pub mod comparison;
pub mod exchange;
pub mod exchange_io;
pub mod exchange_log;
pub mod manifest;
pub mod queue;
pub mod recovery;
pub mod recovery_view;
pub mod workspace;

pub const SCHEMA_VERSION: &str = "1";
const MAX_ID_LENGTH: usize = 64;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ReferenceError {
    UnsupportedVersion,
    InvalidIdentifier,
    InvalidDigest,
}

impl fmt::Display for ReferenceError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(match self {
            Self::UnsupportedVersion => "versão de contrato não suportada",
            Self::InvalidIdentifier => "identificador de evidência inválido",
            Self::InvalidDigest => "digest SHA-256 inválido",
        })
    }
}

impl std::error::Error for ReferenceError {}

/// Referência de formato validado; não constitui prova de existência nem de revisão.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct EvidenceReference {
    identifier: String,
    sha256: String,
}

impl EvidenceReference {
    pub fn parse(version: &str, identifier: &str, sha256: &str) -> Result<Self, ReferenceError> {
        validate_reference(version, identifier, sha256)?;
        Ok(Self {
            identifier: identifier.to_owned(),
            sha256: sha256.to_owned(),
        })
    }

    pub fn identifier(&self) -> &str {
        &self.identifier
    }

    pub fn sha256(&self) -> &str {
        &self.sha256
    }
}

/// Uma identidade canónica evita ambiguidades; não é usada como caminho.
fn valid_identifier(identifier: &str) -> bool {
    let id = identifier.as_bytes();
    let alphanumeric = |byte: &u8| byte.is_ascii_lowercase() || byte.is_ascii_digit();
    id.len() <= MAX_ID_LENGTH
        && id.first().is_some_and(alphanumeric)
        && id.last().is_some_and(alphanumeric)
        && id.iter().all(|byte| alphanumeric(byte) || *byte == b'-')
}

/// Valida o formato da referência sem criar strings próprias nem verificar o conteúdo.
pub fn validate_reference(
    version: &str,
    identifier: &str,
    sha256: &str,
) -> Result<(), ReferenceError> {
    if version != SCHEMA_VERSION {
        return Err(ReferenceError::UnsupportedVersion);
    }
    if !valid_identifier(identifier) {
        return Err(ReferenceError::InvalidIdentifier);
    }

    // Validar a representação, não o conteúdo ao qual o digest alegadamente se refere.
    if sha256.len() != 64
        || !sha256
            .bytes()
            .all(|byte| byte.is_ascii_digit() || (b'a'..=b'f').contains(&byte))
        || sha256.bytes().all(|byte| byte == b'0')
    {
        return Err(ReferenceError::InvalidDigest);
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    const DIGEST: &str = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

    #[test]
    fn identifier_grammar_and_reference_error_precedence() {
        let longest = "a".repeat(MAX_ID_LENGTH);
        let too_long = "a".repeat(MAX_ID_LENGTH + 1);
        for id in ["a", "0", "a--b", "0-9", longest.as_str()] {
            assert!(valid_identifier(id));
            assert!(EvidenceReference::parse("1", id, DIGEST).is_ok());
            assert_eq!(
                EvidenceReference::parse("1", id, ""),
                Err(ReferenceError::InvalidDigest)
            );
        }
        for id in ["", "-a", "a-", "A", "á", "a b", "a\0b", too_long.as_str()] {
            assert!(!valid_identifier(id));
            assert_eq!(
                EvidenceReference::parse("1", id, ""),
                Err(ReferenceError::InvalidIdentifier)
            );
            assert_eq!(
                EvidenceReference::parse("2", id, ""),
                Err(ReferenceError::UnsupportedVersion)
            );
        }
    }

    #[test]
    fn validation_only_matches_owned_reference() {
        for version in ["1", "2"] {
            for id in ["fixture", "", "A", "a-b"] {
                for digest in [DIGEST, "", &"0".repeat(64), &"A".repeat(64)] {
                    assert_eq!(
                        validate_reference(version, id, digest),
                        EvidenceReference::parse(version, id, digest).map(|_| ())
                    );
                }
            }
        }
    }

    #[test]
    fn canonical_reference() {
        let reference = EvidenceReference::parse("1", "fixture-1", DIGEST).unwrap();
        assert_eq!(reference.identifier(), "fixture-1");
        assert_eq!(reference.sha256(), DIGEST);
    }

    #[test]
    fn rejects_other_versions() {
        for version in ["", "0", "01", "2", "1 "] {
            assert_eq!(
                EvidenceReference::parse(version, "fixture", DIGEST),
                Err(ReferenceError::UnsupportedVersion)
            );
        }
    }

    #[test]
    fn rejects_ambiguous_identifiers() {
        for identifier in [
            "", "-", "-id", "id-", "A", "á", "../id", "a/b", "a\\b", "a b", "a\nb",
        ] {
            assert_eq!(
                EvidenceReference::parse("1", identifier, DIGEST),
                Err(ReferenceError::InvalidIdentifier)
            );
        }
    }

    #[test]
    fn enforces_identifier_length() {
        assert!(EvidenceReference::parse("1", &"a".repeat(64), DIGEST).is_ok());
        assert_eq!(
            EvidenceReference::parse("1", &"a".repeat(65), DIGEST),
            Err(ReferenceError::InvalidIdentifier)
        );
    }

    #[test]
    fn rejects_noncanonical_digests() {
        for digest in [
            String::new(),
            "a".repeat(63),
            "a".repeat(65),
            "A".repeat(64),
            "g".repeat(64),
            "0".repeat(64),
            format!(" {DIGEST}"),
        ] {
            assert_eq!(
                EvidenceReference::parse("1", "fixture", &digest),
                Err(ReferenceError::InvalidDigest)
            );
        }
    }
}
