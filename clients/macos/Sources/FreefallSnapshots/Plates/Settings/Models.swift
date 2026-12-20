import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the models settings page.
    static func modelsSample() throws -> Guide {
        let guide = try sample()
        guide.modelSamples = [
            ModelRow("Motor", size: "90 MB · el intérprete y sus librerías", installed: true),
            ModelRow("Voz", size: "667 MB · entiende lo que decís, en 25 idiomas", installed: true),
            ModelRow("Selector", size: "474 MB · elige qué apretar sin salir de la Mac", installed: true),
            ModelRow("Prefiltro", size: "126 MB · acorta la lista de controles", installed: true),
            ModelRow("Segunda escucha", size: "Opcional · mejora nombres y frases difíciles", installed: false)
        ]
        return guide
    }
}
