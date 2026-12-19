import Testing
@testable import Freefall

@MainActor private final class FakeDesktopClicks: DesktopClickMonitoring {
    var click: (() -> Void)?
    var stops = 0

    func start(_ dismiss: @escaping @MainActor () -> Void) { click = dismiss }
    func stop() {
        stops += 1
        click = nil
    }
}

@MainActor @Test func desktopClickClosesMenuOnceAndReleasesMonitor() {
    let clicks = FakeDesktopClicks()
    let menu = PopoverDismissal(clicks: clicks)
    var closes = 0
    menu.begin { closes += 1 }
    clicks.click?()
    menu.dismiss()
    #expect(closes == 1)
    #expect(clicks.click == nil)
    #expect(clicks.stops == 1)

    menu.begin { closes += 1 }
    menu.end()
    clicks.click?()
    #expect(closes == 1)
    #expect(clicks.stops == 2)
}
