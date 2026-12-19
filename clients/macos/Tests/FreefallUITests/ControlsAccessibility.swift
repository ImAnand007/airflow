import SwiftUI
import Testing
@testable import FreefallUI

@Test func togglesStayStillWhenReduceMotionIsOn() {
    #expect(makeToggleAnimation(reduceMotion: true) == nil)
    #expect(makeToggleAnimation(reduceMotion: false) != nil)
}
