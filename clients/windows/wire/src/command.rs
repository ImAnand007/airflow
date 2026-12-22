use std::fmt;

use serde::Serialize;
use serde_json::{Map, Value};

use crate::changes::Changes;
use crate::enums::PrivacyKind;
use crate::error::WireError;
use crate::learned::SharedFile;
use crate::reader;

/// Client identification sent before any command.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Hello {
    pub client: String,
    pub client_version: String,
}

/// A request typed instead of spoken.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Say {
    pub text: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub lang: Option<String>,
}

/// One vendor's API key handed to the core.
#[derive(Clone, PartialEq, Serialize)]
pub struct KeySet {
    pub vendor: String,
    pub value: String,
}

/// A request typed into the interface or the settings.
#[derive(Debug, Clone, PartialEq)]
pub enum Command {
    Hello(Hello),
    Start,
    Stop,
    Cancel,
    Say(Say),
    SettingsSet(Changes),
    KeySet(KeySet),
    ModelsList(ModelsList),
    ConfirmReply(ConfirmReply),
    PermissionsCheck,
    PrivacyAdd(PrivacyEntry),
    PrivacyRemove(PrivacyEntry),
    HistoryClear,
    LearnedList,
    LearnedExport(SharedFile),
    LearnedImport(SharedFile),
    ProfileReload,
    Quit,
}

/// Asks the core for one vendor's model ids.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ModelsList {
    pub vendor: String,
}

/// The person's answer to a confirmation question.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct ConfirmReply {
    pub id: String,
    pub accept: bool,
}

/// One app or site the person never sends to the cloud.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct PrivacyEntry {
    pub kind: PrivacyKind,
    pub value: String,
}

impl fmt::Debug for KeySet {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter
            .debug_struct("KeySet")
            .field("vendor", &self.vendor)
            .field("value", &"<redacted>")
            .finish()
    }
}

impl Command {
    /// The exact type text this command has on the wire.
    pub fn kind(&self) -> &'static str {
        match self {
            Self::Hello(_) => "hello",
            Self::Start => "start",
            Self::Stop => "stop",
            Self::Cancel => "cancel",
            Self::Say(_) => "say",
            Self::SettingsSet(_) => "settings_set",
            Self::KeySet(_) => "key_set",
            Self::ModelsList(_) => "models_list",
            Self::ConfirmReply(_) => "confirm_reply",
            Self::PermissionsCheck => "permissions_check",
            Self::PrivacyAdd(_) => "privacy_add",
            Self::PrivacyRemove(_) => "privacy_remove",
            Self::HistoryClear => "history_clear",
            Self::LearnedList => "learned_list",
            Self::LearnedExport(_) => "learned_export",
            Self::LearnedImport(_) => "learned_import",
            Self::ProfileReload => "profile_reload",
            Self::Quit => "quit",
        }
    }

    /// Writes this command as one canonical JSON line, including the trailing newline.
    pub fn to_line(&self) -> Result<Vec<u8>, WireError> {
        crate::line::encode(self)
    }

    pub(crate) fn parse(value: &Value) -> Result<Self, WireError> {
        let map = value.as_object().ok_or(WireError::NotAnObject)?;
        let kind = map
            .get("type")
            .and_then(Value::as_str)
            .ok_or(WireError::MissingType)?;

        match kind {
            "hello" => Ok(Self::Hello(parse_hello(map)?)),
            "start" => Ok(Self::Start),
            "stop" => Ok(Self::Stop),
            "cancel" => Ok(Self::Cancel),
            "say" => Ok(Self::Say(parse_say(map)?)),
            "settings_set" => Ok(Self::SettingsSet(Changes::parse(
                reader::field(map, "changes", "settings_set.changes")?,
                "settings_set.changes",
            )?)),
            "key_set" => Ok(Self::KeySet(parse_key_set(map)?)),
            "models_list" => Ok(Self::ModelsList(parse_models_list(map)?)),
            "confirm_reply" => Ok(Self::ConfirmReply(parse_confirm_reply(map)?)),
            "permissions_check" => Ok(Self::PermissionsCheck),
            "privacy_add" => Ok(Self::PrivacyAdd(parse_privacy(map)?)),
            "privacy_remove" => Ok(Self::PrivacyRemove(parse_privacy(map)?)),
            "history_clear" => Ok(Self::HistoryClear),
            "learned_list" => Ok(Self::LearnedList),
            "learned_export" => Ok(Self::LearnedExport(SharedFile::parse(map)?)),
            "learned_import" => Ok(Self::LearnedImport(SharedFile::parse(map)?)),
            "profile_reload" => Ok(Self::ProfileReload),
            "quit" => Ok(Self::Quit),
            _ => Err(WireError::UnknownType),
        }
    }
}

fn parse_hello(map: &Map<String, Value>) -> Result<Hello, WireError> {
    Ok(Hello {
        client: reader::required_string(map, "client", "hello.client")?,
        client_version: reader::required_string(map, "client_version", "hello.client_version")?,
    })
}

fn parse_say(map: &Map<String, Value>) -> Result<Say, WireError> {
    Ok(Say {
        text: reader::required_string(map, "text", "say.text")?,
        lang: reader::optional_string(map, "lang", "say.lang")?,
    })
}

fn parse_key_set(map: &Map<String, Value>) -> Result<KeySet, WireError> {
    Ok(KeySet {
        vendor: reader::required_string(map, "vendor", "key_set.vendor")?,
        value: reader::required_string(map, "value", "key_set.value")?,
    })
}

fn parse_models_list(map: &Map<String, Value>) -> Result<ModelsList, WireError> {
    Ok(ModelsList {
        vendor: reader::required_string(map, "vendor", "models_list.vendor")?,
    })
}

fn parse_confirm_reply(map: &Map<String, Value>) -> Result<ConfirmReply, WireError> {
    Ok(ConfirmReply {
        id: reader::required_string(map, "id", "confirm_reply.id")?,
        accept: reader::required_bool(map, "accept", "confirm_reply.accept")?,
    })
}

fn parse_privacy(map: &Map<String, Value>) -> Result<PrivacyEntry, WireError> {
    Ok(PrivacyEntry {
        kind: reader::required_enum(map, "kind", "privacy.kind", PrivacyKind::from_wire)?,
        value: reader::required_string(map, "value", "privacy.value")?,
    })
}
