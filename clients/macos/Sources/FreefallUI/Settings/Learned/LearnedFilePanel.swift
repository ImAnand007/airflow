import AppKit
import FreefallCore
import UniformTypeIdentifiers

/// The system panels that choose the file learned skills go to or come from.
@MainActor enum LearnedFilePanel {
    /// The file the person chose, or nil when they closed the panel.
    static func choose(for direction: LearnedSharing.Direction, named name: String) async -> URL? {
        let panel = direction == .exporting ? NSSavePanel() : NSOpenPanel()
        panel.allowedContentTypes = [.yaml]
        panel.nameFieldStringValue = name

        return await panel.begin() == .OK ? panel.url : nil
    }

    /// Show a file in its folder.
    static func reveal(_ path: String) {
        NSWorkspace.shared.activateFileViewerSelecting([URL(filePath: path)])
    }
}
