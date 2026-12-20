import Foundation

/// The routines and the day they are measured against, for a plate that has no core file to read.
package struct RoutineSample: Sendable {
    package let routines: [SavedRoutine]
    package let now: Date

    package init(routines: [SavedRoutine], now: Date) {
        self.routines = routines
        self.now = now
    }
}
