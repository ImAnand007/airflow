import SwiftUI

/// The request and the numbered steps the panel shows while it works or guides.
struct PanelStepsCard: View {
    let plan: PanelPlan

    var body: some View {
        PanelCard {
            if let transcript = plan.transcript {
                PanelQuote("«\(transcript)»")
            }
            ForEach(plan.rows) { step in
                PanelStepRow(step: step)
            }
        }
    }
}

/// One step of the plan: a green check when done, an orange number now, a grey number after.
struct PanelStepRow: View {
    let step: PanelStep
    @Environment(\.colorScheme) private var scheme
    private var palette: Palette { Palette(scheme) }

    var body: some View {
        HStack(spacing: PanelDesign.stepGap) {
            marker
            if !step.text.isEmpty {
                FlowText(step.text, size: PanelDesign.stepSize,
                         weight: step.kind == .current ? .semibold : .regular)
                    .foregroundStyle(ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }.frame(minHeight: PanelDesign.stepRowHeight)
    }

    @ViewBuilder private var marker: some View {
        switch step.kind {
        case .done:
            IconView(.check, size: PanelDesign.stepMarker, weight: PanelDesign.stepCheckWeight, color: palette.success)
        case .current:
            number(.white, Design.accent)
        case .pending:
            number(palette.muted, palette.shade.opacity(PanelDesign.stepTrack))
        }
    }

    private var ink: Color {
        switch step.kind {
        case .done: palette.success
        case .current: palette.ink
        case .pending: palette.muted
        }
    }

    private func number(_ text: Color, _ fill: Color) -> some View {
        Text(verbatim: "\(step.number)").figtree(PanelDesign.stepNumber, .semibold).foregroundStyle(text)
            .frame(width: PanelDesign.stepMarker, height: PanelDesign.stepMarker)
            .background(fill, in: Circle())
    }
}
