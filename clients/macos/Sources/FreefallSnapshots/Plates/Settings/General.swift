import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the general settings page.
    static func generalSample() throws -> Guide {
        let guide = try sample()
        let design = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"auto","activation":"hold","hold_key":"right_option","cloud":"auto","account":"claude","background":false,"show_targets":true,"look":false,"private_apps":[],"private_sites":[]},"languages":["es","en"],"accounts":{"claude":true,"chatgpt":false,"key":false}}"#
        guide.status.apply(try decode(design))
        guide.launchAtLogin = true
        return guide
    }
}
