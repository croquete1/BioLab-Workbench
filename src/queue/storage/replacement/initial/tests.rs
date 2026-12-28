use super::{fs, InitialDocument, QueueError};
use crate::workspace::{is_real_file, TaskWorkspace};

const DATA: &[u8] = b"private";

#[test]
fn the_initial_name_is_never_overwritten_even_when_it_appears_after_staging() {
    let owner = TaskWorkspace::create(&std::env::temp_dir(), "late-target").unwrap();
    let path = owner.path().join("queue");
    let staged = InitialDocument::stage(&path, DATA).unwrap();
    let temporary = staged.candidate.path.clone();
    assert_eq!(fs::read(&temporary).unwrap(), DATA);
    assert!(!path.exists());
    fs::write(&path, b"sibling").unwrap();
    assert!(matches!(staged.publish(), Err(QueueError::DocumentChanged)));
    assert_eq!(fs::read(&path).unwrap(), b"sibling");
    assert!(!temporary.exists());
    owner.finish().unwrap();
}

#[test]
fn changing_the_private_identity_or_bytes_never_publishes_or_removes_them() {
    for replace in [false, true] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "private-changed").unwrap();
        let path = owner.path().join("queue");
        let staged = InitialDocument::stage(&path, DATA).unwrap();
        let temporary = staged.candidate.path.clone();
        let other = owner.path().join("saved");
        let expected = if replace {
            fs::rename(&temporary, &other).unwrap();
            DATA
        } else {
            b"changed"
        };
        fs::write(&temporary, expected).unwrap();
        assert!(staged.publish().is_err());
        assert_eq!(fs::read(&temporary).unwrap(), expected);
        if replace {
            assert_eq!(fs::read(other).unwrap(), DATA);
        }
        assert!(!path.exists());
        owner.finish().unwrap();
    }
}

#[test]
fn the_two_name_interval_is_never_a_readable_file_or_authority_to_delete_other_content() {
    for change in ["third", "bytes", "copy"] {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "linked").unwrap();
        let path = owner.path().join("queue");
        let mut staged = InitialDocument::stage(&path, DATA).unwrap();
        let temporary = staged.candidate.path.clone();
        let mut original = staged.check().unwrap();
        fs::hard_link(&temporary, &path).unwrap();
        staged.candidate.expected = None;
        assert!(!is_real_file(&path, &fs::symlink_metadata(&path).unwrap()));
        let third = owner.path().join("third");
        match change {
            "third" => fs::hard_link(&temporary, &third).unwrap(),
            "bytes" => fs::write(&path, b"changed").unwrap(),
            "copy" => {
                fs::rename(&path, &third).unwrap();
                fs::write(&path, DATA).unwrap();
            }
            _ => unreachable!(),
        }
        assert!(staged.unlink_private_name(&mut original).is_err());
        drop((staged, original));
        let expected = if change == "bytes" {
            b"changed".as_slice()
        } else {
            DATA
        };
        assert_eq!(fs::read(&temporary).unwrap(), expected);
        assert_eq!(fs::read(&path).unwrap(), expected);
        if change != "bytes" {
            assert_eq!(fs::read(&third).unwrap(), DATA);
            fs::remove_file(third).unwrap();
        }
        fs::remove_file(temporary).unwrap();
        owner.finish().unwrap();
    }
}
