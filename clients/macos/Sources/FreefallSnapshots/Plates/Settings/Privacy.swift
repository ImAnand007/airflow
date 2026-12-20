import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the privacy settings page.
    static func privacySample() throws -> Guide {
        let guide = try sample()
        let settings = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"claude","look":true,"look_always":true,"look_strict":false,"private_apps":[],"private_sites":["1password.com"]}}"#
        guide.status.apply(try decode(settings))
        return guide
    }
}
