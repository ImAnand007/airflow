import FreefallProtocol
import SwiftUI

struct ConversationPicker: View {
    let guide: Guide
    private var strings: Strings { guide.strings }

    var body: some View {
        if let settings = guide.status.settings {
            SettingRow(title: strings.intelligence(.conversation),
                       hint: strings.intelligence(.conversationHint)) {
                Picker("", selection: Binding(get: { settings.conversation }, set: { choose($0) })) {
                    Text(strings.intelligence(.conversationOff)).tag(Conversation.off)
                    Text(strings.intelligence(.conversationGemini)).tag(Conversation.gemini)
                    Text(strings.intelligence(.conversationOpenAI)).tag(Conversation.openai)
                }.pickerStyle(.segmented).labelsHidden().frame(width: Design.compactButton * 3)
            }
        }
    }

    private func choose(_ value: Conversation) {
        Task { await guide.select(Changes(\.conversation, value)) }
    }
}

struct Vendors: View {
    let guide: Guide
    @Environment(\.colorScheme) private var scheme
    @State private var editingKey: String?
    @State private var entry = ""
    @State private var freeModel = ""
    private var strings: Strings { guide.strings }
    private var settings: FreefallProtocol.Settings? { guide.status.settings }

    var body: some View {
        VStack(alignment: .leading, spacing: Design.Space.compact) {
            Text(strings.intelligence(.vendors)).figtree(Design.TypeSize.caption, .semibold)
                .foregroundStyle(.secondary)
            ForEach(guide.vendors) { vendor in
                row(vendor)
            }
            if let selected = selectedVendor {
                models(for: selected)
            }
        }
    }

    private var selectedVendor: Vendor? {
        let chosen = Self.accountName(of: guide.selectedPlanner.rawValue)

        return guide.vendors.first { Self.accountName(of: $0.name) == chosen }
    }

    private func row(_ vendor: Vendor) -> some View {
        VStack(alignment: .leading, spacing: Design.Space.caption) {
            HStack(spacing: Design.Space.inline) {
                Image(systemName: vendor.local ? "desktopcomputer" : "cloud").frame(width: 24)
                Text(verbatim: label(of: vendor)).figtree(Design.TypeSize.body, .semibold)
                Spacer()
                availability(vendor)
                Button(strings.intelligence(.use)) { use(Self.accountName(of: vendor.name), model: "") }
                    .buttonStyle(Press(height: Design.compactButton))
            }
            if vendor.local {
                Text(strings.intelligence(.vendorLocal)).figtree(Design.TypeSize.caption)
                    .foregroundStyle(.secondary)
            } else {
                keyEntry(vendor)
            }
        }.padding(.vertical, Design.Space.caption)
            .overlay(alignment: .bottom) {
                Palette(scheme).shade.opacity(Design.Alpha.divider).frame(height: 1)
            }
    }

    @ViewBuilder private func availability(_ vendor: Vendor) -> some View {
        if !vendor.local {
            Text(strings.intelligence(vendor.usable ? .vendorReady : .vendorUnusable))
                .figtree(Design.TypeSize.caption).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private func keyEntry(_ vendor: Vendor) -> some View {
        if editingKey == vendor.name {
            HStack(spacing: Design.Space.inline) {
                SecureField(strings.intelligence(.key), text: $entry).textFieldStyle(.roundedBorder)
                Button(strings.intelligence(.verify)) { sendKey(vendor.name) }
                    .buttonStyle(Press(primary: true, height: Design.compactButton))
                    .disabled(entry.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
            Text(strings.intelligence(.vendorKeyHint)).figtree(Design.TypeSize.caption)
                .foregroundStyle(.secondary)
        } else {
            Button(strings.intelligence(.vendorKey)) {
                entry = ""
                editingKey = vendor.name
            }.buttonStyle(Press(height: Design.compactButton))
        }
    }

    private func models(for vendor: Vendor) -> some View {
        let account = Self.accountName(of: vendor.name)

        return VStack(alignment: .leading, spacing: Design.Space.caption) {
            Text(strings.intelligence(.model)).figtree(Design.TypeSize.caption, .semibold)
                .foregroundStyle(.secondary)
            if guide.isListingModels(account) {
                ProgressView(strings.intelligence(.checking)).controlSize(.small)
            }
            Picker("", selection: Binding(get: { currentModel(account) }, set: { use(account, model: $0) })) {
                Text(strings.text(.automatic)).tag("")
                ForEach(guide.models(for: account), id: \.self) { Text(verbatim: $0).tag($0) }
            }.labelsHidden()
            HStack(spacing: Design.Space.inline) {
                TextField(strings.intelligence(.vendorFreeModel), text: $freeModel)
                    .textFieldStyle(.roundedBorder)
                Button(strings.intelligence(.use)) { use(account, model: trimmed(freeModel)) }
                    .buttonStyle(Press(height: Design.compactButton))
                    .disabled(trimmed(freeModel).isEmpty)
            }
            Text(strings.intelligence(.vendorFreeHint)).figtree(Design.TypeSize.caption)
                .foregroundStyle(.secondary)
        }.task(id: account) { await guide.listModels(vendor: account) }
    }

    private func sendKey(_ vendor: String) {
        let value = entry
        entry = ""
        editingKey = nil
        Task { await guide.setKey(vendor: vendor, value: value) }
    }

    private func use(_ vendor: String, model: String) {
        let name = model.isEmpty ? vendor : "\(vendor):\(model)"
        var changes = Changes(\.account, Account(name))
        changes.cloud = .auto
        Task { await guide.select(changes) }
    }

    private func currentModel(_ vendor: String) -> String {
        guard let raw = settings?.account.rawValue, raw.hasPrefix(vendor + ":") else { return "" }
        return String(raw.dropFirst(vendor.count + 1))
    }

    private func trimmed(_ value: String) -> String {
        value.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private func label(of vendor: Vendor) -> String {
        VendorRegistry.vendor(named: vendor.name)?.label ?? strings.name(Account(vendor.name))
    }

    private static func accountName(of name: String) -> String {
        let vendor = name.split(separator: ":", maxSplits: 1).first.map(String.init) ?? name
        return VendorRegistry.vendor(named: vendor)?.account ?? vendor
    }
}
