import AirflowCore
import AirflowProtocol
import AirflowSetup
import AirflowUI
import SwiftUI

extension Gallery {
    static func welcome() throws {
        for step in 0..<6 {
            if step == 0 {
                try welcomePlate(step: 0, name: "welcome-1") { guide in
                    guide.microphone = false
                    guide.accessibility = false
                    guide.inputMonitoring = false
                }
                try welcomePlate(step: 0, name: "welcome-1-override") { guide in
                    guide.microphone = false
                    guide.accessibility = false
                    guide.inputMonitoring = false
                    guide.accessibilityPane = .protectionOverride
                    guide.reopen = {}
                    guide.openScreenRecordingSettings()
                }
                try welcomePlate(step: 0, name: "welcome-1-done") { $0.screenRecording = true }
                continue
            }

            try welcomePlate(step: step, name: "welcome-\(step + 1)")
            if step == 1 || step == 2 {
                try welcomePlate(step: step, name: "welcome-\(step + 1)-holding") { $0.practice.hold(true) }
            }
            if step < 5 {
                try welcomePlate(step: step, name: "welcome-\(step + 1)-done") {
                    $0.practice.completed.insert(step)
                    if step == 3 { $0.practice.mailAnswer = .trySend }
                }
            }
        }
    }

    static func welcomePlate(step: Int, name: String, configure: (Guide) -> Void = { _ in }) throws {
        let guide = try sample()
        guide.practice.step = step
        if step > 1 { guide.practice.completed.formUnion(1..<step) }
        configure(guide)

        let percent = [12, 30, 52, 74, 91, 100][step]
        let strip = step == 5
            ? guide.strings.copy(.verified)
            : guide.strings.copy(.fetching) + " · \(percent) % · quedan \(5 - step) min"
        guide.progressSample = ProgressSummary(
            fraction: Double(percent) / 100, strip: strip, action: step == 5 ? nil : .pause)

        try render(Welcome(guide), name)
    }
}
