import Foundation
import AirflowProtocol

struct PlannerModel: Codable, Equatable, Identifiable, Sendable {
    let id: String
    let name: String
    let recommendation: String
    let vision: Bool
}

struct ModelCatalog: Decodable, Equatable, Sendable {
    private static let catalogAccounts: [Account] = [.key, .vercel, .gemini, .chatgpt, .claude]
    private let entries: [Account: [PlannerModel]]

    init(entries: [Account: [PlannerModel]] = [:]) {
        self.entries = entries
    }

    init(from decoder: Decoder) throws {
        let raw = try decoder.singleValueContainer().decode([String: [PlannerModel]].self)
        guard raw.count == Self.catalogAccounts.count else {
            throw DecodingError.dataCorrupted(
                .init(codingPath: decoder.codingPath, debugDescription: "model menu must list every provider"))
        }

        var entries = [Account: [PlannerModel]]()
        for account in Self.catalogAccounts {
            guard let models = raw[account.rawValue], !models.isEmpty,
                  Set(models.map(\.id)).count == models.count, models.allSatisfy(\.isValid) else {
                throw DecodingError.dataCorrupted(
                    .init(codingPath: decoder.codingPath, debugDescription: "invalid model menu"))
            }
            entries[account] = models
        }
        self.entries = entries
    }

    static let shared: ModelCatalog = read(from: catalogURL) ?? ModelCatalog()

    static func read(from url: URL) -> ModelCatalog? {
        guard let data = try? Data(contentsOf: url) else { return nil }

        return try? JSONDecoder().decode(Self.self, from: data)
    }

    func models(for account: Account) -> [PlannerModel] {
        entries[account] ?? []
    }

    /// The menu's name for a model id without its build number, or the id without its maker and tier.
    func name(ofModel id: String) -> String {
        let bare = id.split(separator: ":").first.map(String.init) ?? id
        let known = Self.catalogAccounts.lazy.flatMap(models(for:)).first { $0.id == bare }

        return known?.nameWithoutBuild ?? bare.split(separator: "/").last.map(String.init) ?? bare
    }

    private static var catalogURL: URL {
        if Bundle.main.bundleURL.pathExtension == "app" {
            return Bundle.main.bundleURL.appending(path: "Contents/Resources/model_menu.json")
        }

        return URL(filePath: #filePath)
            .deletingLastPathComponent()
            .appending(path: "../../../../../data/model_menu.json")
            .standardizedFileURL
    }
}

private extension PlannerModel {
    static let shortestBuildNumber = 4

    var nameWithoutBuild: String {
        let words = name.split(separator: " ")
        guard let last = words.last, last.count >= Self.shortestBuildNumber, last.allSatisfy(\.isNumber) else { return name }

        return words.dropLast().joined(separator: " ")
    }

    var isValid: Bool {
        !id.isEmpty && !name.isEmpty &&
            (recommendation.isEmpty || ModelRecommendation(rawValue: recommendation) != nil)
    }
}
