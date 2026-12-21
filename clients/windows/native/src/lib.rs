mod bridge;

pub use bridge::{Reply, freefall_call, freefall_reply_free};

use serde::Serialize;
use serde::de::DeserializeOwned;
use serde_json::Value;

pub const MAXIMUM_MESSAGE_BYTES: usize = 64 * 1024 * 1024;
pub const VERSION: u32 = 1;

const UNKNOWN_OPERATION: &str = "unknown operation";
const INVALID_OPERATION: &str = "operation needs a module and a suffix";
const INVALID_PAYLOAD: &str = "payload is not a JSON object";
const INVALID_ANSWER: &str = "answer cannot be encoded";
const UNDECODABLE_PAYLOAD: &str = "payload cannot be decoded";

/// Encode `answer` as the UTF-8 JSON the Python transport reads.
pub fn encode<T: Serialize>(answer: &T) -> Result<Vec<u8>, &'static str> {
    serde_json::to_vec(answer).map_err(|_error| INVALID_ANSWER)
}

/// Decode `payload` as the typed value a handler expects.
pub fn decode<T: DeserializeOwned>(payload: &[u8]) -> Result<T, &'static str> {
    serde_json::from_slice(payload).map_err(|_error| UNDECODABLE_PAYLOAD)
}

/// Run the handler of the module named before the first dot in `operation`.
pub fn dispatch(operation: &str, payload: &[u8]) -> Result<Vec<u8>, &'static str> {
    if !is_json_object(payload) {
        return Err(INVALID_PAYLOAD);
    }

    let (module, suffix) = split_operation(operation)?;

    match module {
        "system" => system(suffix),
        _ => Err(UNKNOWN_OPERATION),
    }
}

fn is_json_object(payload: &[u8]) -> bool {
    matches!(
        serde_json::from_slice::<Value>(payload),
        Ok(Value::Object(_))
    )
}

fn split_operation(operation: &str) -> Result<(&str, &str), &'static str> {
    let (module, suffix) = operation.split_once('.').ok_or(INVALID_OPERATION)?;

    if module.is_empty() || suffix.is_empty() {
        return Err(INVALID_OPERATION);
    }

    Ok((module, suffix))
}

fn system(operation: &str) -> Result<Vec<u8>, &'static str> {
    match operation {
        "version" => encode(&VERSION),
        _ => Err(UNKNOWN_OPERATION),
    }
}

#[cfg(test)]
mod tests {
    use serde::{Deserialize, Serialize};

    use super::*;

    #[derive(Debug, Deserialize, PartialEq, Serialize)]
    struct Handshake {
        version: u32,
    }

    #[test]
    fn version_operation_answers_the_handshake_integer() {
        assert_eq!(dispatch("system.version", b"{}"), Ok(b"1".to_vec()));
    }

    #[test]
    fn unknown_module_is_rejected() {
        assert_eq!(dispatch("printer.queue", b"{}"), Err(UNKNOWN_OPERATION));
    }

    #[test]
    fn unknown_operation_inside_a_known_module_is_rejected() {
        assert_eq!(dispatch("system.halt", b"{}"), Err(UNKNOWN_OPERATION));
    }

    #[test]
    fn operation_without_a_module_is_rejected() {
        assert_eq!(dispatch("version", b"{}"), Err(INVALID_OPERATION));
    }

    #[test]
    fn operation_without_a_suffix_is_rejected() {
        assert_eq!(dispatch("system.", b"{}"), Err(INVALID_OPERATION));
    }

    #[test]
    fn payload_that_is_not_a_json_object_is_rejected() {
        assert_eq!(dispatch("system.version", b"[]"), Err(INVALID_PAYLOAD));
        assert_eq!(dispatch("system.version", b"{}"), Ok(b"1".to_vec()));
    }

    #[test]
    fn payload_that_is_not_json_is_rejected() {
        assert_eq!(dispatch("system.version", b"{"), Err(INVALID_PAYLOAD));
    }

    #[test]
    fn encode_and_decode_round_trip_a_derived_struct() {
        let answer = Handshake { version: VERSION };

        let payload = encode(&answer).expect("the handshake encodes");
        let decoded: Handshake = decode(&payload).expect("the handshake decodes");

        assert_eq!(decoded, answer);
    }

    #[test]
    fn decode_rejects_a_payload_of_another_shape() {
        assert_eq!(
            decode::<Handshake>(b"{\"version\":\"one\"}"),
            Err(UNDECODABLE_PAYLOAD)
        );
    }
}
