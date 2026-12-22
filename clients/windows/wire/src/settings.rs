use serde::Serialize;
use serde_json::Value;

use crate::enums::{Activation, AgentMode, CloudPolicy, Conversation};
use crate::error::WireError;
use crate::reader;

/// Full preferences reported by the core. Optional fields are absent when the core that
/// sent them did not know them; a client applies the shipped default for each.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Settings {
    pub language: String,
    pub activation: Activation,
    pub hold_key: String,
    pub cloud: CloudPolicy,
    pub account: String,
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
    #[serde(skip_serializing_if = "Option::is_none")]
    pub private_apps: Option<Vec<String>>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub private_sites: Option<Vec<String>>,
}

impl Settings {
    pub(crate) fn parse(value: &Value, path: &'static str) -> Result<Self, WireError> {
        let map = reader::object(value, path)?;

        Ok(Settings {
            language: reader::required_string(map, "language", "settings.language")?,
            activation: reader::required_enum(
                map,
                "activation",
                "settings.activation",
                Activation::from_wire,
            )?,
            hold_key: reader::required_string(map, "hold_key", "settings.hold_key")?,
            cloud: reader::required_enum(map, "cloud", "settings.cloud", CloudPolicy::from_wire)?,
            account: reader::required_account(map, "account", "settings.account")?,
            background: reader::optional_bool(map, "background", "settings.background")?,
            show_targets: reader::optional_bool(map, "show_targets", "settings.show_targets")?,
            look: reader::optional_bool(map, "look", "settings.look")?,
            browser_commands: reader::optional_bool(
                map,
                "browser_commands",
                "settings.browser_commands",
            )?,
            mode: reader::optional_enum(map, "mode", "settings.mode", AgentMode::from_wire)?,
            speak_replies: reader::optional_bool(map, "speak_replies", "settings.speak_replies")?,
            conversation: reader::optional_enum(
                map,
                "conversation",
                "settings.conversation",
                Conversation::from_wire,
            )?,
            look_always: reader::optional_bool(map, "look_always", "settings.look_always")?,
            judge: reader::optional_bool(map, "judge", "settings.judge")?,
            judge_model: reader::optional_single_line(map, "judge_model", "settings.judge_model")?,
            look_strict: reader::optional_bool(map, "look_strict", "settings.look_strict")?,
            idle_release: reader::optional_bool(map, "idle_release", "settings.idle_release")?,
            metrics: reader::optional_bool(map, "metrics", "settings.metrics")?,
            most_usd: reader::optional_dollars(map, "most_usd", "settings.most_usd")?,
            shipped_skills: reader::optional_bool(
                map,
                "shipped_skills",
                "settings.shipped_skills",
            )?,
            private_apps: reader::optional_strings(map, "private_apps", "settings.private_apps")?,
            private_sites: reader::optional_strings(
                map,
                "private_sites",
                "settings.private_sites",
            )?,
        })
    }
}
