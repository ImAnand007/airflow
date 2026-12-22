use serde::Serialize;
use serde_json::Value;

use crate::enums::{Activation, AgentMode, CloudPolicy, Conversation};
use crate::error::WireError;
use crate::reader;

/// A partial settings update; only the fields a client changed are present.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Changes {
    #[serde(skip_serializing_if = "Option::is_none")]
    pub language: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub activation: Option<Activation>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub hold_key: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub cloud: Option<CloudPolicy>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub account: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub background: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub show_targets: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub look: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub browser_commands: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub mode: Option<AgentMode>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub speak_replies: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub conversation: Option<Conversation>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub look_always: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub judge: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub judge_model: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub look_strict: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub idle_release: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub metrics: Option<bool>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub most_usd: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shipped_skills: Option<bool>,
}

impl Changes {
    pub(crate) fn parse(value: &Value, path: &'static str) -> Result<Self, WireError> {
        let map = reader::object(value, path)?;

        Ok(Changes {
            language: reader::optional_string(map, "language", "changes.language")?,
            activation: reader::optional_enum(
                map,
                "activation",
                "changes.activation",
                Activation::from_wire,
            )?,
            hold_key: reader::optional_string(map, "hold_key", "changes.hold_key")?,
            cloud: reader::optional_enum(map, "cloud", "changes.cloud", CloudPolicy::from_wire)?,
            account: reader::optional_account(map, "account", "changes.account")?,
            background: reader::optional_bool(map, "background", "changes.background")?,
            show_targets: reader::optional_bool(map, "show_targets", "changes.show_targets")?,
            look: reader::optional_bool(map, "look", "changes.look")?,
            browser_commands: reader::optional_bool(
                map,
                "browser_commands",
                "changes.browser_commands",
            )?,
            mode: reader::optional_enum(map, "mode", "changes.mode", AgentMode::from_wire)?,
            speak_replies: reader::optional_bool(map, "speak_replies", "changes.speak_replies")?,
            conversation: reader::optional_enum(
                map,
                "conversation",
                "changes.conversation",
                Conversation::from_wire,
            )?,
            look_always: reader::optional_bool(map, "look_always", "changes.look_always")?,
            judge: reader::optional_bool(map, "judge", "changes.judge")?,
            judge_model: reader::optional_single_line(map, "judge_model", "changes.judge_model")?,
            look_strict: reader::optional_bool(map, "look_strict", "changes.look_strict")?,
            idle_release: reader::optional_bool(map, "idle_release", "changes.idle_release")?,
            metrics: reader::optional_bool(map, "metrics", "changes.metrics")?,
            most_usd: reader::optional_dollars(map, "most_usd", "changes.most_usd")?,
            shipped_skills: reader::optional_bool(map, "shipped_skills", "changes.shipped_skills")?,
        })
    }
}
