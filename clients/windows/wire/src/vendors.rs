use crate::limits::MAX_ACCOUNT_LENGTH;

/// Every planner vendor, as `(vendor name, account name)`, in data/providers.yaml order.
pub const VENDORS: &[(&str, &str)] = &[
    ("openrouter", "key"),
    ("gemini", "gemini"),
    ("vercel", "vercel"),
    ("openai", "openai"),
    ("anthropic", "anthropic"),
    ("deepseek", "deepseek"),
    ("groq", "groq"),
    ("xai", "xai"),
    ("mistral", "mistral"),
    ("together", "together"),
    ("fireworks", "fireworks"),
    ("cerebras", "cerebras"),
    ("nvidia", "nvidia"),
    ("huggingface", "huggingface"),
    ("local", "local"),
    ("ollama", "ollama"),
    ("lmstudio", "lmstudio"),
    ("vllm", "vllm"),
    ("compatible", "compatible"),
];

const ACCOUNT_SPECIALS: &[&str] = &["auto", "none"];

const PROGRAM_ACCOUNTS: &[&str] = &["claude", "chatgpt"];

/// Whether an account value is one this core accepts: a special, a program, a vendor
/// name, or a `vendor:model` spec whose vendor is known and whose model is well formed.
pub fn is_account(value: &str) -> bool {
    if ACCOUNT_SPECIALS.contains(&value) || PROGRAM_ACCOUNTS.contains(&value) {
        return true;
    }

    let trimmed = value.trim();

    if trimmed.is_empty() || trimmed.chars().count() > MAX_ACCOUNT_LENGTH {
        return false;
    }

    let (vendor, model) = split_spec(trimmed);

    if !is_vendor_name(&vendor) || !is_known_vendor(&vendor) {
        return false;
    }

    match model {
        None => true,
        Some(model) => is_model_name(model),
    }
}

fn split_spec(text: &str) -> (String, Option<&str>) {
    match text.split_once(':') {
        Some((vendor, model)) => (vendor.to_ascii_lowercase(), Some(model)),
        None => (text.to_ascii_lowercase(), None),
    }
}

fn is_known_vendor(vendor: &str) -> bool {
    VENDORS
        .iter()
        .any(|(name, account)| *name == vendor || *account == vendor)
}

fn is_vendor_name(text: &str) -> bool {
    let mut characters = text.chars();

    match characters.next() {
        Some(first) if first.is_ascii_lowercase() || first.is_ascii_digit() => {}
        _ => return false,
    }

    characters.all(|character| {
        character.is_ascii_lowercase()
            || character.is_ascii_digit()
            || character == '_'
            || character == '-'
    })
}

fn is_model_name(text: &str) -> bool {
    let mut characters = text.chars();

    match characters.next() {
        Some(first) if first.is_ascii_alphanumeric() => {}
        _ => return false,
    }

    characters.all(|character| {
        character.is_ascii_alphanumeric() || matches!(character, '.' | '_' | ':' | '/' | '-')
    })
}
