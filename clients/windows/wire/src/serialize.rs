use serde::{Serialize, Serializer};
use serde_json::{Map, Value};

use crate::command::Command;
use crate::event::Event;
use crate::overlay::Overlay;

impl Serialize for Event {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        let value = self
            .to_value()
            .map_err(<S::Error as serde::ser::Error>::custom)?;

        value.serialize(serializer)
    }
}

impl Serialize for Command {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: Serializer,
    {
        let value = self
            .to_value()
            .map_err(<S::Error as serde::ser::Error>::custom)?;

        value.serialize(serializer)
    }
}

impl Event {
    fn to_value(&self) -> Result<Value, serde_json::Error> {
        let mut fields = Map::new();

        match self {
            Self::Ready(ready) => flatten(&mut fields, ready)?,
            Self::Accounts(accounts) => wrap(&mut fields, "accounts", accounts)?,
            Self::State(activity) => flatten(&mut fields, activity)?,
            Self::Transcript(transcript) => flatten(&mut fields, transcript)?,
            Self::Action(action) => flatten(&mut fields, action)?,
            Self::Answer(answer) => flatten(&mut fields, answer)?,
            Self::ConfirmRequest(confirmation) => flatten(&mut fields, confirmation)?,
            Self::ConfirmClosed(closed) => flatten(&mut fields, closed)?,
            Self::Overlay(overlay) => fields.extend(overlay_fields(overlay)?),
            Self::Download(download) => flatten(&mut fields, download)?,
            Self::Permissions(permissions) => flatten(&mut fields, permissions)?,
            Self::Settings(settings) => wrap(&mut fields, "settings", settings)?,
            Self::Models(models) => flatten(&mut fields, models)?,
            Self::HistoryCleared(entries) => insert(&mut fields, "entries", Value::from(*entries)),
            Self::Learned(learned) => flatten(&mut fields, learned)?,
            Self::Level(value) => insert(&mut fields, "value", Value::from(*value)),
            Self::Looked(looked) => flatten(&mut fields, looked)?,
            Self::Warning(message) => insert(&mut fields, "message", Value::from(message.clone())),
            Self::Error(failure) => flatten(&mut fields, failure)?,
            Self::Bye => {}
        }

        Ok(envelope(self.kind(), fields))
    }
}

impl Command {
    fn to_value(&self) -> Result<Value, serde_json::Error> {
        let mut fields = Map::new();

        match self {
            Self::Hello(hello) => flatten(&mut fields, hello)?,
            Self::Say(say) => flatten(&mut fields, say)?,
            Self::SettingsSet(changes) => wrap(&mut fields, "changes", changes)?,
            Self::KeySet(key) => flatten(&mut fields, key)?,
            Self::ModelsList(models) => flatten(&mut fields, models)?,
            Self::ConfirmReply(reply) => flatten(&mut fields, reply)?,
            Self::LearnedExport(file) | Self::LearnedImport(file) => flatten(&mut fields, file)?,
            Self::PrivacyAdd(entry) | Self::PrivacyRemove(entry) => flatten(&mut fields, entry)?,
            Self::Start
            | Self::Stop
            | Self::Cancel
            | Self::PermissionsCheck
            | Self::HistoryClear
            | Self::LearnedList
            | Self::ProfileReload
            | Self::Quit => {}
        }

        Ok(envelope(self.kind(), fields))
    }
}

fn overlay_fields(overlay: &Overlay) -> Result<Map<String, Value>, serde_json::Error> {
    let mut fields = Map::new();

    match overlay {
        Overlay::Ring(ring) => {
            insert(&mut fields, "op", Value::from("ring"));
            flatten(&mut fields, ring)?;
        }
        Overlay::Draw(drawing) => {
            insert(&mut fields, "op", Value::from("draw"));
            flatten(&mut fields, drawing)?;
        }
        Overlay::Note(note) => {
            insert(&mut fields, "op", Value::from("note"));
            flatten(&mut fields, note)?;
        }
        Overlay::Clear => insert(&mut fields, "op", Value::from("clear")),
    }

    Ok(fields)
}

fn flatten<T: Serialize>(
    fields: &mut Map<String, Value>,
    payload: &T,
) -> Result<(), serde_json::Error> {
    if let Value::Object(entries) = serde_json::to_value(payload)? {
        fields.extend(entries);
    }

    Ok(())
}

fn wrap<T: Serialize>(
    fields: &mut Map<String, Value>,
    key: &str,
    payload: &T,
) -> Result<(), serde_json::Error> {
    insert(fields, key, serde_json::to_value(payload)?);

    Ok(())
}

fn insert(fields: &mut Map<String, Value>, key: &str, value: Value) {
    fields.insert(key.to_string(), value);
}

fn envelope(kind: &'static str, fields: Map<String, Value>) -> Value {
    let mut record = Map::new();
    record.insert("v".to_string(), Value::from(1u8));
    record.insert("type".to_string(), Value::from(kind));
    record.extend(fields);

    Value::Object(record)
}
