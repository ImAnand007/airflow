import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the usage settings page.
    static func usageSample() throws -> Guide {
        let guide = try sample()
        UsageSample.numbers = UsageNumbers(commands: 89, firstActionMilliseconds: 190,
                                           cloudTaskMilliseconds: 2_700, spend: 0.09,
                                           rules: 50, local: 42, cloud: 8)
        return guide
    }
}
