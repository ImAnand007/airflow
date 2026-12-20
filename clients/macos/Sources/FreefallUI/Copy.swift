extension Strings {
    package func copy(_ key: Copy) -> String {
        let pair = key.translations
        return spanish ? pair.es : pair.en
    }
}

package enum Copy: Hashable {
    case permissions, talk, watch, asks, stop, ready, title0, title1, title2, title3, title4
    case intro0, intro1, intro2, intro3, intro4, intro5, skip, microphone, access, openSettings
    case monitorPurpose, recordingPurpose
    case microphoneSettingsHint
    case allowMicrophone, allowAccessibility, allowInputMonitoring, openSettingsForMicrophone
    case hold, release, again, holdSay, repeatSite, twice, always, hint, hello, heard, say, wiki, opened
    case blank, encyclopedia, recipient, send, sent, sorting, count, stopped, lives
    case sendMail, sendMailDetail, trySend, skipped
    case paused, downloading, fetching, verified, last, repeatOrder, stopHint, tour, closeHint, general, planner, privacy, profile, models, usage, about
    case privacyHint, change, holdHint
    case claude, chatGPT, key, local
    case accountHint, keyHint, localHint, banks, government, mail, messages, passwords, terminal
    case name, email, username, phone, current, updates, version, aboutHint, fileError, finished, download
    case launchAtLogin, background, showTargets, look, backgroundHint, showTargetsHint
    case browserCommands, browserCommandsHint
    case mode, modeAct, modeGuide
    case speakReplies, speakRepliesHint, lookAlways
    case addPrivate, privateApp, privateSite, add, remove, privateHint, privatePlaceholder
    case history, historyHint, clearHistory, clearingHistory, clearHistoryFailed, cleared(Int), nothingCleared
    case privatePage, staleAction, continuesIn(String)
    case stepOf(Int, Int), lookedAt(String)
    case liveConversation, stopConversation, dismiss, openScreenRecording
    case notes, notesEmpty, noteAppPlaceholder, noteTextPlaceholder, addNote, removeNote
    case notesAppsLimit, notesPerAppLimit, noteTooLong, notesError

    static var allCases: [Copy] {
        [.permissions, .talk, .watch, .asks, .stop, .ready, .title0, .title1, .title2, .title3, .title4,
         .intro0, .intro1, .intro2, .intro3, .intro4, .intro5, .skip, .microphone, .access, .openSettings,
         .monitorPurpose, .recordingPurpose,
         .microphoneSettingsHint,
         .allowMicrophone, .allowAccessibility, .allowInputMonitoring, .openSettingsForMicrophone,
         .hold, .release, .again, .holdSay, .repeatSite, .twice, .always, .hint, .hello, .heard, .say, .wiki, .opened,
         .blank, .encyclopedia, .recipient, .send, .sent, .sorting, .count,
         .sendMail, .sendMailDetail, .trySend, .skipped,
         .stopped, .lives, .paused, .downloading, .fetching, .verified, .last, .repeatOrder, .stopHint, .tour, .closeHint, .general,
         .planner, .privacy, .profile, .models, .usage, .about, .privacyHint,
         .change, .holdHint, .claude, .chatGPT, .key, .local,
         .accountHint, .keyHint, .localHint,
         .banks, .government, .mail, .messages, .passwords, .terminal, .name, .email, .username,
         .phone, .current, .updates, .version, .aboutHint, .fileError, .finished, .download,
         .launchAtLogin, .background, .showTargets, .look, .backgroundHint, .showTargetsHint,
         .browserCommands, .browserCommandsHint,
         .mode, .modeAct, .modeGuide,
         .speakReplies, .speakRepliesHint, .lookAlways,
         .addPrivate, .privateApp, .privateSite, .add, .remove, .privateHint, .privatePlaceholder,
         .history, .historyHint, .clearHistory, .clearingHistory, .clearHistoryFailed, .cleared(0),
         .nothingCleared, .privatePage, .staleAction, .continuesIn(""),
         .stepOf(1, 2), .lookedAt("Figma"), .lookedAt(""),
         .liveConversation, .stopConversation, .dismiss, .openScreenRecording,
         .notes, .notesEmpty, .noteAppPlaceholder, .noteTextPlaceholder, .addNote, .removeNote,
         .notesAppsLimit, .notesPerAppLimit, .noteTooLong, .notesError]
    }
}
