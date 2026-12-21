use serde::Serialize;
use serde_json::Value;

use crate::error::WireError;
use crate::reader;

/// Local account availability.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Accounts {
    pub claude: bool,
    pub chatgpt: bool,
    pub key: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub vendors: Option<Vec<Vendor>>,
}

/// One planner vendor the core reports.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Vendor {
    pub name: String,
    pub key_env: Option<String>,
    pub local: bool,
    pub usable: bool,
}

impl Accounts {
    pub(crate) fn parse(value: &Value, path: &'static str) -> Result<Self, WireError> {
        let map = reader::object(value, path)?;
        let vendors = match map.get("vendors") {
            None => None,
            Some(value) => Some(parse_vendors(value)?),
        };

        Ok(Accounts {
            claude: reader::required_bool(map, "claude", "accounts.claude")?,
            chatgpt: reader::required_bool(map, "chatgpt", "accounts.chatgpt")?,
            key: reader::required_bool(map, "key", "accounts.key")?,
            vendors,
        })
    }
}

impl Vendor {
    fn parse(value: &Value, path: &'static str) -> Result<Self, WireError> {
        let map = reader::object(value, path)?;

        Ok(Vendor {
            name: reader::required_string(map, "name", "vendor.name")?,
            key_env: reader::required_nullable_string(map, "key_env", "vendor.key_env")?,
            local: reader::required_bool(map, "local", "vendor.local")?,
            usable: reader::required_bool(map, "usable", "vendor.usable")?,
        })
    }
}

fn parse_vendors(value: &Value) -> Result<Vec<Vendor>, WireError> {
    reader::array(value, "accounts.vendors")?
        .iter()
        .map(|entry| Vendor::parse(entry, "accounts.vendors"))
        .collect()
}
