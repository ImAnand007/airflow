import Foundation

final class SystemRouterTransport: RouterHTTPTransport, @unchecked Sendable {
    private let session: URLSession

    init() {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.urlCache = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        let delegate = RouterNoRedirectDelegate()
        session = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
    }

    func send(_ request: URLRequest) async throws -> RouterHTTPResponse {
        let (body, response) = try await session.data(for: request)

        guard let httpResponse = response as? HTTPURLResponse else {
            throw RouterAuthorizationError.invalidKey
        }

        return RouterHTTPResponse(statusCode: httpResponse.statusCode, body: body)
    }
}

private final class RouterNoRedirectDelegate: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(
        _ session: URLSession,
        task: URLSessionTask,
        willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest,
        completionHandler: @escaping @Sendable (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}
