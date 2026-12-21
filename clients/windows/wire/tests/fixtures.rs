mod support;

use freefall_wire::{decode_event, encode_command};

use support::{group, normalized, parse, record, to_bytes};

#[test]
fn every_client_command_decodes_and_keeps_its_shape() {
    for example in group("client_to_core") {
        let original = to_bytes(&example);
        let canonical = encode_command(&original)
            .unwrap_or_else(|error| panic!("{}: {error}", example["type"]));

        assert!(
            canonical.ends_with(b"\n"),
            "the line carries a trailing newline: {}",
            example["type"]
        );
        assert_eq!(
            normalized(&parse(&canonical)),
            normalized(&example),
            "{}",
            example["type"]
        );

        let again = encode_command(&canonical).expect("canonical JSON is accepted again");

        assert_eq!(
            canonical, again,
            "encoding is idempotent for {}",
            example["type"]
        );
    }
}

#[test]
fn every_core_event_decodes_and_keeps_its_shape() {
    for example in group("core_to_client") {
        let original = to_bytes(&example);
        let event =
            decode_event(&original).unwrap_or_else(|error| panic!("{}: {error}", example["type"]));
        let encoded = serde_json::to_vec(&event).expect("a typed event encodes");

        assert_eq!(
            normalized(&parse(&encoded)),
            normalized(&example),
            "{} keeps its shape",
            example["type"]
        );
        assert_eq!(
            decode_event(&encoded).expect("a re-encoded event decodes"),
            event,
            "{} round trips through its type",
            example["type"]
        );
    }
}

#[test]
fn a_record_of_an_unknown_type_is_refused_so_the_caller_can_skip_it() {
    for example in group("ignored") {
        let bytes = to_bytes(&example);

        assert_eq!(
            decode_event(&bytes),
            Err(freefall_wire::WireError::UnknownType)
        );
        assert_eq!(
            encode_command(&bytes),
            Err(freefall_wire::WireError::UnknownType)
        );
    }
}

#[test]
fn an_unknown_field_is_read_as_if_it_were_not_there() {
    for pair in group("tolerated") {
        let record_bytes = to_bytes(&record(&pair));
        let plain_bytes = to_bytes(&pair["as"]);

        let event_pair = (decode_event(&record_bytes), decode_event(&plain_bytes));

        if let (Ok(from_record), Ok(from_plain)) = &event_pair {
            assert_eq!(from_record, from_plain, "{}", pair["record"]["type"]);
        }

        let command_pair = (encode_command(&record_bytes), encode_command(&plain_bytes));

        if let (Ok(from_record), Ok(from_plain)) = &command_pair {
            assert_eq!(
                normalized(&parse(from_record)),
                normalized(&parse(from_plain)),
                "{}",
                pair["record"]["type"]
            );
        }

        assert!(
            event_pair.0.is_ok() || command_pair.0.is_ok(),
            "{} is a known record",
            pair["record"]["type"]
        );
    }
}

#[test]
fn every_rejected_record_is_refused_in_both_directions() {
    for case in group("rejected") {
        let bytes = to_bytes(&case);

        assert!(
            decode_event(&bytes).is_err(),
            "{} must not decode",
            case["why"]
        );
        assert!(
            encode_command(&bytes).is_err(),
            "{} must not encode",
            case["why"]
        );
    }
}

#[test]
fn the_schema_and_the_record_sets_agree() {
    let schema = support::schema();
    let definitions = schema["$defs"]
        .as_object()
        .expect("the schema has definitions");
    let mut record_types: Vec<String> = group("core_to_client")
        .iter()
        .map(|example| example["type"].as_str().unwrap_or_default().to_string())
        .collect();
    record_types.extend(
        group("client_to_core")
            .iter()
            .map(|example| example["type"].as_str().unwrap_or_default().to_string()),
    );

    for kind in &record_types {
        assert!(
            definitions.contains_key(kind),
            "{kind} is declared in the schema"
        );
    }
}
