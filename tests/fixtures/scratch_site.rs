struct Site {
    _owner: TaskWorkspace,
    path: PathBuf,
    root: PathBuf,
}

impl Site {
    fn new() -> Self {
        let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-proof").unwrap();
        let path = owner.path().join("queue");
        let root = owner.path().join("private");
        fs::create_dir(&root).unwrap();
        Self {
            _owner: owner,
            path,
            root,
        }
    }
    fn create(&self) -> ScratchQueue {
        ScratchQueue::create(&self.path, &self.root).unwrap()
    }
    fn open(&self) -> ScratchQueue {
        ScratchQueue::open(&self.path, &self.root).unwrap()
    }
    fn bytes(&self) -> Vec<u8> {
        fs::read(&self.path).unwrap()
    }
    fn idle(&self) {
        let names = fs::read_dir(&self.root)
            .unwrap()
            .map(|e| e.unwrap().file_name())
            .collect::<Vec<_>>();
        if cfg!(windows) {
            assert_eq!(names, ["scratch.active"]);
        } else {
            assert!(names.is_empty());
        }
    }
    fn empty(&self) {
        assert_eq!(fs::read_dir(&self.root).unwrap().count(), 0);
    }
}
