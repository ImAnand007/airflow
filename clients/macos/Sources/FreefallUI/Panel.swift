import FreefallCore
import FreefallProtocol
import SwiftUI

package enum PanelState: Equatable {
    case resting, working, downloading

    package init(_ status: CoreStatus, downloading: Bool) {
        if status.working || status.pending != nil {
            self = .working
        } else if downloading || !status.downloads.isEmpty {
            self = .downloading
        } else {
            self = .resting
        }
    }
}

/// One of the six states the design draws for the panel.
enum PanelPhase: Equatable {
    case resting, working, guiding, conversing, warning, downloading

    @MainActor init(_ guide: Guide) {
        let status = guide.status
        let isWorking = status.working || status.pending != nil
        let isDownloading = !guide.setup.allDone || !status.downloads.isEmpty || guide.progress.action != nil
        if isDownloading && !isWorking {
            self = .downloading
        } else if guide.isConversing {
            self = .conversing
        } else if isWorking {
            let shouldGuide = guide.mode == .guide || (status.isGuiding && !status.steps.isEmpty)
            self = shouldGuide ? .guiding : .working
        } else if guide.warning != nil {
            self = .warning
        } else {
            self = .resting
        }
    }

    /// Whether the header holds the switch that starts and stops listening.
    var offersToggle: Bool { [.resting, .warning, .downloading].contains(self) }
}

/// The menu bar panel: what opens when the person presses the cloud.
package struct Panel: View {
    let guide: Guide

    package init(_ guide: Guide) { self.guide = guide }

    package var body: some View {
        let phase = PanelPhase(guide)

        return VStack(alignment: .leading, spacing: PanelDesign.gap) {
            PanelPermissions(guide: guide)
            PanelHeader(subtitle: PanelLines(guide: guide).subtitle(for: phase), toggle: toggle(for: phase))
            content(for: phase)
            PanelFooter(strings: guide.strings, settings: { guide.showSettings?() },
                        setup: { guide.showTour?() }, quit: { guide.quit?() })
        }
        .padding(PanelDesign.padding)
        .frame(width: PanelDesign.width)
        .glass(PanelDesign.radius)
    }

    @ViewBuilder private func content(for phase: PanelPhase) -> some View {
        switch phase {
        case .resting: PanelResting(guide: guide)
        case .working: PanelWorking(guide: guide)
        case .guiding: PanelGuiding(guide: guide)
        case .conversing: PanelConversing(guide: guide)
        case .warning: PanelWarning(guide: guide)
        case .downloading: PanelDownloading(guide: guide)
        }
    }

    private func toggle(for phase: PanelPhase) -> PanelToggle? {
        guard phase.offersToggle else { return nil }
        let status = guide.status
        guard status.isReady && !guide.visible else { return nil }
        let on = status.state != .stopped
        return PanelToggle(on: on, label: guide.strings.text(on ? .stop : .start)) { guide.toggle() }
    }
}
