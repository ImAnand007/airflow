use serde_json::{Map, Value};

use crate::accounts::Accounts;
use crate::enums::{CloseReason, CoreState, PermissionState, Risk};
use crate::error::WireError;
use crate::event::{
    Action, Activity, Answer, Background, Closed, Confirmation, Download, Event, Failure, Looked,
    Models, Permissions, Ready, Transcript,
};
use crate::learned::Learned;
use crate::reader;
use crate::settings::Settings;

pub(crate) fn parse(value: &Value) -> Result<Event, WireError> {
    let map = value.as_object().ok_or(WireError::NotAnObject)?;
    let kind = map
        .get("type")
        .and_then(Value::as_str)
        .ok_or(WireError::MissingType)?;

    match kind {
        "ready" => Ok(Event::Ready(parse_ready(map)?)),
        "accounts" => Ok(Event::Accounts(Accounts::parse(
            nested(map, "accounts")?,
            "accounts",
        )?)),
        "state" => Ok(Event::State(parse_activity(map)?)),
        "transcript" => Ok(Event::Transcript(parse_transcript(map)?)),
        "action" => Ok(Event::Action(parse_action(map)?)),
        "answer" => Ok(Event::Answer(parse_answer(map)?)),
        "confirm_request" => Ok(Event::ConfirmRequest(parse_confirmation(map)?)),
        "confirm_closed" => Ok(Event::ConfirmClosed(parse_closed(map)?)),
        "overlay" => Ok(Event::Overlay(crate::overlay::parse(value)?)),
        "download" => Ok(Event::Download(parse_download(map)?)),
        "permissions" => Ok(Event::Permissions(parse_permissions(map)?)),
        "settings" => Ok(Event::Settings(Settings::parse(
            nested(map, "settings")?,
            "settings",
        )?)),
        "models" => Ok(Event::Models(parse_models(map)?)),
        "history_cleared" => Ok(Event::HistoryCleared(reader::required_nonnegative(
            map,
            "entries",
            "history_cleared.entries",
        )?)),
        "learned" => Ok(Event::Learned(Learned::parse(map)?)),
        "level" => Ok(Event::Level(reader::required_unit(
            map,
            "value",
            "level.value",
        )?)),
        "looked" => Ok(Event::Looked(parse_looked(map)?)),
        "warning" => Ok(Event::Warning(reader::required_string(
            map,
            "message",
            "warning.message",
        )?)),
        "error" => Ok(Event::Error(parse_failure(map)?)),
        "bye" => Ok(Event::Bye),
        _ => Err(WireError::UnknownType),
    }
}

fn nested<'a>(map: &'a Map<String, Value>, name: &str) -> Result<&'a Value, WireError> {
    reader::field(map, name, "record")
}

fn parse_ready(map: &Map<String, Value>) -> Result<Ready, WireError> {
    Ok(Ready {
        core_version: reader::required_string(map, "core_version", "ready.core_version")?,
        settings: Settings::parse(nested(map, "settings")?, "ready.settings")?,
        languages: reader::required_strings(map, "languages", "ready.languages")?,
        accounts: Accounts::parse(nested(map, "accounts")?, "ready.accounts")?,
    })
}

fn parse_activity(map: &Map<String, Value>) -> Result<Activity, WireError> {
    let background = match map.get("background") {
        None => None,
        Some(value) => Some(parse_background(value)?),
    };

    Ok(Activity {
        value: reader::required_enum(map, "value", "state.value", CoreState::from_wire)?,
        private: reader::optional_bool(map, "private", "state.private")?,
        background,
        checking: reader::optional_bool(map, "checking", "state.checking")?,
        guiding: reader::optional_bool(map, "guiding", "state.guiding")?,
    })
}

fn parse_background(value: &Value) -> Result<Background, WireError> {
    let map = reader::object(value, "state.background")?;

    Ok(Background {
        app: reader::required_string(map, "app", "background.app")?,
    })
}

fn parse_transcript(map: &Map<String, Value>) -> Result<Transcript, WireError> {
    Ok(Transcript {
        text: reader::required_string(map, "text", "transcript.text")?,
        lang: reader::required_string(map, "lang", "transcript.lang")?,
        is_final: reader::required_bool(map, "final", "transcript.final")?,
    })
}

fn parse_action(map: &Map<String, Value>) -> Result<Action, WireError> {
    Ok(Action {
        line: reader::required_string(map, "line", "action.line")?,
        status: reader::required_string(map, "status", "action.status")?,
        description: reader::optional_string(map, "description", "action.description")?,
        app: reader::optional_string(map, "app", "action.app")?,
        step: reader::optional_positive(map, "step", "action.step")?,
        of: reader::optional_positive(map, "of", "action.of")?,
        count: reader::optional_positive(map, "count", "action.count")?,
    })
}

fn parse_answer(map: &Map<String, Value>) -> Result<Answer, WireError> {
    Ok(Answer {
        text: reader::required_string(map, "text", "answer.text")?,
        lang: reader::required_string(map, "lang", "answer.lang")?,
    })
}

fn parse_confirmation(map: &Map<String, Value>) -> Result<Confirmation, WireError> {
    Ok(Confirmation {
        id: reader::required_string(map, "id", "confirm_request.id")?,
        question: reader::required_string(map, "question", "confirm_request.question")?,
        risk: reader::required_enum(map, "risk", "confirm_request.risk", Risk::from_wire)?,
        timeout_s: reader::required_number(map, "timeout_s", "confirm_request.timeout_s")?,
        detail: reader::optional_string(map, "detail", "confirm_request.detail")?,
    })
}

fn parse_closed(map: &Map<String, Value>) -> Result<Closed, WireError> {
    Ok(Closed {
        id: reader::required_string(map, "id", "confirm_closed.id")?,
        reason: reader::required_enum(
            map,
            "reason",
            "confirm_closed.reason",
            CloseReason::from_wire,
        )?,
    })
}

fn parse_download(map: &Map<String, Value>) -> Result<Download, WireError> {
    Ok(Download {
        name: reader::required_string(map, "name", "download.name")?,
        done: reader::required_nonnegative(map, "done", "download.done")?,
        total: reader::required_nonnegative(map, "total", "download.total")?,
    })
}

fn parse_permissions(map: &Map<String, Value>) -> Result<Permissions, WireError> {
    Ok(Permissions {
        accessibility: reader::required_enum(
            map,
            "accessibility",
            "permissions.accessibility",
            PermissionState::from_wire,
        )?,
        microphone: reader::required_enum(
            map,
            "microphone",
            "permissions.microphone",
            PermissionState::from_wire,
        )?,
        screen_recording: reader::required_enum(
            map,
            "screen_recording",
            "permissions.screen_recording",
            PermissionState::from_wire,
        )?,
        automation: reader::required_enum(
            map,
            "automation",
            "permissions.automation",
            PermissionState::from_wire,
        )?,
    })
}

fn parse_models(map: &Map<String, Value>) -> Result<Models, WireError> {
    Ok(Models {
        vendor: reader::required_string(map, "vendor", "models.vendor")?,
        ids: reader::required_strings(map, "ids", "models.ids")?,
    })
}

fn parse_looked(map: &Map<String, Value>) -> Result<Looked, WireError> {
    Ok(Looked {
        app: reader::required_string(map, "app", "looked.app")?,
        surface: reader::required_bool(map, "surface", "looked.surface")?,
    })
}

fn parse_failure(map: &Map<String, Value>) -> Result<Failure, WireError> {
    Ok(Failure {
        message: reader::required_string(map, "message", "error.message")?,
        fatal: reader::required_bool(map, "fatal", "error.fatal")?,
    })
}
