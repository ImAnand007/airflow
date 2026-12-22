import Foundation

enum CodexStatusParser {
    static func parse(_ result: CommandResult) -> ConnectionState {
        let streams = [result.standardOutput, result.standardError]
        let lines = streams.flatMap { String(decoding: $0, as: UTF8.self).split(whereSeparator: \.isNewline) }
        let statuses = Set(lines.compactMap { classify(String($0)) })
        guard statuses.count == 1, let state = statuses.first else { return .failed }
        return result.exitCode == 0 || (result.exitCode == 1 && state == .signedOut) ? state : .failed
    }

    private static func classify(_ line: String) -> ConnectionState? {
        let text = line.replacingOccurrences(of: #"\x1B\[[0-9;]*m"#, with: "", options: .regularExpression)
            .trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        switch text {
        case "logged in using chatgpt", "logged in with chatgpt":
            return .connected
        case "not logged in", "logged out", "signed out", "no login":
            return .signedOut
        default:
            guard text.hasPrefix("logged in ") else { return nil }
            return ["api key", "api_key", "apikey"].contains(where: text.contains) ? .signedOut : .unverified
        }
    }
}
