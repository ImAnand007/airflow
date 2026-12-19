import CoreFoundation
import Foundation

enum RouterLimits {
    static func evaluate(_ object: [String: Any]) -> KeyValidationOutcome {
        if let error = object["error"] as? [String: Any] {
            return [401, 403].contains(error["code"] as? Int ?? 0) ? .invalid : .failed
        }
        guard let data = object["data"] as? [String: Any] else { return .failed }
        for name in ["limit", "limit_remaining", "usage"] {
            guard let raw = data[name], !(raw is NSNull) else { continue }
            guard let amount = number(raw), name == "limit_remaining" || amount >= 0 else { return .invalid }
        }
        if data["limit"] is NSNull { return .valid }
        guard let limit = number(data["limit"]) else { return .invalid }
        if let remaining = number(data["limit_remaining"]) {
            return remaining <= 0 ? .quota : .valid
        }
        guard let usage = number(data["usage"]) else { return .invalid }
        return usage >= limit ? .quota : .valid
    }

    private static func number(_ raw: Any?) -> Double? {
        guard let number = raw as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number.doubleValue.isFinite else { return nil }
        return number.doubleValue
    }
}
