import SwiftUI

struct UsageModel: View {
    let strings: Strings
    let source: UsageSource
    let totals: UsageTotals
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        DisclosureGroup {
            VStack(spacing: Design.Space.group) {
                Divider()
                HStack {
                    timings(.total, totals.duration)
                    if source.kind == .model { timings(.firstToken, totals.first) }
                }
                if source.kind == .model { tokens }
                HStack {
                    pair(.errors, totals.errors.formatted())
                    pair(.cancelled, totals.cancelled.formatted())
                    if source.kind == .speech {
                        pair(.minutes, totals.seconds.sum.map {
                            ($0 / 60).formatted(.number.precision(.fractionLength(0...2)))
                        } ?? strings.usage(.unknown))
                    } else {
                        pair(.images, totals.images.formatted())
                    }
                }
                if source.billed {
                    pair(source.provider == "openrouter" ? .cost : .apiCost,
                         strings.amount(totals.cost, of: totals.count))
                }
            }
            .padding(.top, Design.Space.actions)
        } label: {
            label
        }
        .padding(Design.Space.group)
        .background(palette.paper.opacity(Design.Alpha.button), in: RoundedRectangle(cornerRadius: Design.cardRadius))
    }

    private var label: some View {
        HStack {
            VStack(alignment: .leading, spacing: Design.Space.caption) {
                Text(verbatim: source.model).figtree(Design.TypeSize.body, .semibold).lineLimit(1)
                Text(strings.provider(source) + (source.subscription ? " · " + strings.usage(.subscription) : ""))
                    .figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            }
            Spacer()
            pair(.calls, totals.count.formatted()).fixedSize()
            pair(.median, strings.duration(totals.duration.median)).fixedSize().padding(.leading, Design.Space.section)
        }
    }

    private var tokens: some View {
        HStack {
            pair(.input, strings.tokens(totals.input, of: totals.count))
            pair(.output, strings.tokens(totals.output, of: totals.count))
            pair(.cached, strings.tokens(totals.cached, of: totals.count))
            pair(.reasoning, strings.tokens(totals.reasoning, of: totals.count))
        }
    }

    private func timings(_ label: UsageLabel, _ latency: UsageLatency) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            Text(strings.usage(label)).figtree(Design.TypeSize.row, .semibold)
            HStack {
                pair(.median, strings.duration(latency.median))
                pair(.p95, strings.duration(latency.p95))
            }
        }
    }

    private func pair(_ title: UsageLabel, _ reading: String) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.caption) {
            Text(strings.usage(title)).figtree(Design.TypeSize.caption).foregroundStyle(palette.muted)
            Text(reading).figtree(Design.TypeSize.row, .medium).monospacedDigit()
        }
        .frame(maxWidth: .infinity, alignment: .leading).accessibilityElement(children: .combine)
    }
}
