import AppKit
import AirflowCore
import AirflowProtocol
import AirflowUI
import SwiftUI

@MainActor
final class ScreenLayer {
    private var canvases: [NSValue: MarkCanvas] = [:]
    private var captions: NSPanel?
    private var hosting: NSHostingView<Caption>?
    private var refresh: Task<Void, Never>?
    private var cursorSettings = CursorMotionSettings.standard
    private let meter = SpeechMeter()
    private var listening: ListeningFrame?
    /// Opens the page where a model is connected.
    var connect: (() -> Void)?

    var coreDirectory: URL? {
        didSet {
            cursorSettings = coreDirectory.map { CursorMotionSettings.read(fromCoreDirectory: $0) } ?? .standard
        }
    }

    func display(_ status: CoreStatus, strings: Strings, session: CoreSession) {
        refresh?.cancel()
        let layer = LayerModel(status)
        renderAnnotations(layer)
        renderBubble(status, layer: layer, strings: strings, session: session)
        guard let deadline = layer.nextRefresh else {
            refresh = nil
            return
        }
        refresh = Task { [weak self] in
            do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
            guard !Task.isCancelled else { return }
            self?.display(status, strings: strings, session: session)
        }
    }

    private func renderAnnotations(_ layer: LayerModel) {
        guard !layer.marks.isEmpty || !layer.notes.isEmpty || !canvases.isEmpty else { return }

        let screens = NSScreen.screens
        let main = NSScreen.main ?? screens.first
        let annotations = Annotation.collect(layer, screens: screens, main: main)
        let cursor = agentCursorTarget(in: layer, screens: screens.map(\.frame))
        let reduceMotion = cursor != nil && NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
        let groups = Dictionary(grouping: annotations) { NSValue(rect: $0.visible) }
        for area in Array(canvases.keys) where groups[area] == nil {
            canvases.removeValue(forKey: area)?.dismiss()
        }
        for (area, marks) in groups {
            let canvas = canvases[area] ?? MarkCanvas(panel: panel(), visible: area.rectValue)
            let cursorHere = cursor.flatMap { point in
                screens.contains { $0.frame.contains(point) && $0.visibleFrame == area.rectValue } ? point : nil
            }
            canvas.display(marks, cursor: cursorHere, reduceMotion: reduceMotion, cursorSettings: cursorSettings)
            canvases[area] = canvas
        }
    }

    private func renderBubble(_ status: CoreStatus, layer: LayerModel, strings: Strings, session: CoreSession) {
        guard let message = Message.live(status, strings: strings), let screen = NSScreen.main else {
            listening = nil
            captions?.orderOut(nil)
            captions = nil
            hosting = nil
            return
        }

        meter.level = layer.level
        if case .listening(let words) = message {
            let frame = ListeningFrame(words: words, screen: screen.frame, visible: screen.visibleFrame)
            guard frame != listening else { return }
            listening = frame
        } else {
            listening = nil
        }

        let request = status.pending
        var bubble = Bubble(message, strings: strings) { accept in
            guard let request else { return }
            Task { await session.answer(confirmation: request.id, accept: accept) }
        }
        bubble.meter = meter
        bubble.looked = status.looked
        let layout = AnswerLayout(visible: screen.visibleFrame, bottom: screen.frame.minY + Design.bottom)
        if case .answer = message {
            let id = status.answerID
            bubble.answerLayout = layout
            bubble.dismiss = { Task { await session.dismissAnswer(id: id) } }
        }
        if case .failure = message, status.error?.needsModel == true { bubble.connect = connect }
        let caption = Caption(bubble: bubble, answerID: status.answerID)
        let window = captions ?? panel()
        if let hosting {
            hosting.rootView = caption
        } else {
            hosting = NSHostingView(rootView: caption)
            window.contentView = hosting
        }
        guard let size = hosting?.fittingSize else { return }
        window.ignoresMouseEvents = layer.question == nil && bubble.dismiss == nil && bubble.connect == nil
        let frame = CGRect(x: screen.frame.midX - size.width / 2, y: layout.bottom - AnswerLayout.inset,
                           width: size.width, height: size.height)
        if window.frame != frame { window.setFrame(frame, display: false) }
        if !window.isVisible { window.orderFrontRegardless() }
        captions = window
    }

    private func panel() -> NSPanel {
        let panel = PassivePanel(contentRect: .zero, styleMask: [.borderless, .nonactivatingPanel],
                                 backing: .buffered, defer: true)
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.level = .statusBar
        panel.hidesOnDeactivate = false
        panel.ignoresMouseEvents = true
        panel.isOpaque = false
        panel.hasShadow = false
        panel.backgroundColor = .clear
        return panel
    }
}

private struct ListeningFrame: Equatable {
    let words: String
    let screen: CGRect
    let visible: CGRect
}

private struct Caption: View {
    let bubble: Bubble
    let answerID: UInt64

    var body: some View {
        bubble.id(answerID).frame(maxWidth: 600).padding(AnswerLayout.inset)
    }
}

private final class PassivePanel: NSPanel {
    override var canBecomeKey: Bool { false }
    override var canBecomeMain: Bool { false }
}
