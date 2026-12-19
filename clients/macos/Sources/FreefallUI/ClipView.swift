import AVFoundation
import AppKit
import SwiftUI

struct ClipSurface: NSViewRepresentable {
    let view: NSView

    func makeNSView(context: Context) -> NSView { view }
    func updateNSView(_ nsView: NSView, context: Context) {}
}

struct ClipLayer: View {
    let url: URL
    @State private var playback: ClipPlayback?

    var body: some View {
        Group {
            if let playback {
                ClipSurface(view: playback.player.surface)
            } else {
                Color.clear
            }
        }
        .task { await start() }
        .onDisappear { stop() }
    }

    private func start() async {
        let asset = AVURLAsset(url: url)
        let playable = (try? await asset.load(.isPlayable)) ?? false
        guard playable else {
            onboardingClipLog.notice(
                "onboarding clip \(url.lastPathComponent, privacy: .public) cannot be played; live stage")
            return
        }

        let playback = ClipPlayback(player: LoopPlayer())
        playback.show(url)
        self.playback = playback
    }

    private func stop() {
        playback?.stop()
        playback = nil
    }
}

struct ClipFrame: View {
    let url: URL

    var body: some View {
        if let image = NSImage(contentsOf: url) {
            Image(nsImage: image).resizable()
        } else {
            Color.clear
        }
    }
}
