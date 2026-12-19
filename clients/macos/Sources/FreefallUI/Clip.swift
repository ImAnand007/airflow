import Foundation
import os

let onboardingClipLog = Logger(subsystem: "app.freefall.mac", category: "onboarding")

package enum OnboardingClip: String, CaseIterable {
    case hold, act, ask, stop

    package var step: Int {
        switch self {
        case .hold: 1
        case .act: 2
        case .ask: 3
        case .stop: 4
        }
    }

    package static func forStep(_ step: Int) -> Self? {
        allCases.first { $0.step == step }
    }

    func video(spanish: Bool) -> String { rawValue + (spanish ? ".es.mp4" : ".en.mp4") }

    var fallbackVideo: String { rawValue + ".en.mp4" }

    var frame: String { rawValue + ".png" }
}

package struct ClipLibrary {
    package let directory: URL

    package init(directory: URL) {
        self.directory = directory
    }

    /// The clips as the app ships them: inside the app or in the resource bundle.
    package static func bundled() -> ClipLibrary {
        if Bundle.main.bundleURL.pathExtension != "app",
           let root = Bundle.module.resourceURL {
            return ClipLibrary(directory: root.appending(path: "Onboarding"))
        }
        return ClipLibrary(directory: Design.resources.appending(path: "Onboarding"))
    }

    /// The video for a step in the interface language, falling back to English.
    package func video(for clip: OnboardingClip, spanish: Bool) -> URL? {
        if let localized = existing(clip.video(spanish: spanish)) { return localized }
        return existing(clip.fallbackVideo)
    }

    /// The first frame of a clip, for still rendering.
    package func frame(for clip: OnboardingClip) -> URL? {
        existing(clip.frame)
    }

    private func existing(_ name: String) -> URL? {
        let url = directory.appending(path: name)
        return FileManager.default.fileExists(atPath: url.path) ? url : nil
    }
}
