import FreefallProtocol
import FreefallUI

extension Gallery {
    /// The state the design draws on the learned settings page.
    static func learnedSample() throws -> Guide {
        let guide = try sample()
        guide.status.apply(try decode(#"{"v":1,"type":"learned","file":"/world.yaml","apps":[{"name":"Finder","skills":4},{"name":"Google Chrome","skills":3},{"name":"Notas","skills":1}],"shipped":12}"#))
        return guide
    }
}
