use serde::Serialize;

macro_rules! wire_enum {
    ($name:ident { $($variant:ident = $text:literal),+ $(,)? }) => {
        #[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
        #[serde(rename_all = "lowercase")]
        pub enum $name {
            $($variant),+
        }

        impl $name {
            /// The exact text this value has on the wire.
            pub fn as_str(self) -> &'static str {
                match self {
                    $(Self::$variant => $text),+
                }
            }

            /// Reads the wire text back into a value, or none when it is unknown.
            pub fn from_wire(text: &str) -> Option<Self> {
                match text {
                    $($text => Some(Self::$variant),)+
                    _ => None,
                }
            }
        }
    };
}

wire_enum!(CoreState {
    Loading = "loading",
    Idle = "idle",
    Listening = "listening",
    Thinking = "thinking",
    Acting = "acting",
    Stopped = "stopped",
});

wire_enum!(Risk {
    Send = "send",
    Delete = "delete",
    Pay = "pay",
    Credentials = "credentials",
    Terminal = "terminal",
    Install = "install",
    Model = "model",
    Board = "board",
});

wire_enum!(CloseReason {
    Answered = "answered",
    Timeout = "timeout",
    Cancelled = "cancelled",
});

wire_enum!(PermissionState {
    Granted = "granted",
    Denied = "denied",
    Unknown = "unknown",
});

wire_enum!(Activation {
    Hold = "hold",
    Wake = "wake",
    Always = "always",
});

wire_enum!(CloudPolicy {
    Auto = "auto",
    Off = "off",
});

wire_enum!(AgentMode {
    Act = "act",
    Guide = "guide",
});

wire_enum!(Conversation {
    Off = "off",
    Gemini = "gemini",
    Openai = "openai",
});

wire_enum!(PrivacyKind {
    App = "app",
    Site = "site",
});

wire_enum!(MarkShape {
    Circle = "circle",
    Box = "box",
    Underline = "underline",
    Highlight = "highlight",
    Arrow = "arrow",
    Text = "text",
});
