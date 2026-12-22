import AppKit

@MainActor
protocol DesktopClickMonitoring: AnyObject {
    func start(_ dismiss: @escaping @MainActor () -> Void)
    func stop()
}

@MainActor
final class DesktopClicks: DesktopClickMonitoring {
    private var token: Any?

    func start(_ dismiss: @escaping @MainActor () -> Void) {
        let clicks: NSEvent.EventTypeMask = [.leftMouseDown, .rightMouseDown, .otherMouseDown]
        token = NSEvent.addGlobalMonitorForEvents(matching: clicks) { _ in
            MainActor.assumeIsolated { dismiss() }
        }
    }

    func stop() {
        if let token { NSEvent.removeMonitor(token) }
        token = nil
    }
}

@MainActor
final class PopoverDismissal {
    private let clicks: any DesktopClickMonitoring
    private var close: (() -> Void)?

    init(clicks: any DesktopClickMonitoring = DesktopClicks()) {
        self.clicks = clicks
    }

    func begin(close: @escaping () -> Void) {
        end()
        self.close = close
        clicks.start { [weak self] in self?.dismiss() }
    }

    func dismiss() {
        let action = close
        end()
        action?()
    }

    func end() {
        guard close != nil else { return }
        clicks.stop()
        close = nil
    }
}
