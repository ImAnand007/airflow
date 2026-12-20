import AppKit
import SwiftUI

/// The short setup of the MCP server, with the command to paste into another agent.
struct AboutMCPSheet: View {
    let strings: Strings
    let close: () -> Void
    @Environment(\.colorScheme) private var scheme
    @State private var copied = false

    var body: some View {
        AboutSheetFrame(title: strings(AboutCopy.title), hint: strings(AboutCopy.hint),
                        close: strings(AboutCopy.close), height: Metrics.height, dismiss: close) {
            VStack(alignment: .leading, spacing: Metrics.gap) {
                steps
                command
                HStack(spacing: Metrics.copyGap) {
                    Button(strings(AboutCopy.copy)) { copy() }.buttonStyle(SoftButton())
                    if copied { StatusPill(strings(AboutCopy.copied), tone: .good) }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var steps: some View {
        VStack(alignment: .leading, spacing: Metrics.stepGap) {
            ForEach(Array(AboutCopy.steps.enumerated()), id: \.offset) { index, step in
                HStack(alignment: .firstTextBaseline, spacing: Metrics.numberGap) {
                    Text(verbatim: "\(index + 1)").figtree(Metrics.stepSize, .semibold)
                        .foregroundStyle(Palette(scheme).muted)
                        .frame(width: Metrics.numberWidth, alignment: .leading)
                    Text(strings(step)).figtree(Metrics.stepSize)
                        .lineHeight(Metrics.stepLineHeight, size: Metrics.stepSize)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private var command: some View {
        let palette = Palette(scheme)
        let shape = RoundedRectangle(cornerRadius: Metrics.commandRadius)

        return Text(verbatim: Command.line)
            .font(.system(size: Metrics.commandSize, design: .monospaced))
            .foregroundStyle(palette.copy)
            .padding(Metrics.commandPadding)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(palette.shade.opacity(Metrics.commandFill), in: shape)
            .overlay(shape.strokeBorder(palette.shade.opacity(SettingsDesign.controlBorder)))
    }

    private func copy() {
        NSPasteboard.general.clearContents()
        copied = NSPasteboard.general.setString(Command.line, forType: .string)
    }
}

private enum AboutCopy {
    static let title = Phrase("Use Freefall from another agent", "Usar Freefall desde otro agente")
    static let hint = Phrase(
        "An agent can observe this Mac, start a task and stop it, on the same executor and the same local safety rules.",
        "Un agente puede observar esta Mac, empezar una tarea y frenarla, con el mismo ejecutor y las mismas reglas de seguridad local.")
    static let steps = [
        Phrase("Add a server named freefall to your MCP client.", "Agregá un servidor llamado freefall a tu cliente MCP."),
        Phrase("Point it at the interpreter of your checkout, with that folder as the working directory.",
               "Apuntalo al intérprete de tu copia del repositorio, con esa carpeta como directorio de trabajo."),
        Phrase("Without --live the server only observes: every action is checked and not carried out.",
               "Sin --live solo observo: cada acción se verifica y no se ejecuta.")
    ]
    static let copy = Phrase("Copy command", "Copiar comando")
    static let copied = Phrase("Copied", "Copiado")
    static let close = Phrase("Close", "Cerrar")
}

private enum Command {
    static let line = "/path/to/freefall/.venv/bin/python -m runtime.mcp --live"
}

private enum Metrics {
    static let height: CGFloat = 420
    static let gap: CGFloat = 14
    static let stepGap: CGFloat = 10
    static let stepSize: CGFloat = 13.5
    static let stepLineHeight = 1.45
    static let numberGap: CGFloat = 8
    static let numberWidth: CGFloat = 12
    static let copyGap: CGFloat = 10
    static let commandSize: CGFloat = 12.5
    static let commandRadius: CGFloat = 9
    static let commandFill = 0.05
    static let commandPadding = EdgeInsets(top: 10, leading: 12, bottom: 10, trailing: 12)
}
