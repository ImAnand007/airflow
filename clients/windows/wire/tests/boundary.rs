mod support;

use freefall_wire::{Command, KeySet, MAX_RECORD_BYTES, WireError, decode_event, encode_command};

fn text(bytes: &[u8]) -> String {
    String::from_utf8(bytes.to_vec()).expect("an encoded line is UTF-8")
}

#[test]
fn an_unknown_type_is_reported_so_the_caller_can_skip_the_record() {
    let line = br#"{"v":1,"type":"from_the_future","payload":1}"#;

    assert_eq!(decode_event(line), Err(WireError::UnknownType));
}

#[test]
fn malformed_json_is_refused() {
    assert_eq!(decode_event(b"not json"), Err(WireError::MalformedJson));
    assert_eq!(
        decode_event(br#"{"v":1,"type":}"#),
        Err(WireError::MalformedJson)
    );
}

#[test]
fn a_line_that_is_not_an_object_is_refused() {
    assert_eq!(decode_event(b"[1,2,3]"), Err(WireError::NotAnObject));
}

#[test]
fn an_empty_record_is_refused() {
    assert_eq!(decode_event(b""), Err(WireError::EmptyRecord));
    assert_eq!(decode_event(b"\n"), Err(WireError::EmptyRecord));
}

#[test]
fn a_record_over_the_byte_budget_is_refused() {
    let oversized = vec![b' '; MAX_RECORD_BYTES + 1];

    assert_eq!(decode_event(&oversized), Err(WireError::OversizedRecord));
}

#[test]
fn a_command_at_the_byte_budget_is_accepted_and_one_byte_more_is_refused() {
    let prefix = r#"{"v":1,"type":"say","text":""#;
    let suffix = r#""}"#;
    let size = MAX_RECORD_BYTES - prefix.len() - suffix.len();
    let line = format!("{prefix}{}{suffix}", "x".repeat(size));

    assert_eq!(line.len(), MAX_RECORD_BYTES);
    assert!(encode_command(line.as_bytes()).is_ok());

    let longer = format!("{prefix}{}{suffix}", "x".repeat(size + 1));

    assert_eq!(
        encode_command(longer.as_bytes()),
        Err(WireError::OversizedRecord)
    );
}

#[test]
fn a_raw_newline_inside_a_record_is_refused() {
    let injection = b"{\"v\":1,\"type\":\"start\"}\n{\"v\":1,\"type\":\"quit\"}";
    let carriage = b"{\"v\":1,\t\"type\":\"start\"}\r";

    assert_eq!(decode_event(injection), Err(WireError::NewlineInjection));
    assert_eq!(decode_event(carriage), Err(WireError::NewlineInjection));
}

#[test]
fn a_single_trailing_terminator_is_accepted() {
    assert!(encode_command(b"{\"v\":1,\"type\":\"start\"}\n").is_ok());
    assert!(encode_command(b"{\"v\":1,\"type\":\"start\"}\r\n").is_ok());
}

#[test]
fn an_escaped_newline_inside_a_string_is_data_not_framing() {
    let line = br#"{"v":1,"type":"say","text":"a\nb"}"#;

    assert!(encode_command(line).is_ok());
}

#[test]
fn the_version_must_be_the_integer_one() {
    let cases: &[&[u8]] = &[
        br#"{"type":"start"}"#,
        br#"{"v":2,"type":"start"}"#,
        br#"{"v":"1","type":"start"}"#,
        br#"{"v":true,"type":"start"}"#,
        br#"{"v":1.0,"type":"start"}"#,
        br#"{"v":null,"type":"start"}"#,
    ];

    for case in cases {
        assert_eq!(
            decode_event(case),
            Err(WireError::WrongVersion),
            "{}",
            text(case)
        );
    }
}

#[test]
fn a_number_outside_the_finite_range_is_refused() {
    let huge = br#"{"v":1,"type":"confirm_request","id":"c","question":"q","risk":"send","timeout_s":1e999}"#;
    let literal = br#"{"v":1,"type":"level","value":NaN}"#;

    assert!(decode_event(huge).is_err());
    assert!(decode_event(literal).is_err());
}

#[test]
fn a_value_outside_its_range_is_refused() {
    assert_eq!(
        decode_event(br#"{"v":1,"type":"level","value":1.5}"#),
        Err(WireError::InvalidField("level.value"))
    );
    assert_eq!(
        decode_event(br#"{"v":1,"type":"level","value":-0.1}"#),
        Err(WireError::InvalidField("level.value"))
    );
}

#[test]
fn invalid_utf8_bytes_are_refused() {
    let mut bytes = b"{\"v\":1,\"type\":\"say\",\"text\":\"".to_vec();
    bytes.push(0xff);
    bytes.extend_from_slice(b"\"}");

    assert_eq!(decode_event(&bytes), Err(WireError::NotUtf8));
}

#[test]
fn a_lone_surrogate_escape_is_refused() {
    assert!(decode_event(br#"{"v":1,"type":"say","text":"\ud800"}"#).is_err());
}

#[test]
fn a_stored_key_is_never_printed_by_debug() {
    let command = Command::KeySet(KeySet {
        vendor: "key".to_string(),
        value: "sk-synthetic-secret".to_string(),
    });

    let rendered = format!("{command:?}");

    assert!(!rendered.contains("sk-synthetic-secret"));
    assert!(rendered.contains("redacted"));
}

#[test]
fn an_error_never_carries_a_value_from_the_record() {
    let secret = "synthetic-secret-marker";
    let line = format!(r#"{{"v":1,"type":"action","line":"{secret}","status":5}}"#);
    let error = decode_event(line.as_bytes()).expect_err("a bad status is refused");

    assert!(!error.to_string().contains(secret));
    assert!(!format!("{error:?}").contains(secret));
}
