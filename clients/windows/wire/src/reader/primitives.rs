use serde_json::{Map, Value};

use crate::error::WireError;
use crate::limits::{MAX_DOLLARS, MAX_SINGLE_LINE_LENGTH};
use crate::overlay::Frame;

pub(crate) type Object = Map<String, Value>;

/// Reads a field, failing when it is absent.
pub(crate) fn field<'a>(
    map: &'a Object,
    name: &str,
    path: &'static str,
) -> Result<&'a Value, WireError> {
    map.get(name).ok_or(WireError::MissingField(path))
}

/// Reads a value as an object.
pub(crate) fn object<'a>(value: &'a Value, path: &'static str) -> Result<&'a Object, WireError> {
    value.as_object().ok_or(WireError::InvalidField(path))
}

/// Reads a value as an array.
pub(crate) fn array<'a>(value: &'a Value, path: &'static str) -> Result<&'a Vec<Value>, WireError> {
    value.as_array().ok_or(WireError::InvalidField(path))
}

pub(crate) fn string_ref<'a>(value: &'a Value, path: &'static str) -> Result<&'a str, WireError> {
    value.as_str().ok_or(WireError::InvalidField(path))
}

pub(crate) fn boolean(value: &Value, path: &'static str) -> Result<bool, WireError> {
    value.as_bool().ok_or(WireError::InvalidField(path))
}

fn integer(value: &Value, path: &'static str) -> Result<i64, WireError> {
    value.as_i64().ok_or(WireError::InvalidField(path))
}

pub(crate) fn nonnegative(value: &Value, path: &'static str) -> Result<i64, WireError> {
    let number = integer(value, path)?;

    if number < 0 {
        return Err(WireError::InvalidField(path));
    }

    Ok(number)
}

pub(crate) fn positive(value: &Value, path: &'static str) -> Result<i64, WireError> {
    let number = integer(value, path)?;

    if number < 1 {
        return Err(WireError::InvalidField(path));
    }

    Ok(number)
}

fn number(value: &Value, path: &'static str) -> Result<f64, WireError> {
    let parsed = value.as_f64().ok_or(WireError::InvalidField(path))?;

    if !parsed.is_finite() {
        return Err(WireError::InvalidField(path));
    }

    Ok(parsed)
}

pub(crate) fn nonnegative_number(value: &Value, path: &'static str) -> Result<f64, WireError> {
    let parsed = number(value, path)?;

    if parsed < 0.0 {
        return Err(WireError::InvalidField(path));
    }

    Ok(parsed)
}

pub(crate) fn dollars(value: &Value, path: &'static str) -> Result<f64, WireError> {
    let parsed = nonnegative_number(value, path)?;

    if parsed > MAX_DOLLARS {
        return Err(WireError::InvalidField(path));
    }

    Ok(parsed)
}

pub(crate) fn single_line(value: &Value, path: &'static str) -> Result<String, WireError> {
    let text = string_ref(value, path)?;

    if text.chars().count() > MAX_SINGLE_LINE_LENGTH || text.chars().any(char::is_control) {
        return Err(WireError::InvalidField(path));
    }

    Ok(text.to_string())
}

pub(crate) fn unit(value: &Value, path: &'static str) -> Result<f64, WireError> {
    let parsed = number(value, path)?;

    if !(0.0..=1.0).contains(&parsed) {
        return Err(WireError::InvalidField(path));
    }

    Ok(parsed)
}

/// Reads exactly four finite numbers as a frame.
pub(crate) fn frame(value: &Value, path: &'static str) -> Result<Frame, WireError> {
    let entries = array(value, path)?;

    if entries.len() != 4 {
        return Err(WireError::InvalidField(path));
    }

    let mut numbers = [0.0; 4];

    for (slot, entry) in numbers.iter_mut().zip(entries) {
        *slot = number(entry, path)?;
    }

    Ok(Frame(numbers))
}

pub(crate) fn strings(value: &Value, path: &'static str) -> Result<Vec<String>, WireError> {
    let entries = array(value, path)?;

    entries
        .iter()
        .map(|entry| Ok(string_ref(entry, path)?.to_string()))
        .collect()
}

pub(crate) fn read_enum<T>(
    value: &Value,
    path: &'static str,
    parse: fn(&str) -> Option<T>,
) -> Result<T, WireError> {
    parse(string_ref(value, path)?).ok_or(WireError::InvalidField(path))
}
