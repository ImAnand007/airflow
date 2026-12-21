#![allow(dead_code)]

use std::path::PathBuf;

use serde_json::Value;

pub fn fixtures() -> Value {
    let path =
        PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../protocol/fixtures/messages.json");
    let text = std::fs::read_to_string(path).expect("the shared fixtures are readable");

    serde_json::from_str(&text).expect("the shared fixtures are JSON")
}

pub fn group(name: &str) -> Vec<Value> {
    fixtures()[name].as_array().cloned().unwrap_or_default()
}

pub fn schema() -> Value {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../../protocol/freefall-protocol.v1.json");
    let text = std::fs::read_to_string(path).expect("the shared schema is readable");

    serde_json::from_str(&text).expect("the shared schema is JSON")
}

pub fn record(example: &Value) -> Value {
    example
        .get("record")
        .cloned()
        .unwrap_or_else(|| example.clone())
}

pub fn to_bytes(value: &Value) -> Vec<u8> {
    serde_json::to_vec(value).expect("a fixture value encodes")
}

pub fn parse(bytes: &[u8]) -> Value {
    serde_json::from_slice(bytes).expect("an encoded line is JSON")
}

/// Parses a JSON line with every number read as a float, for an order-independent comparison.
pub fn json(text: &str) -> Value {
    normalized(&parse(text.as_bytes()))
}

/// Compares two JSON values with every number read as a float, the way the Swift client compares.
pub fn normalized(value: &Value) -> Value {
    match value {
        Value::Number(number) => Value::from(number.as_f64().unwrap_or(0.0)),
        Value::Array(entries) => Value::Array(entries.iter().map(normalized).collect()),
        Value::Object(fields) => Value::Object(
            fields
                .iter()
                .map(|(key, value)| (key.clone(), normalized(value)))
                .collect(),
        ),
        other => other.clone(),
    }
}
