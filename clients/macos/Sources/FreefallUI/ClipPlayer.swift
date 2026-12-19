import AVFoundation
import AppKit

@MainActor package protocol ClipPlayer: AnyObject {
    /// A view that shows the clip and is sized by its parent.
    var surface: NSView { get }
    func play(_ url: URL)
    func stop()
}

@MainActor package final class LoopPlayer: ClipPlayer {
    private let playerView = PlayerView()
    private var queue: AVQueuePlayer?
    private var looper: AVPlayerLooper?

    package init() {}

    package var surface: NSView { playerView }

    package func play(_ url: URL) {
        stop()

        let queue = AVQueuePlayer()
        queue.isMuted = true
        looper = AVPlayerLooper(player: queue, templateItem: AVPlayerItem(url: url))
        playerView.playerLayer.player = queue
        self.queue = queue
        queue.play()
    }

    package func stop() {
        queue?.pause()
        looper?.disableLooping()
        looper = nil
        queue = nil
        playerView.playerLayer.player = nil
    }
}

@MainActor package final class ClipPlayback {
    let player: any ClipPlayer
    package private(set) var playing: URL?

    package init(player: any ClipPlayer) {
        self.player = player
    }

    /// Show one clip, ignore a repeat, and stop when there is nothing to show.
    package func show(_ url: URL?) {
        guard let url else {
            stop()
            return
        }
        guard playing != url else { return }

        player.play(url)
        playing = url
    }

    /// Release the clip when its step leaves the screen.
    package func stop() {
        guard playing != nil else { return }

        player.stop()
        playing = nil
    }
}

private final class PlayerView: NSView {
    let playerLayer = AVPlayerLayer()

    override init(frame frameRect: NSRect) {
        super.init(frame: frameRect)
        wantsLayer = true
    }

    @available(*, unavailable) required init?(coder: NSCoder) { fatalError("not used") }

    override func makeBackingLayer() -> CALayer {
        playerLayer.videoGravity = .resize
        return playerLayer
    }
}
