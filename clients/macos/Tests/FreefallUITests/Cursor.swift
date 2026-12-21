import CoreGraphics
import FreefallCore
import FreefallProtocol
@testable import FreefallUI
import Foundation
import Testing

private let screens = [CGRect(x: 0, y: 0, width: 1280, height: 800)]
private let acting = #""type":"state","value":"thinking""#
private let firstRing = #""type":"overlay","op":"ring","frame":[100,100,80,30],"label":"one","ms":1200"#
private let secondRing = #""type":"overlay","op":"ring","frame":[300,200,100,40],"label":"two","ms":1200"#

private func message(_ record: String) throws -> CoreMessage {
    let line = Data("{\"v\":1,\(record)}".utf8)
    return try #require(try CoreMessage.decode(line: line))
}

private func snapshot(_ records: [String], at now: ContinuousClock.Instant = .now) throws -> CoreStatus {
    var status = CoreStatus()
    for record in records {
        status.apply(try message(record), at: now)
    }
    return status
}

@Test func theAgentCursorTargetsTheNewestRingOnItsScreen() throws {
    let now = ContinuousClock.now
    let status = try snapshot([acting, firstRing, secondRing], at: now)
    let target = try #require(agentCursorTarget(in: LayerModel(status, at: now), screens: screens))

    #expect(target == CGPoint(x: 350, y: 580))
}

@Test func aStoppedOrIdleCoreDistinguishesCancelledAndCompletedGlides() throws {
    let now = ContinuousClock.now
    let stopped = try snapshot([acting, firstRing, #""type":"state","value":"stopped""#], at: now)
    let idle = try snapshot([acting, firstRing, #""type":"state","value":"idle""#], at: now)
    let lateRing = try snapshot([acting, #""type":"state","value":"idle""#, firstRing], at: now)

    #expect(agentCursorTarget(in: LayerModel(stopped, at: now), screens: screens) == nil)
    #expect(agentCursorTarget(in: LayerModel(idle, at: now), screens: screens) != nil)
    #expect(agentCursorTarget(in: LayerModel(lateRing, at: now), screens: screens) != nil)
    #expect(agentCursorTarget(in: LayerModel(stopped, at: now + .milliseconds(1200)), screens: screens) == nil)
}

@Test func clearingOrExpiringTheRingCancelsTheAgentCursor() throws {
    let now = ContinuousClock.now
    var status = try snapshot([acting, firstRing], at: now)
    let early = LayerModel(status, at: now)
    let expired = LayerModel(status, at: now + .milliseconds(1200))

    #expect(agentCursorTarget(in: early, screens: screens) != nil)
    #expect(agentCursorTarget(in: expired, screens: screens) == nil)

    status.apply(.overlay(.clear), at: now)
    #expect(agentCursorTarget(in: LayerModel(status, at: now), screens: screens) == nil)
}

@Test func disabledTargetsHideTheAgentCursor() throws {
    let now = ContinuousClock.now
    let settings = #""type":"settings","settings":{"language":"en","activation":"hold","# +
        #""hold_key":"right_option","cloud":"auto","account":"key","show_targets":false}"#
    let status = try snapshot([settings, acting, firstRing], at: now)

    #expect(agentCursorTarget(in: LayerModel(status, at: now), screens: screens) == nil)
}

@Test func aRingFromThePreviousCommandDoesNotReappearOnTheNextCommand() throws {
    let now = ContinuousClock.now
    var status = CoreStatus()
    status.apply(try message(acting), at: now)
    status.apply(try message(firstRing), at: now)
    status.apply(try message(#""type":"state","value":"stopped""#), at: now + .milliseconds(100))
    #expect(agentCursorTarget(in: LayerModel(status, at: now + .milliseconds(100)), screens: screens) == nil)

    status.apply(try message(acting), at: now + .milliseconds(200))
    #expect(agentCursorTarget(in: LayerModel(status, at: now + .milliseconds(200)), screens: screens) == nil)

    status.apply(try message(secondRing), at: now + .milliseconds(300))
    let target = try #require(agentCursorTarget(in: LayerModel(status, at: now + .milliseconds(300)),
                                                screens: screens))
    #expect(target == CGPoint(x: 350, y: 580))
}

@Test func retargetingGlidesFromTheCurrentPointUnlessMotionIsReduced() {
    let current = CGPoint(x: 10, y: 20)
    let target = CGPoint(x: 100, y: 200)
    let motion = CursorMotion.retarget(current: current, to: target, reduceMotion: false)

    #expect(motion == CursorMotion(from: current, to: target, duration: 0.18))
    #expect(CursorMotion.retarget(current: current, to: target, reduceMotion: true) == nil)
    #expect(CursorMotion.retarget(current: target, to: target, reduceMotion: false) == nil)
    #expect(CursorMotion.retarget(current: nil, to: target, reduceMotion: false) == nil)
}

@Test func retargetingHonorsThePointerMotionSettings() {
    let current = CGPoint(x: 10, y: 20)
    let target = CGPoint(x: 100, y: 200)
    let shorter = CursorMotionSettings(isAnimated: true, duration: 0.05)
    let disabled = CursorMotionSettings(isAnimated: false, duration: 0.05)

    #expect(CursorMotion.retarget(current: current, to: target, reduceMotion: false, settings: shorter)
            == CursorMotion(from: current, to: target, duration: 0.05))
    #expect(CursorMotion.retarget(current: current, to: target, reduceMotion: false, settings: disabled) == nil)
}

@Test func pointerMotionSettingsParseThePointerBlockOfTheFastConfig() {
    let yaml = """
    # pointer configuration
    pointer: # motion settings
      animate: false # off
      ms: 40
    marks:
      draw_ms: 6000
    """

    #expect(CursorMotionSettings.parse(yaml) == CursorMotionSettings(isAnimated: false, duration: 0.04))
    #expect(CursorMotionSettings.parse("other:\n  animate: false\n") == .standard)
}

@Test func pointerMotionSettingsReadFromTheCoreDirectory() throws {
    let directory = FileManager.default.temporaryDirectory.appending(path: "cursor-\(UUID().uuidString)")
    defer { try? FileManager.default.removeItem(at: directory) }
    try FileManager.default.createDirectory(at: directory.appending(path: "data"), withIntermediateDirectories: true)
    try "pointer:\n  animate: true\n  ms: 50\n".write(
        to: directory.appending(path: "data/fast.yaml"), atomically: true, encoding: .utf8)

    #expect(CursorMotionSettings.read(fromCoreDirectory: directory)
            == CursorMotionSettings(isAnimated: true, duration: 0.05))
    #expect(CursorMotionSettings.read(fromCoreDirectory: directory.appending(path: "missing")) == .standard)
}
