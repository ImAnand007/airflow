import Foundation
import FreefallCore

extension Guide {
    /// Whether the core can take a request about the learned skills now.
    package var canShareLearned: Bool { status.isReady && !status.learnedSharing.isRunning }

    /// Ask the core what it learned in each app.
    package func listLearned() async {
        await session?.listLearned()
    }

    /// Write the learned skills to a file, or add the ones a file shares.
    package func shareLearned(_ direction: LearnedSharing.Direction, file: URL) async {
        guard let session, canShareLearned else { return }

        status.beginLearnedSharing(direction)
        await session.shareLearned(direction, path: file.path(percentEncoded: false))
    }
}
