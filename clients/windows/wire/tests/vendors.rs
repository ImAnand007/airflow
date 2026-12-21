use std::path::PathBuf;

use freefall_wire::VENDORS;

fn declared_vendors(text: &str) -> Vec<(String, String)> {
    let mut rows: Vec<(String, String)> = Vec::new();
    let mut inside = false;

    for line in text.lines() {
        if line == "providers:" {
            inside = true;
            continue;
        }

        if !inside || line.is_empty() || line.starts_with('#') {
            continue;
        }

        if !line.starts_with(' ') {
            break;
        }

        if line.starts_with("    ") {
            if let Some(rest) = line.trim().strip_prefix("account:")
                && let Some(last) = rows.last_mut()
            {
                last.1 = rest.trim().to_string();
            }

            continue;
        }

        if line.ends_with(':') {
            let name = line.trim().trim_end_matches(':').to_string();

            rows.push((name.clone(), name));
        }
    }

    rows
}

#[test]
fn the_vendor_table_matches_the_declared_registry() {
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../data/providers.yaml");
    let text = std::fs::read_to_string(path).expect("data/providers.yaml is readable");
    let declared = declared_vendors(&text);

    assert!(!declared.is_empty());
    assert_eq!(
        VENDORS.len(),
        declared.len(),
        "every declared vendor is known"
    );

    let known: Vec<&str> = VENDORS.iter().map(|(name, _)| *name).collect();
    let expected: Vec<&str> = declared.iter().map(|(name, _)| name.as_str()).collect();

    assert_eq!(known, expected);

    for (name, account) in &declared {
        let found = VENDORS
            .iter()
            .find(|(known, _)| known == name)
            .expect("a known vendor");

        assert_eq!(*account, found.1, "{name} keeps its account name");
    }
}
