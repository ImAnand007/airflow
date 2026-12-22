use serde::Serialize;
use serde_json::{Map, Value};

use crate::error::WireError;
use crate::reader;

/// The file learned skills are written to or taken from.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct SharedFile {
    pub path: String,
}

/// How many skills were learned in one app.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct LearnedApp {
    pub name: String,
    pub skills: i64,
}

/// What was learned, how many skills came with the app apart from it, and how much an export or an import moved.
#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Learned {
    pub file: String,
    pub apps: Vec<LearnedApp>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shipped: Option<i64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub shared: Option<i64>,
}

impl SharedFile {
    pub(crate) fn parse(map: &Map<String, Value>) -> Result<Self, WireError> {
        Ok(SharedFile {
            path: reader::required_string(map, "path", "learned.path")?,
        })
    }
}

impl LearnedApp {
    fn parse(value: &Value) -> Result<Self, WireError> {
        let map = reader::object(value, "learned.apps")?;

        Ok(LearnedApp {
            name: reader::required_string(map, "name", "learned.apps.name")?,
            skills: reader::required_nonnegative(map, "skills", "learned.apps.skills")?,
        })
    }
}

impl Learned {
    pub(crate) fn parse(map: &Map<String, Value>) -> Result<Self, WireError> {
        let apps = reader::array(reader::field(map, "apps", "learned.apps")?, "learned.apps")?
            .iter()
            .map(LearnedApp::parse)
            .collect::<Result<_, _>>()?;
        Ok(Learned {
            file: reader::required_string(map, "file", "learned.file")?,
            apps,
            shipped: count(map, "shipped", "learned.shipped")?,
            shared: count(map, "shared", "learned.shared")?,
        })
    }
}

fn count(
    map: &Map<String, Value>,
    name: &str,
    path: &'static str,
) -> Result<Option<i64>, WireError> {
    map.get(name)
        .map(|value| reader::nonnegative(value, path))
        .transpose()
}
