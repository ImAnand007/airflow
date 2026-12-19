import Foundation

enum ClaudeStatusParser {
    private static let subscriptionMethods: Set<String> = [
        "claude.ai", "oauth", "oauth_token", "subscription",
    ]

    static func parse(_ result: CommandResult) -> ConnectionState {
        let data = result.standardOutput.isEmpty ? result.standardError : result.standardOutput

        guard let raw = try? JSONSerialization.jsonObject(with: data),
              let object = raw as? [String: Any] else {
            let text = String(data: data, encoding: .utf8)?.lowercased() ?? ""
            return text.contains("not logged in") ? .signedOut : .failed
        }

        guard let isLoggedIn = object["loggedIn"] as? Bool else { return .failed }
        if !isLoggedIn { return .signedOut }
        guard result.exitCode == 0 else { return .failed }

        let method = (object["authMethod"] as? String ?? "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()

        if subscriptionMethods.contains(method) {
            if let expiry = object["loginExpiresAt"] as? String {
                let precise = Date.ISO8601FormatStyle(includingFractionalSeconds: true)
                guard let date = (try? precise.parse(expiry)) ?? (try? Date(expiry, strategy: .iso8601)) else {
                    return .unverified
                }
                if date <= Date.now { return .signedOut }
            }
            return .connected
        }
        if method.contains("api") || method.contains("key") { return .signedOut }

        return .unverified
    }
}
