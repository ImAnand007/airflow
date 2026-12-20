import Foundation
import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the routines settings page.
    static func routinesSample() throws -> Guide {
        let guide = try sample()
        RoutinesPage.sample = RoutineSample(routines: savedRoutines(), now: sampleNow)
        return guide
    }

    private static func savedRoutines() -> [SavedRoutine] {
        [SavedRoutine(name: "exportar informe", app: "Numbers", site: "", stepCount: 4, lastUsedOn: daysAgo(1)),
         SavedRoutine(name: "subir factura", app: "Chrome", site: "drive.google.com", stepCount: 6,
                      lastUsedOn: daysAgo(3)),
         SavedRoutine(name: "modo reunión", app: "Ajustes del Sistema", site: "", stepCount: 3,
                      lastUsedOn: daysAgo(14))]
    }

    private static var sampleNow: Date {
        Calendar.current.date(from: DateComponents(year: 2026, month: 12, day: 20, hour: 12))!
    }

    private static func daysAgo(_ count: Int) -> Date {
        Calendar.current.date(byAdding: .day, value: -count, to: Calendar.current.startOfDay(for: sampleNow))!
    }
}
