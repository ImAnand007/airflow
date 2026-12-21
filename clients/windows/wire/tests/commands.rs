mod support;

use freefall_wire::{WireError, encode_command};

fn encoded(line: &str) -> String {
    let bytes = encode_command(line.as_bytes()).expect("the command encodes");

    assert!(
        bytes.ends_with(b"\n"),
        "the line carries a trailing newline"
    );

    String::from_utf8(bytes).expect("the line is UTF-8")
}

fn check(record: &str, expected: &str) {
    assert_eq!(support::json(&encoded(record)), support::json(expected));
}

#[test]
fn a_command_is_written_as_canonical_json_with_a_trailing_newline() {
    check(
        r#"{"v":1,"type":"say","text":"open the calculator","lang":"en"}"#,
        r#"{"v":1,"type":"say","text":"open the calculator","lang":"en"}"#,
    );
}

#[test]
fn a_settings_update_keeps_only_the_known_fields() {
    check(
        r#"{"v":1,"type":"settings_set","changes":{"look":true,"extra":1}}"#,
        r#"{"v":1,"type":"settings_set","changes":{"look":true}}"#,
    );
}

#[test]
fn a_say_drops_a_field_it_does_not_carry() {
    check(
        r#"{"v":1,"type":"say","text":"abrí la calculadora","priority":3}"#,
        r#"{"v":1,"type":"say","text":"abrí la calculadora"}"#,
    );
}

#[test]
fn a_stored_key_rides_the_line_unchanged() {
    check(
        r#"{"v":1,"type":"key_set","vendor":"key","value":"sk-test-not-a-real-key"}"#,
        r#"{"v":1,"type":"key_set","vendor":"key","value":"sk-test-not-a-real-key"}"#,
    );
}

#[test]
fn the_unit_commands_have_no_payload() {
    for kind in [
        "start",
        "stop",
        "cancel",
        "permissions_check",
        "history_clear",
        "profile_reload",
        "quit",
    ] {
        let record = format!(r#"{{"v":1,"type":"{kind}"}}"#);

        check(&record, &record);
    }
}

#[test]
fn encoding_is_idempotent() {
    let once = encoded(
        r#"{"v":1,"type":"settings_set","changes":{"account":"groq:fast-judge","metrics":false}}"#,
    );
    let twice = encoded(&once);

    assert_eq!(once, twice);
}

#[test]
fn a_command_of_an_unknown_type_is_refused() {
    assert_eq!(
        encode_command(br#"{"v":1,"type":"from_the_future"}"#),
        Err(WireError::UnknownType)
    );
}

#[test]
fn a_core_event_is_not_a_command() {
    assert_eq!(
        encode_command(br#"{"v":1,"type":"state","value":"idle"}"#),
        Err(WireError::UnknownType)
    );
}

#[test]
fn an_unknown_account_is_refused() {
    assert_eq!(
        encode_command(br#"{"v":1,"type":"settings_set","changes":{"account":"bogus"}}"#),
        Err(WireError::InvalidField("changes.account"))
    );
    assert_eq!(
        encode_command(br#"{"v":1,"type":"settings_set","changes":{"account":"key:"}}"#),
        Err(WireError::InvalidField("changes.account"))
    );
}

#[test]
fn a_vendor_with_its_model_is_accepted() {
    let line = r#"{"v":1,"type":"settings_set","changes":{"account":"key:deepseek/deepseek-v4.1-flash-1214:nitro"}}"#;

    assert!(encode_command(line.as_bytes()).is_ok());
}

#[test]
fn a_judge_model_that_is_more_than_one_line_is_refused() {
    assert_eq!(
        encode_command(
            br#"{"v":1,"type":"settings_set","changes":{"judge_model":"line one\nline two"}}"#
        ),
        Err(WireError::InvalidField("changes.judge_model"))
    );
}

#[test]
fn a_judge_model_with_a_control_character_is_refused() {
    assert_eq!(
        encode_command(br#"{"v":1,"type":"settings_set","changes":{"judge_model":"a\u0007b"}}"#),
        Err(WireError::InvalidField("changes.judge_model"))
    );
}

#[test]
fn a_privacy_entry_needs_an_app_or_a_site() {
    assert_eq!(
        encode_command(br#"{"v":1,"type":"privacy_add","kind":"folder","value":"x"}"#),
        Err(WireError::InvalidField("privacy.kind"))
    );
    check(
        r#"{"v":1,"type":"privacy_add","kind":"app","value":"com.tinyspeck.slackmacgap"}"#,
        r#"{"v":1,"type":"privacy_add","kind":"app","value":"com.tinyspeck.slackmacgap"}"#,
    );
}

#[test]
fn a_command_missing_a_required_field_is_refused() {
    assert_eq!(
        encode_command(br#"{"v":1,"type":"say"}"#),
        Err(WireError::MissingField("say.text"))
    );
    assert_eq!(
        encode_command(br#"{"v":1,"type":"confirm_reply","id":"c-1","accept":"yes"}"#),
        Err(WireError::InvalidField("confirm_reply.accept"))
    );
}
