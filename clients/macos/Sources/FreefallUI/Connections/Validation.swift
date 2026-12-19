import CoreFoundation
import Foundation

package protocol KeyValidating: Sendable {
    /// Checks one key against nonbillable provider metadata without saving it.
    func validate(_ key: String, for connection: ConnectionID) async -> KeyValidationOutcome
}

package struct MetadataKeyValidator: KeyValidating, Sendable {
    private let session: URLSession
    private let timeoutInSeconds: TimeInterval

    package init(session: URLSession, timeoutInSeconds: TimeInterval = 15) {
        self.session = session
        self.timeoutInSeconds = timeoutInSeconds
    }

    package func validate(_ key: String, for connection: ConnectionID) async -> KeyValidationOutcome {
        guard let request = request(for: connection, key: key) else { return .failed }

        let data: Data
        let response: URLResponse

        do {
            (data, response) = try await session.data(for: request, delegate: RedirectRejector())
        } catch {
            return .failed
        }

        guard let http = response as? HTTPURLResponse, let url = http.url,
              url.scheme == request.url?.scheme, url.host == request.url?.host else { return .failed }

        return classify(statusCode: http.statusCode, data: data, for: connection)
    }

    private func request(for connection: ConnectionID, key: String) -> URLRequest? {
        guard let url = endpoint(for: connection) else { return nil }

        var request = URLRequest(
            url: url,
            cachePolicy: .reloadIgnoringLocalCacheData,
            timeoutInterval: timeoutInSeconds
        )
        request.httpMethod = "GET"
        request.setValue("application/json", forHTTPHeaderField: "Accept")

        for (name, value) in headers(for: connection, key: key) {
            request.setValue(value, forHTTPHeaderField: name)
        }

        return request
    }

    private func endpoint(for connection: ConnectionID) -> URL? {
        switch connection {
        case .key:
            URL(string: "https://openrouter.ai/api/v1/key")
        case .gemini:
            URL(string: "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1")
        case .vercel:
            URL(string: "https://ai-gateway.vercel.sh/v1/credits")
        case .claude, .chatgpt:
            nil
        }
    }

    private func headers(for connection: ConnectionID, key: String) -> [(name: String, value: String)] {
        switch connection {
        case .gemini:
            [("x-goog-api-key", key)]
        case .key, .vercel:
            [("Authorization", "Bearer \(key)")]
        case .claude, .chatgpt:
            []
        }
    }

    private func classify(statusCode: Int, data: Data, for connection: ConnectionID) -> KeyValidationOutcome {
        if (300..<400).contains(statusCode) { return .failed }

        switch statusCode {
        case 200..<300:
            return evaluate(data, for: connection)
        case 401, 403:
            return .invalid
        case 402, 429:
            return connection == .key ? .failed : .quota
        default:
            return .failed
        }
    }

    private func evaluate(_ data: Data, for connection: ConnectionID) -> KeyValidationOutcome {
        guard let raw = try? JSONSerialization.jsonObject(with: data),
              let object = raw as? [String: Any] else { return .failed }

        switch connection {
        case .key:
            return RouterLimits.evaluate(object)
        case .gemini:
            return evaluateGemini(object)
        case .vercel:
            return evaluateVercel(object)
        case .claude, .chatgpt:
            return .failed
        }
    }

    private func evaluateGemini(_ object: [String: Any]) -> KeyValidationOutcome {
        guard let models = object["models"] as? [[String: Any]],
              let name = models.first?["name"] as? String, !name.isEmpty else { return .failed }

        return .valid
    }

    private func evaluateVercel(_ object: [String: Any]) -> KeyValidationOutcome {
        if let error = object["error"], !(error is NSNull) { return .failed }

        let nested = object["data"] as? [String: Any]
        let balance = numericValue(object["balance"]) ?? numericValue(nested?["balance"])

        guard let balance, balance.isFinite else { return .failed }
        return balance <= 0 ? .quota : .valid
    }

    private func number(_ value: Any?) -> Double? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID() else { return nil }

        return number.doubleValue
    }

    private func numericValue(_ value: Any?) -> Double? {
        if let number = number(value) { return number }
        guard let text = value as? String else { return nil }

        return Double(text)
    }
}

private final class RedirectRejector: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest,
        completionHandler: @escaping (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
