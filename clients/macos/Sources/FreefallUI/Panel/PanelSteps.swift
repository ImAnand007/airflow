import FreefallCore
import SwiftUI

/// One numbered line of the plan the panel shows while it works or guides.
struct PanelStep: Identifiable {
    enum Kind { case done, current, pending }

    let id: Int
    let kind: Kind
    let number: Int
    let text: String
}

/// The request and the numbered steps the panel shows while it works or guides.
struct PanelStepsCard: View {
    let guide: Guide

    var body: some View {
        PanelCard {
            if let transcript = guide.status.transcript {
                Text(verbatim: "«\(transcript.displayText)»").figtree(PanelDesign.quoteSize, .medium)
                    .lineHeight(PanelDesign.quoteLineHeight, size: PanelDesign.quoteSize)
                    .fixedSize(horizontal: false, vertical: true)
            }
            ForEach(steps) { step in
                PanelStepRow(step: step)
            }
        }
    }

    private var steps: [PanelStep] {
        let known = guide.status.steps
        var rows: [PanelStep] = []
        for (index, step) in known.enumerated() {
            let kind: PanelStep.Kind = step.succeeded ? .done : (index == known.count - 1 ? .current : .pending)
            rows.append(PanelStep(id: rows.count, kind: kind, number: step.step ?? index + 1,
                                  text: step.description ?? step.line))
        }
        if let last = known.last, !last.succeeded, let current = last.step, let total = last.of, current < total {
            for number in (current + 1)...total {
                rows.append(PanelStep(id: rows.count, kind: .pending, number: number, text: ""))
            }
        }
        return rows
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
                Text(verbatim: step.text)
                    .figtree(PanelDesign.stepSize, step.kind == .current ? .semibold : .regular)
                    .foregroundStyle(ink)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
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
