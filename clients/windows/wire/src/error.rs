use std::error::Error;
use std::fmt;

/// A failure at the JSON lines boundary.
///
/// Variants carry only static field paths, never a value from the record, so a
/// secret or a spoken password can never reach a log through an error.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum WireError {
    /// The bytes are not valid UTF-8.
    NotUtf8,
    /// The record carried no content after the transport newline.
    EmptyRecord,
    /// The record contained an embedded carriage return or line feed.
    NewlineInjection,
    /// The record was larger than [`crate::MAX_RECORD_BYTES`].
    OversizedRecord,
    /// The bytes were not one JSON object.
    MalformedJson,
    /// The top-level value was not a JSON object.
    NotAnObject,
    /// The `v` field was missing or was not the integer 1.
    WrongVersion,
    /// The `type` field was missing or was not a string.
    MissingType,
    /// The `type` was a record this client does not know, so it can be skipped.
    UnknownType,
    /// A required field was absent.
    MissingField(&'static str),
    /// A field was present but held the wrong value.
    InvalidField(&'static str),
    /// A typed record could not be written back as JSON.
    NotEncodable,
}

impl fmt::Display for WireError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::NotUtf8 => write!(formatter, "the record is not valid UTF-8"),
            Self::EmptyRecord => write!(formatter, "the record is empty"),
            Self::NewlineInjection => write!(formatter, "the record contains a newline"),
            Self::OversizedRecord => write!(formatter, "the record exceeds the byte budget"),
            Self::MalformedJson => write!(formatter, "the record is not JSON"),
            Self::NotAnObject => write!(formatter, "the record is not a JSON object"),
            Self::WrongVersion => write!(formatter, "the record is not protocol version 1"),
            Self::MissingType => write!(formatter, "the record has no type"),
            Self::UnknownType => write!(formatter, "the record type is unknown"),
            Self::MissingField(field) => write!(formatter, "the record has no {field}"),
            Self::InvalidField(field) => write!(formatter, "the record has an invalid {field}"),
            Self::NotEncodable => write!(formatter, "the record cannot be encoded"),
        }
    }
}

impl Error for WireError {}
