import FreefallCore
import FreefallProtocol
@testable import FreefallUI
import Foundation
import Testing

@Test func aWarningRecordDecodesAndIsDismissedOnce() throws {
    let line = Data(#"{"v":1,"type":"warning","message":"check the Screen Recording permission"}"#.utf8)
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: line)))

    #expect(status.warning == "check the Screen Recording permission")
    let dismissed = status.dismissWarning()
    #expect(dismissed)
    #expect(status.warning == nil)
    let again = status.dismissWarning()
    #expect(!again)
}

@Test func theCaptureWarningOffersItsPaneInBothLanguages() {
    let english = Strings(language: "en")
    let spanish = Strings(language: "es-AR")
    let capture = "I cannot see the screen: check the Screen Recording permission in System Settings."
    let captureEs = "No puedo ver la pantalla: revisá el permiso de Grabación de Pantalla en Ajustes del Sistema."

    #expect(english.warningNeedsScreenRecording(capture))
    #expect(spanish.warningNeedsScreenRecording(captureEs))
    #expect(!english.warningNeedsScreenRecording("the trained selector is not installed"))
    #expect(!spanish.warningNeedsScreenRecording("no se pudo descargar el modelo"))
}

@Test func theMenuShowsTheModeAndALiveConversation() throws {
    let settings = #""type":"settings","settings":{"language":"en","activation":"hold","# +
        #""hold_key":"right_option","cloud":"auto","account":"key","mode":"guide","conversation":"gemini"}"#
    var status = CoreStatus()
    status.apply(try #require(try CoreMessage.decode(line: Data("{\"v\":1,\(settings)}".utf8))))

    let menu = MenuModel(status, strings: Strings(language: "en"))
    #expect(menu.mode == .guide)
    #expect(menu.isConversing)

    let quiet = MenuModel(CoreStatus(), strings: Strings(language: "en"))
    #expect(quiet.mode == .act)
    #expect(!quiet.isConversing)
}
