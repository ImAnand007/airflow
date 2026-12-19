import FreefallProtocol
import SwiftUI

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

struct ModelPicker: View {
    let strings: Strings
    let title: String
    let models: [PlannerModel]
    @Binding var selection: String
    var role: ModelRole = .general
    var marksTextOnly = false
    var showsGuidance = true

    var body: some View {
        let menu = ModelMenu(models: models, role: role)

        VStack(alignment: .leading, spacing: Design.Space.compact) {
            Picker(title, selection: $selection) {
                Text(strings.intelligence(.automatic)).tag("")
                if !menu.recommended.isEmpty {
                    Section(header: Text(strings.intelligence(.recommended))) {
                        ForEach(menu.recommended) { model in
                            row(model, in: menu)
                        }
                    }
                }
                if !menu.others.isEmpty {
                    Section(header: Text(strings.intelligence(.otherModels))) {
                        ForEach(menu.others) { model in
                            row(model, in: menu)
                        }
                    }
                }
            }
            if let selected = menu.model(id: selection) {
                Text(verbatim: "\(strings.intelligence(.modelId)): \(selected.id)")
                    .figtree(Design.TypeSize.caption).foregroundStyle(.secondary)
                    .textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                    .help(selected.id)
            }
            if showsGuidance && !menu.recommended.isEmpty {
                Text(strings.intelligence(.recommendedNote))
                    .figtree(Design.TypeSize.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }.frame(maxWidth: .infinity, alignment: .leading)
    }

    private func row(_ model: PlannerModel, in menu: ModelMenu) -> some View {
        Text(verbatim: menu.title(for: model, strings: strings, marksTextOnly: marksTextOnly))
            .tag(model.id)
    }
}
