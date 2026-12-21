import Testing
@testable import FreefallUI

@Suite @MainActor struct AccountSelectGroups {
    private typealias Select = AccountSelect<String>

    @Test func aFirstOptionWithoutASectionOpensAGroup() {
        let groups = Select.grouped([Select.Option(value: "a", title: "A")])

        #expect(groups.count == 1)
        #expect(groups[0].title == nil)
        #expect(groups[0].options.map(\.value) == ["a"])
    }

    @Test func consecutiveOptionsOfOneSectionShareAGroup() {
        let groups = Select.grouped([
            Select.Option(value: "a", title: "A"),
            Select.Option(value: "b", title: "B"),
            Select.Option(value: "c", title: "C", section: "Fast"),
            Select.Option(value: "d", title: "D", section: "Fast"),
            Select.Option(value: "e", title: "E")
        ])

        #expect(groups.map(\.title) == [nil, "Fast", nil])
        #expect(groups.map { $0.options.map(\.value) } == [["a", "b"], ["c", "d"], ["e"]])
    }

    @Test func noOptionsMakeNoGroups() {
        #expect(Select.grouped([]).isEmpty)
    }
}
