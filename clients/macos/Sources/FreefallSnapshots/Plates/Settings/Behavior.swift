import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the behavior settings page.
    static func behaviorSample() throws -> Guide {
        let guide = try sample()
        let ready = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"claude","background":true,"show_targets":true,"look":false,"browser_commands":false,"mode":"act","speak_replies":true,"private_apps":["com.tinyspeck.slackmacgap"],"private_sites":["example.com"]},"languages":["es","en"],"accounts":{"claude":true,"chatgpt":false,"key":false}}"#
        guide.status.apply(try decode(ready))
        guide.status.apply(.state(.idle))
        return guide
    }
}
