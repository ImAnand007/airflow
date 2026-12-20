import FreefallCore
import FreefallProtocol
import FreefallSetup
import FreefallUI
import SwiftUI

extension Gallery {
    /// The state the design draws on the profile settings page.
    static func profileSample() throws -> Guide {
        let guide = try sample()
        guide.profile = Profile("name: Ada Prueba\nemail: ada.prueba@example.com\nusername: adaprueba\n")
        return guide
    }
}
