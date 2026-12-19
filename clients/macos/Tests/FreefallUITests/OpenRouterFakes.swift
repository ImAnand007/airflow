import Foundation
@testable import FreefallUI

final class OpenRouterFakeRandom: RouterRandomSource {
    private var outputs: [Data]
    private(set) var requestedCounts: [Int] = []

    init(outputs: [Data]) {
        self.outputs = outputs
    }

    func makeBytes(count: Int) throws -> Data {
        requestedCounts.append(count)

        guard !outputs.isEmpty else {
            throw RouterAuthorizationError.secureRandomFailed
        }

        return outputs.removeFirst()
    }
}

struct OpenRouterFailingRandom: RouterRandomSource {
    func makeBytes(count: Int) throws -> Data {
        throw RouterAuthorizationError.secureRandomFailed
    }
}

@MainActor
final class OpenRouterFakeSession: RouterWebAuthenticationSession {
    var handler: (URL, String) throws -> URL
    private(set) var urls: [URL] = []
    private(set) var schemes: [String] = []

    init(handler: @escaping (URL, String) throws -> URL) {
        self.handler = handler
    }

    func authenticate(url: URL, callbackScheme: String) async throws -> URL {
        urls.append(url)
        schemes.append(callbackScheme)

        return try handler(url, callbackScheme)
    }
}

actor OpenRouterFakeTransport: RouterHTTPTransport {
    private let result: Result<RouterHTTPResponse, Error>
    private(set) var requests: [URLRequest] = []

    init(response: Result<RouterHTTPResponse, Error>) {
        result = response
    }

    init(statusCode: Int, body: Data) {
        result = .success(RouterHTTPResponse(statusCode: statusCode, body: body))
    }

    func send(_ request: URLRequest) async throws -> RouterHTTPResponse {
        requests.append(request)

        return try result.get()
    }
}

func openRouterQueryItem(_ url: URL, named name: String) -> String? {
    let components = URLComponents(url: url, resolvingAgainstBaseURL: false)

    return components?.queryItems?.first { $0.name == name }?.value
}

func openRouterCallbackURL(from authorizationURL: URL) throws -> URL {
    guard let address = openRouterQueryItem(authorizationURL, named: "callback_url"),
          let callbackURL = URL(string: address) else {
        throw RouterAuthorizationError.invalidCallback
    }

    return callbackURL
}

func openRouterCallbackURL(_ callbackURL: URL, code: String) throws -> URL {
    var components = URLComponents(url: callbackURL, resolvingAgainstBaseURL: false)
    components?.queryItems = [URLQueryItem(name: "code", value: code)]

    guard let url = components?.url else {
        throw RouterAuthorizationError.invalidCallback
    }

    return url
}
