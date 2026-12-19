import Foundation
import FreefallProtocol
@testable import FreefallUI
import Testing

@Suite struct ModelPickerTests {
    @Test func recommendationsSortByReasonWithoutDuplicatingModels() {
        let models = Account.key.menuModels
        let recommended = models.filter { !$0.recommendation.isEmpty }
        let reordered = Array(recommended.reversed()) + models.filter { $0.recommendation.isEmpty }
        let menu = ModelMenu(models: reordered, role: .general)

        #expect(menu.recommended.map(\.recommendation) == ["fast", "balanced", "precise"])
        #expect(Set(menu.recommended.map(\.id)).isDisjoint(with: Set(menu.others.map(\.id))))
        #expect(menu.recommended.count + menu.others.count == Set(reordered.map(\.id)).count)
    }

    @Test func otherModelsAreGroupedByName() {
        let models = Account.key.menuModels
        let menu = ModelMenu(models: models, role: .general)
        let recommendedIDs = Set(menu.recommended.map(\.id))

        let remaining = models.filter { !recommendedIDs.contains($0.id) }
        let names = remaining.map(\.name).sorted { $0.localizedStandardCompare($1) == .orderedAscending }
        #expect(menu.others.map(\.name) == names)
    }

    @Test func duplicateModelsAppearOnlyOnce() {
        let models = Account.key.menuModels
        let menu = ModelMenu(models: models + models, role: .general)
        let ids = (menu.recommended + menu.others).map(\.id)

        #expect(ids.count == Set(ids).count)
        #expect(Set(ids) == Set(models.map(\.id)))
    }

    @Test func visualRoleHidesTextOnlyModels() {
        let models = Account.key.menuModels
        let menu = ModelMenu(models: models, role: .visionOnly)
        let visible = menu.recommended + menu.others
        let visionIDs = Set(models.filter(\.vision).map(\.id))

        #expect(visible.allSatisfy { $0.vision })
        #expect(Set(visible.map(\.id)) == visionIDs)
    }

    @Test func rowTitleShowsRecommendationReasonAndTextOnlyMarker() throws {
        let models = Account.key.menuModels
        let menu = ModelMenu(models: models, role: .general)
        let strings = Strings(language: "en")
        let textOnly = try #require(models.first { !$0.vision })
        let recommended = try #require(menu.recommended.first)
        let reason = try #require(ModelRecommendation(rawValue: recommended.recommendation))

        #expect(menu.title(for: textOnly, strings: strings, marksTextOnly: true)
            .contains(strings.intelligence(.textOnly)))
        #expect(!menu.title(for: textOnly, strings: strings, marksTextOnly: false)
            .contains(strings.intelligence(.textOnly)))
        #expect(menu.title(for: recommended, strings: strings, marksTextOnly: true)
            .contains(strings.intelligence(reason.label)))
    }

    @Test func selectedModelLookupReturnsExactID() throws {
        let menu = ModelMenu(models: Account.key.menuModels, role: .general)
        let other = try #require(menu.others.first)

        #expect(menu.model(id: other.id)?.id == other.id)
        #expect(menu.model(id: "missing/model") == nil)
    }

    @Test func pickerLabelsAreLocalizedInBothLanguages() {
        let english = Strings(language: "en")
        let spanish = Strings(language: "es-AR")
        let labels: [IntelligenceLabel] = [.recommended, .otherModels, .textOnly, .modelId, .recommendedNote]

        for label in labels {
            #expect(!english.intelligence(label).isEmpty)
            #expect(!spanish.intelligence(label).isEmpty)
            #expect(english.intelligence(label) != spanish.intelligence(label))
        }

        #expect(english.intelligence(.recommendedNote).contains("plan"))
        #expect(spanish.intelligence(.recommendedNote).contains("plan"))
    }
}
