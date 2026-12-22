use serde::Serialize;

use crate::accounts::Accounts;
use crate::enums::{CloseReason, CoreState, PermissionState, Risk};
use crate::error::WireError;
use crate::learned::Learned;
use crate::overlay::Overlay;
use crate::settings::Settings;

/// Startup capabilities.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Ready {
    pub core_version: String,
    pub settings: Settings,
    pub languages: Vec<String>,
    pub accounts: Accounts,
}

/// The app whose window a command works in while another app is in front.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Background {
    pub app: String,
}

/// One activity transition.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Activity {
    pub value: CoreState,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub private: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub background: Option<Background>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub checking: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub guiding: Option<bool>,
}

/// Partial or complete speech.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Transcript {
    pub text: String,
    pub lang: String,
    #[serde(rename = "final")]
    pub is_final: bool,
}

/// Execution feedback.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Action {
    pub line: String,
    pub status: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub description: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub app: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub step: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub of: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub count: Option<i64>,
}

/// Response displayed by the client.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Answer {
    pub text: String,
    pub lang: String,
}

/// A time-limited question from the safety gate.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Confirmation {
    pub id: String,
    pub question: String,
    pub risk: Risk,
    pub timeout_s: f64,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub detail: Option<String>,
}

/// End of a question.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Closed {
    pub id: String,
    pub reason: CloseReason,
}

/// Model transfer progress.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Download {
    pub name: String,
    pub done: i64,
    pub total: i64,
}

/// System access reported by the core.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Permissions {
    pub accessibility: PermissionState,
    pub microphone: PermissionState,
    pub screen_recording: PermissionState,
    pub automation: PermissionState,
}

/// Model ids one vendor offers.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Models {
    pub vendor: String,
    pub ids: Vec<String>,
}

/// A picture of the screen went to the cloud planner.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Looked {
    pub app: String,
    pub surface: bool,
}

/// Core failure report.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Failure {
    pub message: String,
    pub fatal: bool,
}

/// Records on the child's standard output.
#[derive(Debug, Clone, PartialEq)]
pub enum Event {
    Ready(Ready),
    Accounts(Accounts),
    State(Activity),
    Transcript(Transcript),
    Action(Action),
    Answer(Answer),
    ConfirmRequest(Confirmation),
    ConfirmClosed(Closed),
    Overlay(Overlay),
    Download(Download),
    Permissions(Permissions),
    Settings(Settings),
    Models(Models),
    HistoryCleared(i64),
    Learned(Learned),
    Level(f64),
    Looked(Looked),
    Warning(String),
    Error(Failure),
    Bye,
}

impl Event {
    /// The exact type text this event has on the wire.
    pub fn kind(&self) -> &'static str {
        match self {
            Self::Ready(_) => "ready",
            Self::Accounts(_) => "accounts",
            Self::State(_) => "state",
            Self::Transcript(_) => "transcript",
            Self::Action(_) => "action",
            Self::Answer(_) => "answer",
            Self::ConfirmRequest(_) => "confirm_request",
            Self::ConfirmClosed(_) => "confirm_closed",
            Self::Overlay(_) => "overlay",
            Self::Download(_) => "download",
            Self::Permissions(_) => "permissions",
            Self::Settings(_) => "settings",
            Self::Models(_) => "models",
            Self::HistoryCleared(_) => "history_cleared",
            Self::Learned(_) => "learned",
            Self::Level(_) => "level",
            Self::Looked(_) => "looked",
            Self::Warning(_) => "warning",
            Self::Error(_) => "error",
            Self::Bye => "bye",
        }
    }

    /// Reads one core record into a typed event.
    pub(crate) fn parse(value: &serde_json::Value) -> Result<Self, WireError> {
        crate::eventparse::parse(value)
    }
}
