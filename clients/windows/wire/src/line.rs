use std::str;

use serde::Serialize;
use serde_json::Value;

use crate::error::WireError;
use crate::limits::{MAX_RECORD_BYTES, PROTOCOL_VERSION};

/// Validates the size, framing, Unicode, JSON and version of one record.
pub(crate) fn parse_record(bytes: &[u8]) -> Result<Value, WireError> {
    let content = strip_terminator(bytes);

    if content.len() > MAX_RECORD_BYTES {
        return Err(WireError::OversizedRecord);
    }

    if content.is_empty() {
        return Err(WireError::EmptyRecord);
    }

    if content.iter().any(|byte| *byte == b'\n' || *byte == b'\r') {
        return Err(WireError::NewlineInjection);
    }

    let text = str::from_utf8(content).map_err(|_| WireError::NotUtf8)?;
    let value: Value = serde_json::from_str(text).map_err(|_| WireError::MalformedJson)?;

    if !value.is_object() {
        return Err(WireError::NotAnObject);
    }

    check_version(&value)?;

    Ok(value)
}

/// Writes one record as canonical JSON and appends the transport newline.
pub(crate) fn encode<T: Serialize>(record: &T) -> Result<Vec<u8>, WireError> {
    let mut line = serde_json::to_vec(record).map_err(|_| WireError::NotEncodable)?;

    if line.len() > MAX_RECORD_BYTES {
        return Err(WireError::OversizedRecord);
    }

    line.push(b'\n');

    Ok(line)
}

fn strip_terminator(bytes: &[u8]) -> &[u8] {
    let Some((&b'\n', rest)) = bytes.split_last() else {
        return bytes;
    };

    match rest.split_last() {
        Some((&b'\r', before)) => before,
        _ => rest,
    }
}

fn check_version(value: &Value) -> Result<(), WireError> {
    let wanted = u64::from(PROTOCOL_VERSION);

    match value.get("v") {
        Some(Value::Number(number)) if number.as_u64() == Some(wanted) => Ok(()),
        _ => Err(WireError::WrongVersion),
    }
}
