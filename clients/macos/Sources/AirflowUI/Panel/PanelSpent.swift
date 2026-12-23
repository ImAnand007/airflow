import AirflowProtocol

private enum Words {
    static let unknown = Phrase("cost unknown", "costo sin datos")
    static let atLeast = Phrase("at least", "al menos")
    static let lessThan = Phrase("less than", "menos de")
}

private let smallestAmountInDollars = 0.01

extension Strings {
    /// The cloud model that solved a command and what it cost, as far as the core knows.
    func spent(_ spent: Spent) -> String {
        guard let cost = cost(of: spent) else { return ModelCatalog.shared.name(ofModel: spent.model) }

        return ModelCatalog.shared.name(ofModel: spent.model) + " · " + cost
    }

    private func cost(of spent: Spent) -> String? {
        let isUnknown = spent.costUnknown == true
        guard let dollars = spent.costUsd else { return isUnknown ? self(Words.unknown) : nil }

        if isUnknown { return self(Words.atLeast) + " " + Amounts.money(dollars, self) }
        if dollars > 0 && dollars < smallestAmountInDollars {
            return self(Words.lessThan) + " " + Amounts.money(smallestAmountInDollars, self)
        }
        return Amounts.money(dollars, self)
    }
}
