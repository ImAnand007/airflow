use crate::error::WireError;
use crate::overlay::Frame;

use super::primitives::{
    Object, boolean, dollars, field, frame, nonnegative, nonnegative_number, positive, read_enum,
    single_line, string_ref, strings, unit,
};

pub(crate) fn required_string(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<String, WireError> {
    Ok(string_ref(field(map, name, path)?, path)?.to_string())
}

pub(crate) fn optional_string(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<String>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(string_ref(value, path)?.to_string())),
    }
}

pub(crate) fn required_bool(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<bool, WireError> {
    boolean(field(map, name, path)?, path)
}

pub(crate) fn optional_bool(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<bool>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(boolean(value, path)?)),
    }
}

pub(crate) fn required_nonnegative(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<i64, WireError> {
    nonnegative(field(map, name, path)?, path)
}

pub(crate) fn optional_positive(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<i64>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(positive(value, path)?)),
    }
}

pub(crate) fn required_number(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<f64, WireError> {
    nonnegative_number(field(map, name, path)?, path)
}

pub(crate) fn optional_nonnegative_number(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<f64>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(nonnegative_number(value, path)?)),
    }
}

pub(crate) fn optional_dollars(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<f64>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(dollars(value, path)?)),
    }
}

pub(crate) fn required_unit(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<f64, WireError> {
    unit(field(map, name, path)?, path)
}

pub(crate) fn required_strings(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Vec<String>, WireError> {
    strings(field(map, name, path)?, path)
}

pub(crate) fn optional_strings(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<Vec<String>>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(strings(value, path)?)),
    }
}

pub(crate) fn required_frame(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Frame, WireError> {
    frame(field(map, name, path)?, path)
}

pub(crate) fn required_enum<T>(
    map: &Object,
    name: &str,
    path: &'static str,
    parse: fn(&str) -> Option<T>,
) -> Result<T, WireError> {
    read_enum(field(map, name, path)?, path, parse)
}

pub(crate) fn optional_enum<T>(
    map: &Object,
    name: &str,
    path: &'static str,
    parse: fn(&str) -> Option<T>,
) -> Result<Option<T>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(read_enum(value, path, parse)?)),
    }
}

pub(crate) fn required_nullable_string(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<String>, WireError> {
    let value = field(map, name, path)?;

    if value.is_null() {
        return Ok(None);
    }

    Ok(Some(string_ref(value, path)?.to_string()))
}

pub(crate) fn optional_single_line(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<String>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(single_line(value, path)?)),
    }
}

pub(crate) fn required_account(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<String, WireError> {
    let account = required_string(map, name, path)?;

    if crate::vendors::is_account(&account) {
        return Ok(account);
    }

    Err(WireError::InvalidField(path))
}

pub(crate) fn optional_account(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<String>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => {
            let account = string_ref(value, path)?.to_string();

            if crate::vendors::is_account(&account) {
                return Ok(Some(account));
            }

            Err(WireError::InvalidField(path))
        }
    }
}
