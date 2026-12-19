import Foundation

public enum SetupIssue: Error, Sendable, Equatable {
    case manifest, offline, network, hash, size, unpack, storage
    case http(Int), space(Int64)
}

public enum Source: Equatable, Sendable {
    case development, invalid, folder(URL)
    case payload(URL, release: String)

    /// Explicit overrides take precedence; invalid addresses must not bypass setup.
    public init(environment: [String: String], bundled: String?) {
        self.init(environment: environment, bundled: bundled, bundledPayload: false, resources: nil, release: nil)
    }

    /// A bundled payload is fixed to its resource folder and ignores every override.
    public init(environment: [String: String], bundled: String?, bundledPayload: Bool,
                resources: URL?, release: String?) {
        if bundledPayload {
            let hasRelease = release?.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty == false
            guard let resources, resources.isFileURL, hasRelease, let release else {
                self = .invalid
                return
            }
            let folder = resources.appending(path: "Payload")
            var isDirectory: ObjCBool = false
            guard FileManager.default.fileExists(atPath: folder.path, isDirectory: &isDirectory),
                  isDirectory.boolValue else {
                self = .invalid
                return
            }
            self = .payload(folder, release: release)
            return
        }
        guard let address = environment["FREEFALL_SETUP_URL"] ?? bundled else {
            self = .development
            return
        }
        guard let url = URL(string: address), let host = url.host, !host.isEmpty,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              url.scheme == "https" || (url.scheme == "http" && ["localhost", "127.0.0.1", "[::1]"].contains(host))
        else {
            self = .invalid
            return
        }
        self = .folder(url)
    }
}

public struct Manifest: Codable, Sendable {
    public struct Item: Codable, Sendable {
        public enum Kind: String, Codable, Sendable { case archive, file }
        public let id: String
        public let kind: Kind
        public let url: String
        public let sha256: String
        public let bytes: Int64
        public let unpackTo: String
        public let required: Bool
        public let title: [String: String]

        enum CodingKeys: String, CodingKey {
            case id, kind, url, sha256, bytes, required, title, unpackTo = "unpack_to"
        }

        fileprivate var valid: Bool {
            !id.isEmpty && bytes >= 0 && sha256.count == 64 && sha256.allSatisfy(\.isHexDigit) &&
            ["es", "en"].allSatisfy { title[$0]?.isEmpty == false } &&
            (Self.relative(url) || Self.absolute(url) != nil) && Self.relative(unpackTo) &&
            (unpackTo.hasPrefix("models/") || (Self.engine.contains(unpackTo) && kind == .archive && required))
        }

        /// The interpreter with its packages, and the project's own code: two archives, side by side.
        private static let engine: Set<String> = ["runtime", "core"]

        /// An address of its own (a model kept in another release), over HTTPS and nothing else.
        static func absolute(_ address: String) -> URL? {
            guard let url = URL(string: address), url.scheme == "https", let host = url.host, !host.isEmpty,
                  url.user == nil, url.password == nil, url.query == nil, url.fragment == nil
            else { return nil }
            return url
        }

        /// Where the item is fetched from: its own address, or its place beside the manifest.
        func source(beside folder: URL) -> URL {
            Self.absolute(url) ?? folder.appending(path: url)
        }

        private static func relative(_ path: String) -> Bool {
            path.split(separator: "/", omittingEmptySubsequences: false).allSatisfy { component in
                !component.isEmpty && component != "." && component != ".." && component.allSatisfy {
                    $0.isASCII && ($0.isLetter || $0.isNumber || "-_.+@".contains($0))
                }
            }
        }
    }

    public let version: Int
    public let release: String
    public let items: [Item]

    /// Validate the whole release before using any destination.
    public init(from decoder: Decoder) throws {
        let fields = try decoder.container(keyedBy: CodingKeys.self)
        version = try fields.decode(Int.self, forKey: .version)
        guard version == 1 else { throw SetupIssue.manifest }

        release = try fields.decode(String.self, forKey: .release)
        items = try fields.decode([Item].self, forKey: .items)
        guard !release.isEmpty, !items.isEmpty, Set(items.map(\.id)).count == items.count else {
            throw SetupIssue.manifest
        }
        var total: Int64 = 0
        var paths = Set<String>()
        for item in items {
            let path = item.unpackTo.lowercased()
            guard item.valid, item.bytes <= Int64.max - total, paths.insert(path).inserted,
                  !paths.contains(where: { $0.hasPrefix(path + "/") || path.hasPrefix($0 + "/") }) else {
                throw SetupIssue.manifest
            }
            total += item.bytes
        }
    }
}
