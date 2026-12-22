import AirflowCore
import AirflowProtocol
import AirflowSetup
import AirflowUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the about settings page.
    static func aboutSample() throws -> Guide {
        let guide = try sample()
        AboutPage.sample = AboutSample(version: "0.2.0")
        return guide
    }
}
