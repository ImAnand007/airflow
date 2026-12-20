import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the account settings page.
    static func accountSample() throws -> Guide {
        let guide = try sample()
        let ready = #"{"v":1,"type":"ready","core_version":"1","settings":{"language":"es","activation":"hold","hold_key":"right_option","cloud":"auto","account":"key","background":false,"show_targets":true,"look":false,"private_apps":[],"private_sites":[]},"languages":["es","en"],"accounts":{"claude":true,"chatgpt":false,"key":true}}"#
        guide.status.apply(try decode(ready))
        AccountPage.sample = state()
        return guide
    }

    private static func state() -> AccountSample {
        var sample = AccountSample()
        sample.model = "deepseek/deepseek-v4.1-flash"
        sample.complexModel = "anthropic/claude-sonnet-5.5"
        sample.firstLineSeconds = 0.5
        sample.limitDollars = 10
        sample.spentDollars = 1.84
        sample.alertPercent = 80
        sample.models = [
            AccountSampleModel(id: "deepseek/deepseek-v4.1-flash", name: "DeepSeek V4.1 Flash",
                               recommendation: "fast"),
            AccountSampleModel(id: "anthropic/claude-sonnet-5.5", name: "Claude Sonnet 5.5",
                               recommendation: "balanced")
        ]
        return sample
    }
}
