import AppKit
import Foundation
import FreefallUI
import Testing

private let clipSteps = [OnboardingClip.hold: 1, .act: 2, .stop: 4]

@Test func everyClipKnowsItsStep() {
    for (clip, step) in clipSteps {
        #expect(clip.step == step)
        #expect(OnboardingClip.forStep(step) == clip)
    }
    #expect(OnboardingClip.forStep(0) == nil)
    #expect(OnboardingClip.forStep(3) == nil)
    #expect(OnboardingClip.forStep(5) == nil)
}

@Test func clipsFollowTheLanguageAndFallBackToEnglish() throws {
    let directory = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: directory) }
    try Data().write(to: directory.appending(path: "hold.es.mp4"))
    try Data().write(to: directory.appending(path: "hold.en.mp4"))
    let library = ClipLibrary(directory: directory)

    #expect(library.video(for: .hold, spanish: true)?.lastPathComponent == "hold.es.mp4")
    #expect(library.video(for: .hold, spanish: false)?.lastPathComponent == "hold.en.mp4")

    try FileManager.default.removeItem(at: directory.appending(path: "hold.es.mp4"))
    #expect(library.video(for: .hold, spanish: true)?.lastPathComponent == "hold.en.mp4")
    #expect(library.video(for: .act, spanish: true) == nil)
}

@Test func theBundledClipsAreFoundThroughTheResourceBundle() throws {
    let library = ClipLibrary.bundled()

    let video = try #require(library.video(for: .hold, spanish: true))
    #expect(video.lastPathComponent == "hold.es.mp4")
    #expect(FileManager.default.fileExists(atPath: video.path))
    #expect(try #require(library.frame(for: .act)).lastPathComponent == "act.png")
}

@Test func aClipStandsUntilTheGestureAndReturnsUntilTheStepIsDone() {
    var practice = Practice()
    practice.step = 1

    #expect(practice.showsClip(for: 1, reduceMotion: false, hasClip: true))

    practice.hold(true)
    practice.hold(false)
    #expect(!practice.showsClip(for: 1, reduceMotion: false, hasClip: true))
    #expect(!practice.completed.contains(1))

    practice.move(1)
    practice.move(-1)
    #expect(practice.showsClip(for: 1, reduceMotion: false, hasClip: true))

    var completed = Practice()
    completed.step = 1
    completed.completed.insert(1)
    #expect(!completed.showsClip(for: 1, reduceMotion: false, hasClip: true))
}

@Test func reduceMotionAndMissingClipsKeepTheLiveStage() {
    var practice = Practice()
    practice.step = 1

    #expect(!practice.showsClip(for: 1, reduceMotion: true, hasClip: true))
    #expect(!practice.showsClip(for: 1, reduceMotion: false, hasClip: false))
    #expect(!practice.showsClip(for: 0, reduceMotion: false, hasClip: true))
    #expect(!practice.showsClip(for: 5, reduceMotion: false, hasClip: true))
}

@MainActor private final class FakeClipPlayer: ClipPlayer {
    var surface: NSView { NSView() }
    var played: [URL] = []
    var stopped = 0

    func play(_ url: URL) { played.append(url) }
    func stop() { stopped += 1 }
}

@Test @MainActor func thePlayerStartsOnceAndStopsWhenTheClipLeaves() {
    let player = FakeClipPlayer()
    let playback = ClipPlayback(player: player)
    let url = URL(filePath: "/tmp/hold.es.mp4")

    playback.show(url)
    playback.show(url)
    #expect(player.played == [url])

    playback.show(nil)
    #expect(player.stopped == 1)
    #expect(playback.playing == nil)
}
