use std::fs;
use std::path::PathBuf;

fn launch_source() -> String {
    let directory = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let source =
        fs::read_to_string(directory.join("src/spawn.rs")).expect("reads the launch source");

    source
        .chars()
        .filter(|character| !character.is_whitespace())
        .collect()
}

#[test]
fn discards_the_core_error_stream_so_descriptor_two_always_exists() {
    assert!(
        launch_source().contains("command.stderr(Stdio::null());"),
        "a windowed client has no console, so the core error stream must be discarded"
    );
}

#[test]
fn never_inherits_a_stream_the_windowed_client_may_not_have() {
    assert!(
        !launch_source().contains("Stdio::inherit"),
        "the core must not inherit a stream that may not exist"
    );
}

#[test]
fn pipes_the_core_input_and_output() {
    let source = launch_source();

    assert!(source.contains("command.stdin(Stdio::piped());"));
    assert!(source.contains("command.stdout(Stdio::piped());"));
}
