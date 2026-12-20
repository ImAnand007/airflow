import FreefallSetup
import SwiftUI

package struct ProgressSummary {
    package var fraction: Double
    package var title: String
    package var size: String
    package var remaining: String
    package var strip: String
    var action: Strings.Label?

    package init(fraction: Double, title: String, size: String, remaining: String) {
        self.fraction = fraction
        self.title = title
        self.size = size
        self.remaining = remaining
        strip = [title, remaining].filter { !$0.isEmpty }.joined(separator: " · ")
        action = fraction < 1 ? .pause : nil
    }

    /// A summary whose strip and action are given, for the offline plates.
    package init(fraction: Double, strip: String, action: Strings.Label?) {
        self.fraction = fraction
        title = ""
        size = ""
        remaining = ""
        self.strip = strip
        self.action = action
    }

    @MainActor init(_ guide: Guide) {
        let setup = guide.setup
        let strings = guide.strings
        let download = guide.status.downloads.values.sorted { $0.name < $1.name }.first
        let done = download.map { Double($0.done) } ?? Double(setup.bytesDone)
        let total = download.map { Double($0.total) } ?? Double(setup.total)
        fraction = total > 0 ? done / total : setup.allDone ? 1 : 0
        let percent = "\(Int(fraction * 100)) %"
        size = strings.text(.progress(String(Int(done / 1e6)), String(Int(total / 1e6))))
        remaining = setup.secondsLeft.map { strings.text(.remaining("\(Int(ceil($0 / 60))) min")) } ?? ""

        if let failure = setup.failure {
            title = strings.text(.problem(failure))
            strip = title
            action = .retry
        } else if setup.allDone {
            title = strings.text(guide.failure ?? .installed)
            strip = guide.failure.map(strings.text) ?? strings.copy(.verified)
        } else if setup.paused {
            title = strings.copy(.paused) + " · " + percent
            strip = title
            action = .resume
        } else {
            title = (download?.name ?? strings.copy(.downloading)) + " · " + percent
            strip = strings.copy(.fetching) + " · " + percent
            if !remaining.isEmpty { strip += " · " + remaining }
            action = .pause
        }
    }
}

extension Guide {
    func transfer() {
        if setup.failure != nil { setup.retry() } else if setup.paused { setup.resume() } else { setup.pause() }
    }
}

struct Meter: View {
    let fraction: Double
    @Environment(\.colorScheme) private var scheme
    @Environment(\.accessibilityReduceMotion) private var reduced

    var body: some View {
        GeometryReader { proxy in
            Capsule().fill(Palette(scheme).shade.opacity(Design.Alpha.track)).overlay(alignment: .leading) {
                Capsule().fill(
                    LinearGradient(colors: [Design.progress, Design.orange], startPoint: .leading, endPoint: .trailing)
                )
                .frame(width: proxy.size.width * fraction)
            }
        }.frame(height: Design.progressHeight).animation(reduced ? nil : Design.progressCurve, value: fraction)
    }
}

struct Strip: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme

    var body: some View {
        let progress = guide.progress
        HStack(spacing: Design.Space.section) {
            Text(progress.strip).frame(minWidth: Design.progressWidth, alignment: .leading).foregroundStyle(
                Palette(scheme).muted)
            Meter(fraction: progress.fraction)
            Button(guide.strings.text(progress.action ?? .pause), action: guide.transfer)
                .figtree(Design.TypeSize.caption, .medium).padding(.horizontal, Design.Space.actions).frame(
                    height: Design.control
                )
                .foregroundStyle(Palette(scheme).copy).opacity(progress.action == nil ? 0 : 1)
                .disabled(progress.action == nil)
        }.figtree(Design.TypeSize.caption).padding(.leading, Design.Space.strip).padding(
            .trailing, Design.Space.welcome
        ).frame(height: Design.strip)
    }
}
