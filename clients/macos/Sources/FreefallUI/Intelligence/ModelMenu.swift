import Foundation
import FreefallProtocol

/// Which models a list of choices may offer.
enum ModelRole: Equatable, Sendable {
    case general
    case visionOnly
}

enum ModelRecommendation: String, CaseIterable, Sendable {
    case fast
    case balanced
    case precise

    var label: IntelligenceLabel {
        switch self {
        case .fast: .fast
        case .balanced: .balanced
        case .precise: .precise
        }
    }
}

/// The models of one account, recommended first and the rest by name.
struct ModelMenu: Equatable, Sendable {
    let recommended: [PlannerModel]
    let others: [PlannerModel]

    init(models: [PlannerModel], role: ModelRole) {
        var seen = Set<String>()
        let visible = models.filter { model in
            (role != .visionOnly || model.vision) && seen.insert(model.id).inserted
        }
        recommended = ModelRecommendation.allCases.compactMap { reason in
            visible.first { $0.recommendation == reason.rawValue }
        }
        let recommendedIDs = Set(recommended.map(\.id))
        others = visible.filter { !recommendedIDs.contains($0.id) }
            .sorted { $0.name.localizedStandardCompare($1.name) == .orderedAscending }
    }

    func model(id: String) -> PlannerModel? {
        recommended.first { $0.id == id } ?? others.first { $0.id == id }
    }

    func title(for model: PlannerModel, strings: Strings, marksTextOnly: Bool) -> String {
        var parts = [model.name]

        if let recommendation = ModelRecommendation(rawValue: model.recommendation) {
            parts.append(strings.intelligence(recommendation.label))
        }

        if marksTextOnly && !model.vision {
            parts.append(strings.intelligence(.textOnly))
        }

        return parts.joined(separator: " · ")
    }
}
