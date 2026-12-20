import Foundation

/// Numbers the account page shows in the interface language, not in the system locale.
enum Amounts {
    /// A dollar amount with its currency, for example `US$ 1,84` in Spanish.
    static func money(_ value: Double, _ strings: Strings) -> String {
        "US$ " + number(value, strings, fractionDigits: 0...2)
    }

    /// A plain number without a currency, for example `10` in Spanish.
    static func plain(_ value: Double, _ strings: Strings) -> String {
        number(value, strings, fractionDigits: 0...2)
    }

    /// A duration in seconds with one decimal, for example `0,5` in Spanish.
    static func seconds(_ milliseconds: Double, _ strings: Strings) -> String {
        number(milliseconds / 1_000, strings, fractionDigits: 1...1)
    }

    private static func number(_ value: Double, _ strings: Strings, fractionDigits: ClosedRange<Int>) -> String {
        let locale = Locale(identifier: strings.spanish ? "es_AR" : "en_US")

        return value.formatted(.number.locale(locale).precision(.fractionLength(fractionDigits)))
    }
}
