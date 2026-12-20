import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    static func welcome() throws {
        for step in 0..<6 {
            let percent = [12, 30, 52, 74, 91, 100][step]
            for done in [false, true] {
                let guide = try sample()
                guide.practice.step = step
                guide.practice.completed.formUnion(0..<step)
                if done { guide.practice.completed.insert(step) }
                guide.microphone = step > 0 || done
                guide.accessibility = guide.microphone
                guide.inputMonitoring = guide.microphone
                let title = step == 5 ? strings.text(.installed) : "Bajando lo necesario · \(percent) %"
                guide.progressSample = ProgressSummary(fraction: Double(percent) / 100, title: title,
                    size: "", remaining: step == 5 ? "" : "quedan \(5 - step) min")
                let name = "welcome-\(step + 1)"
                let showsClip = !done && OnboardingClip.forStep(step) != nil
                if showsClip { try render(Welcome(guide), name + "-clip") }
                guide.practice.started.insert(step)
                try render(Welcome(guide), name + (done ? "-done" : ""))
                if [1, 2].contains(step) && !done {
                    guide.practice.hold(true)
                    try render(Welcome(guide), name + "-holding")
                }
            }
        }
    }
}
