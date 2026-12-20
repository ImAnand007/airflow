/// One bubble the caption shows, in the order the person meets it.
package enum Message: Equatable {
    case rest(String)
    case listening(String)
    case thinking(String)
    case acting(String, String)
    case question(String, String)
    case answer(String)
    case done(String)
    case failure(String)
    case stopped(String)
    case password(String)
    case privacy(String)
    case background(String, String)
    case looking(String)
    case checking(String)
    case guiding(step: Int, text: String, progress: String)
    case conversing(String)
}
