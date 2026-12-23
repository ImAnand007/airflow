/// Every line of copy the Screen page shows, in both languages.
enum ScreenCopy {
    static let seeHeading = Phrase("What it sees", "Lo que ve")
    static let pictures = Phrase("Pictures for the model", "Imágenes para el modelo")
    static let everyTurn = Phrase("On every turn", "En cada turno")
    static let whenNeeded = Phrase("Only when needed", "Solo si hace falta")
    static let never = Phrase("Never", "Nunca")
    static let everyTurnHint = Phrase(
        "A picture of the window with each step. It gets more right where controls have no names, like a board.",
        "Una imagen de la ventana en cada paso. Acierta más donde los controles no tienen nombre, como un tablero.")
    static let whenNeededHint = Phrase(
        "A picture only when the window does not describe itself. A live conversation gets none.",
        "Una imagen solo cuando la ventana no se describe sola. Una conversación en vivo no recibe ninguna.")
    static let neverHint = Phrase(
        "The model reads only names and text. It cannot follow boards, canvases or drawn documents.",
        "El modelo lee solo nombres y texto. No puede seguir tableros, lienzos ni documentos dibujados.")
    static let typicalHeading = Phrase("Typical figures", "Valores típicos")
    static let verificationHeading = Phrase("Verification", "Verificación")
    static let checkResult = Phrase("Check the result", "Comprobar el resultado")
    static let checkResultHint = Phrase(
        "A fast model looks at the screen and confirms the task was done before calling it finished.",
        "Un modelo rápido mira la pantalla y confirma que la tarea quedó hecha antes de darla por terminada.")
    static let checkingModel = Phrase("Model that checks", "Modelo que comprueba")
    static let plannerModel = Phrase("The planner's own", "El mismo del planificador")
    static let prepareEachPicture = Phrase("preparing each picture", "preparar cada imagen")
    static let perPictureSent = Phrase("per picture sent", "por imagen enviada")
    static let whileTaskLasts = Phrase("at most, while the task lasts", "como máximo, mientras dure la tarea")
    static let approximationMark = "≈"
    static let approximately = approximationMark + " "
    static let milliseconds = Phrase("ms", "ms")
    static let kilobytes = Phrase("kB", "kB")
    static let perTurn = Phrase("per turn", "por turno")
}
