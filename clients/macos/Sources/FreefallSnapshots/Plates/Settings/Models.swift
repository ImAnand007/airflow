import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the models settings page.
    static func modelsSample() throws -> Guide {
        let guide = try sample()
        guide.modelSamples = [ModelRow("Motor", size: "140 MB", installed: true),
                              ModelRow("Voz", size: "749 MB", installed: true),
                              ModelRow("Selector", size: "616 MB · elige qué apretar", installed: true),
                              ModelRow("Segunda escucha", size: "Opcional · mejora frases difíciles", installed: false)]
        return guide
    }
}
