import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the screen settings page.
    static func screenSample() throws -> Guide {
        let guide = try sample()
        let settings = #"{"v":1,"type":"settings","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"claude","background":false,"show_targets":true,"look":true,"private_apps":["com.tinyspeck.slackmacgap"],"private_sites":["example.com"],"look_always":true,"judge":true,"judge_model":""}}"#
        guide.status.apply(try decode(settings))
        return guide
    }
}
