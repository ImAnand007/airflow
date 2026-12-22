//! The Freefall core <-> client wire protocol, version 1, for the Windows client.
//!
//! One record is one JSON object on one line, UTF-8, at most [`MAX_RECORD_BYTES`]. The
//! crate validates untrusted input at the boundary and reads it into typed messages:
//! [`decode_event`] turns a record from the Python core into an [`Event`], and
//! [`encode_command`] validates a record from the interface and returns canonical JSON
//! with the trailing newline the transport expects.

mod accounts;
mod changes;
mod command;
mod enums;
mod error;
mod event;
mod eventparse;
mod learned;
mod limits;
mod line;
mod overlay;
mod reader;
mod serialize;
mod settings;
mod vendors;

pub use accounts::{Accounts, Vendor};
pub use changes::Changes;
pub use command::{Command, ConfirmReply, Hello, KeySet, ModelsList, PrivacyEntry, Say};
pub use enums::{
    Activation, AgentMode, CloseReason, CloudPolicy, Conversation, CoreState, MarkShape,
    PermissionState, PrivacyKind, Risk,
};
pub use error::WireError;
pub use event::{
    Action, Activity, Answer, Background, Closed, Confirmation, Download, Event, Failure, Looked,
    Models, Permissions, Ready, Transcript,
};
pub use learned::{Learned, LearnedApp, SharedFile};
pub use limits::{MAX_RECORD_BYTES, PROTOCOL_VERSION};
pub use overlay::{Drawing, Frame, Note, Overlay, Ring};
pub use settings::Settings;
pub use vendors::VENDORS;

/// Reads one record from the core into a typed event.
///
/// Returns [`WireError::UnknownType`] for a record type this client does not know, so a
/// newer core still works and the caller may skip that record.
pub fn decode_event(bytes: &[u8]) -> Result<Event, WireError> {
    let value = line::parse_record(bytes)?;

    Event::parse(&value)
}

/// Validates one command from the interface and returns canonical JSON with a trailing newline.
pub fn encode_command(bytes: &[u8]) -> Result<Vec<u8>, WireError> {
    let value = line::parse_record(bytes)?;

    Command::parse(&value)?.to_line()
}
