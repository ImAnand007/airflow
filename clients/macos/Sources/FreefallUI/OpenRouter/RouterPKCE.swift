import CryptoKit
import Foundation

protocol RouterRandomSource {
    func makeBytes(count: Int) throws -> Data
}

struct SystemRouterRandom: RouterRandomSource {
    func makeBytes(count: Int) throws -> Data {
        var bytes = [UInt8](repeating: 0, count: count)
        let status = SecRandomCopyBytes(kSecRandomDefault, bytes.count, &bytes)

        guard status == errSecSuccess else {
            throw RouterAuthorizationError.secureRandomFailed
        }

        return Data(bytes)
    }
}

struct RouterPKCE: Equatable, Sendable {
    let verifier: String
    let challenge: String

    static func generate(random: any RouterRandomSource) throws -> RouterPKCE {
        let verifier = RouterBase64URL.encode(try random.makeBytes(count: RouterConstants.randomByteCount))

        return RouterPKCE(verifier: verifier, challenge: challenge(for: verifier))
    }

    static func challenge(for verifier: String) -> String {
        let digest = SHA256.hash(data: Data(verifier.utf8))

        return RouterBase64URL.encode(Data(digest))
    }

    static func state(random: any RouterRandomSource) throws -> String {
        let bytes = try random.makeBytes(count: RouterConstants.randomByteCount)

        return RouterBase64URL.encode(bytes)
    }
}

enum RouterBase64URL {
    static func encode(_ data: Data) -> String {
        data.base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }
}
