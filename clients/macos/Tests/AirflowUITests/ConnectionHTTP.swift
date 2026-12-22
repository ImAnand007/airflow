import Foundation
import os

struct ConnectionHTTPResponse: Sendable {
    var status = 200
    var headers: [String: String] = [:]
    var body = Data()
}

final class ConnectionHTTPStub: URLProtocol, @unchecked Sendable {
    struct Server {
        var responses: [ConnectionHTTPResponse] = []
        var requests: [URLRequest] = []
    }

    static let server = OSAllocatedUnfairLock(initialState: Server())

    static var requests: [URLRequest] { server.withLock { $0.requests } }

    static func serve(_ responses: ConnectionHTTPResponse...) -> URLSession {
        server.withLock { $0 = Server(responses: responses) }
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [ConnectionHTTPStub.self]

        return URLSession(configuration: configuration)
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}

    override func startLoading() {
        let reply = Self.server.withLock { server -> ConnectionHTTPResponse in
            server.requests.append(request)
            return server.responses.isEmpty ? ConnectionHTTPResponse(status: 404) : server.responses.removeFirst()
        }

        if reply.status == 0 {
            client?.urlProtocol(self, didFailWithError: URLError(.cannotConnectToHost))
            return
        }

        guard let url = request.url,
              let response = HTTPURLResponse(
                url: url,
                statusCode: reply.status,
                httpVersion: nil,
                headerFields: reply.headers
              ) else {
            client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse))
            return
        }

        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: reply.body)
        client?.urlProtocolDidFinishLoading(self)
    }
}
