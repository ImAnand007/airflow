import Foundation
import FreefallProtocol

/// A direct executable invocation, without a shell.
public struct Launch: Sendable, Equatable {
    /// Program path.
    public let executable: URL
    /// Working directory.
    public let directory: URL
    /// Unquoted argument vector.
    public let arguments: [String]

    /// Defaults to the Python server module.
    public init(executable: URL, directory: URL, arguments: [String] = ["-m", "runtime.server"]) {
        self.executable = executable
        self.directory = directory
        self.arguments = arguments
    }
}

/// Prefers a complete installation to a checkout.
public enum CoreLocator {
    /// Neither candidate has a runnable interpreter and server.
    public enum LookupError: Error {
        /// Install the runtime or supply both environment variables.
        case missingRuntime
    }

    /// Finds the first usable launch in the given environment.
    public static func locate(environment: [String: String], home: URL,
                              usable: (Launch) -> Bool = installed) throws -> Launch {
#if FREEFALL_DEVELOPMENT
        return try locateDevelopment(environment: environment, usable: usable)
#else
        return try locateProduction(environment: environment, home: home, usable: usable)
#endif
    }

    /// Production lookup: installed runtimes first, then environment overrides.
    package static func locateProduction(environment: [String: String], home: URL,
                                         usable: (Launch) -> Bool = installed) throws -> Launch {
        // Remove legacy paths and environment aliases once the Python installer has migrated.
        let roots = [support(home), home.appending(path: "Library/Application Support/che")]
        for root in roots {
            let runtime = root.appending(path: "runtime")
            if let installed = candidates(runtime).first(where: usable) { return installed }
        }

        let environment = normalized(environment)
        guard let python = environment["FREEFALL_CORE_PYTHON"],
              let root = environment["FREEFALL_CORE_DIR"] else {
            throw LookupError.missingRuntime
        }

        return try checkout(python: python, root: root, usable: usable)
    }

    /// Development lookup: both explicit Freefall variables and no installed fallback.
    package static func locateDevelopment(environment: [String: String],
                                          usable: (Launch) -> Bool = installed) throws -> Launch {
        guard let python = environment["FREEFALL_CORE_PYTHON"],
              let root = environment["FREEFALL_CORE_DIR"] else {
            throw LookupError.missingRuntime
        }

        return try checkout(python: python, root: root, usable: usable)
    }

    private static func checkout(python: String, root: String,
                                 usable: (Launch) -> Bool) throws -> Launch {
        guard isAbsolute(python), isAbsolute(root) else {
            throw LookupError.missingRuntime
        }

        let launch = Launch(executable: URL(filePath: python), directory: URL(filePath: root))
        guard usable(launch) else {
            throw LookupError.missingRuntime
        }

        return launch
    }

    private static func isAbsolute(_ path: String) -> Bool {
        path.hasPrefix("/") && !path.contains("\0")
    }

    /// Location for new installations and preferences.
    public static func support(_ home: URL) -> URL {
        home.appending(path: "Library/Application Support/Freefall")
    }

    /// Prefer explicit Freefall overrides, including empty ones.
    public static func normalized(_ environment: [String: String]) -> [String: String] {
        var variables = environment
        for name in ["CORE_DIR", "CORE_PYTHON", "SETUP_URL", "ME"] {
            variables["FREEFALL_" + name] = environment["FREEFALL_" + name] ?? environment["CHE_" + name]
        }
        return variables
    }

    /// The user's own data: the Freefall file, or the one an earlier install left when it is the only one.
    public static func profile(_ home: URL) -> URL {
        let current = support(home).appending(path: "me.yaml")
        let earlier = home.appending(path: "Library/Application Support/che/me.yaml")
        let files = FileManager.default
        return !files.fileExists(atPath: current.path) && files.fileExists(atPath: earlier.path) ? earlier : current
    }

    /// The notes the planner follows in one app, or the file an earlier install left when it is the only one.
    public static func notes(_ home: URL) -> URL {
        let current = support(home).appending(path: "app-notes.json")
        let earlier = home.appending(path: "Library/Application Support/che/app-notes.json")
        let files = FileManager.default
        return !files.fileExists(atPath: current.path) && files.fileExists(atPath: earlier.path) ? earlier : current
    }

    /// Direct both generations of the child to the same local profile during migration.
    package static func childEnvironment(_ environment: [String: String], home: URL,
                                         isBundledPayload: Bool = false) -> [String: String] {
        var variables = normalized(environment)
        variables["FREEFALL_REQUIRE_ACCOUNT_CHOICE"] = "1"
        variables["PATH"] = ToolPaths.directories(environment: environment, home: home).joined(separator: ":")
        for name in VendorRegistry.keyNames + [
            "OPENAI_BASE_URL", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
            "CLAUDE_CODE_OAUTH_TOKEN", "CODEX_API_KEY",
        ] {
            variables.removeValue(forKey: name)
        }
        for prefix in ["FREEFALL_", "CHE_"] {
            for name in ["BRAIN", "PLANNER", "MODEL", "BASE_URL", "ESCALATION_MODEL", "LOOK_MODEL",
                         "TRACE", "SETTINGS"] {
                variables.removeValue(forKey: prefix + name)
            }
            for name in ["CLOUD", "LOOK", "ROUTING", "LATENCY_ROUTING", "LOG", "LESSONS"] {
                let variable = prefix + name
                if !isExplicitlyOff(variables[variable]) {
                    variables.removeValue(forKey: variable)
                }
            }
        }
        if isBundledPayload {
            for name in ["FREEFALL_MODELS_OFFLINE", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE",
                         "HF_HUB_DISABLE_TELEMETRY"] {
                variables[name] = "1"
            }
        }
        let profile = variables["FREEFALL_ME"] ?? profile(home).path
        variables["FREEFALL_ME"] = profile
        variables["CHE_ME"] = profile
        return variables
    }

    private static func isExplicitlyOff(_ value: String?) -> Bool {
        guard let value else { return false }

        let lowered = value.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return ["0", "false", "no", "off", "default"].contains(lowered)
    }

    private static func candidates(_ runtime: URL) -> [Launch] {
        // A release keeps the project's code beside the interpreter, in `core`, so an update replaces
        // a megabyte and not the packages.
        let core = runtime.deletingLastPathComponent().appending(path: "core")
        let directories = [core, runtime.appending(path: "freefall"), runtime, runtime.appending(path: "che")]
        return directories.flatMap { directory in
            ["bin/python3", "python/bin/python3", "venv/bin/python"].map { path in
                Launch(executable: runtime.appending(path: path), directory: directory)
            }
        }
    }

    /// Checks the interpreter and Python module without launching either.
    public static func installed(_ launch: Launch) -> Bool {
        let files = FileManager()
        let module = launch.directory.appending(path: "runtime/server")
        return files.isExecutableFile(atPath: launch.executable.path) &&
            [module.appendingPathExtension("py"), module.appending(path: "__main__.py")]
                .contains { files.isReadableFile(atPath: $0.path) }
    }
}
