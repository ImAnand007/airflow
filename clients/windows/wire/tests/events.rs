mod support;

use freefall_wire::{WireError, decode_event};
use serde_json::Value;

fn encoded(record: &str) -> Value {
    let event = decode_event(record.as_bytes()).expect("the record decodes");
    let line = serde_json::to_vec(&event).expect("the event encodes");

    support::json(&String::from_utf8(line).expect("the line is UTF-8"))
}

fn check(record: &str, expected: &str) {
    assert_eq!(encoded(record), support::json(expected));
}

#[test]
fn a_state_without_flags_writes_only_its_value() {
    check(
        r#"{"v":1,"type":"state","value":"idle"}"#,
        r#"{"v":1,"type":"state","value":"idle"}"#,
    );
}

#[test]
fn a_state_keeps_privacy_background_and_the_two_flags() {
    check(
        r#"{"v":1,"type":"state","value":"acting","private":true,"background":{"app":"Google Chrome"},"checking":true}"#,
        r#"{"v":1,"type":"state","value":"acting","private":true,"background":{"app":"Google Chrome"},"checking":true}"#,
    );
}

#[test]
fn a_ring_carries_its_default_seconds_and_an_empty_label() {
    check(
        r#"{"v":1,"type":"overlay","op":"ring","frame":[1,2,3,4]}"#,
        r#"{"v":1,"type":"overlay","op":"ring","frame":[1,2,3,4],"label":"","ms":1200}"#,
    );
}

#[test]
fn a_shape_this_client_does_not_know_is_drawn_as_a_box() {
    check(
        r#"{"v":1,"type":"overlay","op":"draw","shape":"spiral","frame":[1,2,3,4],"label":"x"}"#,
        r#"{"v":1,"type":"overlay","op":"draw","shape":"box","frame":[1,2,3,4],"label":"x"}"#,
    );
}

#[test]
fn a_note_keeps_its_text_frame_and_time() {
    check(
        r#"{"v":1,"type":"overlay","op":"note","text":"hi","frame":[1,2,3,4],"ms":4000}"#,
        r#"{"v":1,"type":"overlay","op":"note","text":"hi","frame":[1,2,3,4],"ms":4000}"#,
    );
}

#[test]
fn a_draw_without_a_frame_or_an_unknown_op_is_refused() {
    assert_eq!(
        decode_event(br#"{"v":1,"type":"overlay","op":"draw","shape":"box"}"#),
        Err(WireError::MissingField("overlay.frame"))
    );
    assert_eq!(
        decode_event(br#"{"v":1,"type":"overlay","op":"sparkle"}"#),
        Err(WireError::InvalidField("overlay.op"))
    );
}

#[test]
fn a_settings_record_from_an_older_core_omits_the_fields_it_lacked() {
    check(
        r#"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"fn","cloud":"off","account":"none","speak_answers":true,"background":true}}"#,
        r#"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"fn","cloud":"off","account":"none","background":true}}"#,
    );
}

#[test]
fn a_looked_record_carries_the_app_and_the_kind_of_picture() {
    check(
        r#"{"v":1,"type":"looked","app":"Figma","surface":false}"#,
        r#"{"v":1,"type":"looked","app":"Figma","surface":false}"#,
    );
}

#[test]
fn an_action_keeps_its_optional_fields_and_repetition_count() {
    check(
        r#"{"v":1,"type":"action","line":"press","status":"done","description":"Pressing Send","app":"Mail","step":2,"of":3,"count":5}"#,
        r#"{"v":1,"type":"action","line":"press","status":"done","description":"Pressing Send","app":"Mail","step":2,"of":3,"count":5}"#,
    );
}

#[test]
fn a_repetition_count_must_be_positive() {
    for count in ["0", "-1", "true", "1.5"] {
        let record =
            format!(r#"{{"v":1,"type":"action","line":"press","status":"done","count":{count}}}"#);

        assert_eq!(
            decode_event(record.as_bytes()),
            Err(WireError::InvalidField("action.count")),
            "{count}"
        );
    }
}

#[test]
fn a_negative_download_or_history_count_is_refused() {
    assert_eq!(
        decode_event(br#"{"v":1,"type":"download","name":"selector","done":-1,"total":10}"#),
        Err(WireError::InvalidField("download.done"))
    );
    assert_eq!(
        decode_event(br#"{"v":1,"type":"history_cleared","entries":-1}"#),
        Err(WireError::InvalidField("history_cleared.entries"))
    );
}

#[test]
fn a_negative_number_of_skills_is_refused() {
    let counted =
        br#"{"v":1,"type":"learned","file":"/w.yaml","apps":[{"name":"Finder","skills":-1}]}"#;
    let shared = br#"{"v":1,"type":"learned","file":"/w.yaml","apps":[],"shared":-1}"#;
    let shipped = br#"{"v":1,"type":"learned","file":"/w.yaml","apps":[],"shipped":-1}"#;

    assert_eq!(
        decode_event(counted),
        Err(WireError::InvalidField("learned.apps.skills"))
    );
    assert_eq!(
        decode_event(shared),
        Err(WireError::InvalidField("learned.shared"))
    );
    assert_eq!(
        decode_event(shipped),
        Err(WireError::InvalidField("learned.shipped"))
    );
}
