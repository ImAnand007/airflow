import Foundation
import SwiftUI

/// Measurements of the usage page, as the design draws them.
enum UsageMetrics {
    static let pageGap: CGFloat = 14
    static let tileGap: CGFloat = 10
    static let tileRadius: CGFloat = 13
    static let tileFill = 0.62
    static let tileBorder = 0.08
    static let tilePadding = EdgeInsets(top: 13, leading: 15, bottom: 13, trailing: 15)
    static let tileLabel: CGFloat = 12.5
    static let tileValue: CGFloat = 24
    static let tileValueTop: CGFloat = 4
    static let tileCaption: CGFloat = 12
    static let tileCaptionTop: CGFloat = 2
    static let barWidth: CGFloat = 220
    static let barHeight: CGFloat = 8
    static let barRadius: CGFloat = 4
    static let barTrack = 0.08
    static let barGap: CGFloat = 10
    static let shareWidth: CGFloat = 38
    static let shareSize: CGFloat = 13
    static let actionsGap: CGFloat = 8
    static let metricsSize: CGFloat = 13
    static let localBar = Design.color(0x8C8279)
    static let segmentHeight: CGFloat = 32
    static let segmentInset: CGFloat = 12
    static let segmentRadius: CGFloat = 8
    static let segmentSize: CGFloat = 13
    static let segmentedPadding: CGFloat = 3
    static let segmentedRadius: CGFloat = 11
    static let segmentedFill = 0.07
}

/// The copy of the usage page that the shared labels do not hold.
enum UsageText {
    static let firstAction = Phrase("First action", "Primera acción")
    static let firstActionCaption = Phrase("median, by rules", "mediana, por reglas")
    static let cloudTask = Phrase("Cloud task", "Tarea con nube")
    static let cloudTaskCaption = Phrase("median, end to end", "mediana de punta a punta")
    static let spend = Phrase("API spend", "Gasto API")
    static let spendCaption = Phrase("estimated", "estimado")
    static let solved = Phrase("Who solved each request", "Quién resolvió cada pedido")

    static func period(_ period: UsagePeriod) -> Phrase {
        switch period {
        case .today: Phrase("today", "hoy")
        case .week: Phrase("in 7 days", "en 7 días")
        case .month: Phrase("in 30 days", "en 30 días")
        case .all: Phrase("in total", "en total")
        }
    }
}

/// The numbers of one period, formatted for the interface language.
struct UsageReadings {
    let summary: UsageSummary
    let spanish: Bool

    var commands: String { count(summary.commands.count) }

    var firstAction: String { seconds(summary.commands.first.median) }

    var cloudTask: String { seconds(cloud?.duration.median) }

    var spend: String { money(summary.charges.sum) }

    func share(_ route: UsageRoute) -> (value: String, fraction: Double) {
        guard total > 0 else { return (Self.dash, 0) }
        let fraction = Double(summary.count(route)) / Double(total)
        return (percent(fraction), fraction)
    }

    private static let dash = "–"

    private var locale: Locale { Locale(identifier: spanish ? "es_AR" : "en_US") }

    private var total: Int { UsageRoute.allCases.reduce(0) { $0 + summary.count($1) } }

    private var cloud: UsageTotals? {
        summary.groups[UsageSource(kind: .command, provider: UsageRoute.cloud.rawValue, model: "")]
    }

    private func count(_ value: Int) -> String {
        value == 0 ? Self.dash : value.formatted(.number.locale(locale))
    }

    private func seconds(_ milliseconds: Double?) -> String {
        guard let milliseconds else { return Self.dash }
        return (milliseconds / 1_000).formatted(.number.precision(.fractionLength(0...2)).locale(locale)) + " s"
    }

    private func percent(_ fraction: Double) -> String {
        (fraction * 100).rounded().formatted(.number.precision(.fractionLength(0)).locale(locale)) + " %"
    }

    private func money(_ amount: Double?) -> String {
        guard let amount else { return Self.dash }
        return amount.formatted(.currency(code: "USD").precision(.fractionLength(2...4)).locale(locale))
    }
}
