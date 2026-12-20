import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the live settings page: conversation off, both vendor keys missing.
    static func liveSample() throws -> Guide {
        let guide = try sample()
        guide.status.apply(try decode(designAccounts))
        return guide
    }

    private static let designAccounts = #"{"v":1,"type":"accounts","accounts":{"claude":true,"chatgpt":false,"key":false,"vendors":["#
        + #"{"name":"gemini","key_env":"GEMINI_API_KEY","local":false,"usable":false},"#
        + #"{"name":"openai","key_env":"OPENAI_API_KEY","local":false,"usable":false}]}}"#
}
