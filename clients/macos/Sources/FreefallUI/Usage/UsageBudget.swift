import SwiftUI

struct UsageBudget: Sendable {
    let limit: Double
    let threshold: Double
    var spent = 0.0
    var pending = false
    var incomplete = false

    var fraction: Double { spent / limit }
    var warned: Bool { fraction >= threshold || incomplete }
    var remaining: Double { max(0, limit - spent) }
}

struct BudgetNotice: View {
    let strings: Strings
    var database: any UsageStorage = UsageDatabase()
    @State private var budget: UsageBudget?
    @State private var failed = false
    @Environment(\.snapshot) private var snapshot
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.detail) {
            if let budget {
                report(budget)
            } else if failed {
                Text(strings.usage(.failed)).foregroundStyle(palette.failure)
            }
        }
        .task {
            guard !snapshot else { return }
            do {
                budget = try await database.budget()
                failed = false
            } catch {
                failed = true
                budget = nil
            }
        }
    }

    private func report(_ spending: UsageBudget) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            HStack {
                Text(strings.usage(.monthly)).figtree(Design.TypeSize.row, .semibold)
                Spacer()
                Text(currency(spending.spent) + " / " + currency(spending.limit)).monospacedDigit()
            }
            ProgressView(value: min(1, spending.fraction)).tint(spending.warned ? palette.failure : Design.accent)
            if spending.incomplete {
                Text(strings.intelligence(.incomplete)).foregroundStyle(palette.failure)
            } else if spending.pending {
                Text(strings.usage(.pending)).foregroundStyle(palette.muted)
            } else {
                status(spending)
            }
        }
        .figtree(Design.TypeSize.caption).padding(Design.Space.group)
        .background(palette.shade.opacity(Design.Alpha.recessed), in: RoundedRectangle(cornerRadius: Design.cardRadius))
    }

    private func status(_ spending: UsageBudget) -> some View {
        HStack {
            if spending.remaining == 0 {
                Text(strings.intelligence(.exhausted)).foregroundStyle(palette.failure)
            } else if spending.warned {
                Label(strings.usage(.warning), systemImage: "exclamationmark.triangle").foregroundStyle(palette.failure)
            } else {
                Text(strings.intelligence(.budget) + " · " + spending.fraction.formatted(.percent.precision(.fractionLength(0))))
            }
            Spacer()
            Text(strings.usage(.remaining) + " · " + currency(spending.remaining))
        }.foregroundStyle(palette.muted)
    }

    private func currency(_ amount: Double) -> String {
        amount.formatted(.currency(code: "USD").precision(.fractionLength(2...6)))
    }
}
