/// Every line of copy the Screen page shows, in both languages.
enum ScreenCopy {
    static let seeHeading = Phrase("What it sees", "Lo que ve")
    static let alwaysHint = Phrase(
        "A picture of the window on every turn. It gets more things right in apps without names, like a board or a canvas.",
        "Una imagen de la ventana en cada turno. Acierta más en apps sin nombres, como un tablero o un lienzo.")
    static let lookOnlyWhenNeeded = Phrase("Look only when it is needed", "Mirar solo cuando hace falta")
    static let lookOnlyWhenNeededHint = Phrase(
        "If the one above is off: I send a picture only when the window does not describe itself.",
        "Si lo anterior está apagado: mando una imagen solo cuando la ventana no se describe sola.")
    static let measuredHeading = Phrase("Measured on this Mac", "Medido en esta Mac")
    static let verificationHeading = Phrase("Verification", "Verificación")
    static let checkResult = Phrase("Check the result", "Comprobar el resultado")
    static let checkResultHint = Phrase(
        "A fast model looks at the screen and confirms the task was done before calling it finished.",
        "Un modelo rápido mira la pantalla y confirma que la tarea quedó hecha antes de darla por terminada.")
    static let checkingModel = Phrase("Model that checks", "Modelo que comprueba")
    static let plannerModel = Phrase("The planner's own", "El mismo del planificador")
    static let prepareEachPicture = Phrase("preparing each picture", "preparar cada imagen")
    static let perPictureSent = Phrase("per picture sent", "por imagen enviada")
    static let whileTaskLasts = Phrase("while the task lasts", "mientras dure la tarea")
    static let approximationMark = "≈"
    static let approximately = approximationMark + " "
    static let milliseconds = Phrase("ms", "ms")
    static let kilobytes = Phrase("kB", "kB")
    static let perTurn = Phrase("per turn", "por turno")
}
