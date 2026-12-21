use std::fs;
use std::path::PathBuf;

fn crate_directory() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
}

fn manifest_value(manifest: &str, key: &str) -> Option<String> {
    let prefix = format!("{key} = ");

    manifest
        .lines()
        .map(str::trim)
        .find_map(|line| line.strip_prefix(&prefix))
        .map(|value| value.trim_matches('"').to_string())
}

fn ignores_the_lockfile(ignore: &str) -> bool {
    ignore
        .lines()
        .map(str::trim)
        .any(|line| line.contains("Cargo.lock") && !line.starts_with('!'))
}

#[test]
fn keeps_the_lockfile_out_of_the_ignore_file() {
    let ignore =
        fs::read_to_string(crate_directory().join(".gitignore")).expect("reads .gitignore");

    assert!(
        !ignores_the_lockfile(&ignore),
        "the lockfile is tracked build input"
    );
}

#[test]
fn locks_the_crate_at_its_manifest_version() {
    let directory = crate_directory();
    let manifest = fs::read_to_string(directory.join("Cargo.toml")).expect("reads the manifest");
    let lockfile = fs::read_to_string(directory.join("Cargo.lock")).expect("reads the lockfile");
    let name = manifest_value(&manifest, "name").expect("the manifest names the crate");
    let version = manifest_value(&manifest, "version").expect("the manifest carries a version");

    assert!(
        lockfile.contains(&format!("name = \"{name}\"")),
        "the lockfile pins the crate"
    );
    assert!(
        lockfile.contains(&format!("version = \"{version}\"")),
        "the lockfile pins the version"
    );
}
