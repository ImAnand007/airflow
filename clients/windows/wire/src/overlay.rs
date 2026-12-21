use serde::Serialize;
use serde_json::Value;

use crate::enums::MarkShape;
use crate::error::WireError;
use crate::reader;
use crate::reader::Object;

/// Global points measured from the primary display's upper left.
#[derive(Debug, Clone, Copy, PartialEq, Serialize)]
pub struct Frame(pub [f64; 4]);

/// Timed highlight of a target.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Ring {
    pub frame: Frame,
    pub label: String,
    pub ms: f64,
}

/// A mark drawn on a target.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Drawing {
    pub shape: MarkShape,
    pub frame: Frame,
    pub label: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ms: Option<f64>,
}

/// A short message beside a target or above the transcript.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Note {
    pub text: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub frame: Option<Frame>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub ms: Option<f64>,
}

/// What to show over the screen.
#[derive(Debug, Clone, PartialEq)]
pub enum Overlay {
    Ring(Ring),
    Draw(Drawing),
    Note(Note),
    Clear,
}

const DEFAULT_RING_MILLISECONDS: f64 = 1200.0;

pub(crate) fn parse(value: &Value) -> Result<Overlay, WireError> {
    let map = reader::object(value, "overlay")?;

    match reader::required_string(map, "op", "overlay.op")?.as_str() {
        "clear" => Ok(Overlay::Clear),
        "ring" => Ok(Overlay::Ring(parse_ring(map)?)),
        "draw" => Ok(Overlay::Draw(parse_drawing(map)?)),
        "note" => Ok(Overlay::Note(parse_note(map)?)),
        _ => Err(WireError::InvalidField("overlay.op")),
    }
}

fn parse_ring(map: &Object) -> Result<Ring, WireError> {
    Ok(Ring {
        frame: reader::required_frame(map, "frame", "overlay.frame")?,
        label: reader::optional_string(map, "label", "overlay.label")?.unwrap_or_default(),
        ms: reader::optional_nonnegative_number(map, "ms", "overlay.ms")?
            .unwrap_or(DEFAULT_RING_MILLISECONDS),
    })
}

fn parse_drawing(map: &Object) -> Result<Drawing, WireError> {
    let shape = reader::required_string(map, "shape", "overlay.shape")?;

    Ok(Drawing {
        shape: MarkShape::from_wire(&shape).unwrap_or(MarkShape::Box),
        frame: reader::required_frame(map, "frame", "overlay.frame")?,
        label: reader::optional_string(map, "label", "overlay.label")?.unwrap_or_default(),
        ms: reader::optional_nonnegative_number(map, "ms", "overlay.ms")?,
    })
}

fn parse_note(map: &Object) -> Result<Note, WireError> {
    Ok(Note {
        text: reader::required_string(map, "text", "overlay.text")?,
        frame: optional_frame(map, "frame", "overlay.frame")?,
        ms: reader::optional_nonnegative_number(map, "ms", "overlay.ms")?,
    })
}

fn optional_frame(
    map: &Object,
    name: &str,
    path: &'static str,
) -> Result<Option<Frame>, WireError> {
    match map.get(name) {
        None => Ok(None),
        Some(value) => Ok(Some(reader::frame(value, path)?)),
    }
}
