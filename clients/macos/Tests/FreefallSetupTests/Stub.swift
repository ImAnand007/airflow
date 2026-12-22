import CryptoKit
import Foundation
import os

struct Response: Sendable {
    var status = 200
    var headers: [String: String] = [:]
    var body = Data()
    var secondsBeforeBody: TimeInterval = 0
}

final class Stub: URLProtocol, @unchecked Sendable {
    struct Server {
        var responses: [Response] = []
        var requests: [URLRequest] = []
    }

    static let server = OSAllocatedUnfairLock(initialState: Server())
    static var requests: [URLRequest] { server.withLock { $0.requests } }

    static func serve(_ responses: Response...) -> URLSessionConfiguration {
        server.withLock { $0 = Server(responses: responses) }
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [Stub.self]
        return configuration
    }

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func stopLoading() {}

    override func startLoading() {
        let reply = Self.server.withLock { server in
            server.requests.append(request)
            return server.responses.isEmpty ? Response(status: 404) : server.responses.removeFirst()
        }
        if reply.status == 0 {
            client?.urlProtocol(self, didFailWithError: URLError(.notConnectedToInternet))
            return
        }
        let response = HTTPURLResponse(url: request.url!, statusCode: reply.status,
                                       httpVersion: nil, headerFields: reply.headers)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        if reply.secondsBeforeBody > 0 { Thread.sleep(forTimeInterval: reply.secondsBeforeBody) }
        client?.urlProtocol(self, didLoad: reply.body)
        client?.urlProtocolDidFinishLoading(self)
    }
}

func entry(_ name: String, body: Data, required: Bool = true) -> String {
    let digest = SHA256.hash(data: body).map { String(format: "%02x", $0) }.joined()
    let kind = name == "runtime" ? "archive" : "file"
    return """
    {"id":"\(name)","kind":"\(kind)","url":"\(name).bin","bytes":\(body.count),"sha256":"\(digest)",
    "unpack_to":"\(name)","required":\(required),"title":{"en":"Test","es":"Prueba"}}
    """
}

func manifest(_ entries: String..., version: Int = 1) -> Data {
    Data("""
    {"version":\(version),"release":"0.2.0","items":[\(entries.joined(separator: ","))]}
    """.utf8)
}
