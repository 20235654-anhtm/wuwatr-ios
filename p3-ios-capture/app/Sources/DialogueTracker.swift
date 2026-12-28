import Foundation

/// Bản port rút gọn logic P2: câu chỉ được phát ra khi chữ đứng yên (hết hiệu ứng gõ chữ),
/// bỏ trùng bằng độ giống Levenshtein.
struct DialogueEvent {
    let t: Double
    let character: String
    let text: String
    let type: String // new_line | cleared

    var json: String {
        let obj: [String: Any] = [
            "timestamp": (t * 100).rounded() / 100,
            "character": character,
            "original_text": text,
            "event_type": type,
        ]
        guard let d = try? JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys]),
              let s = String(data: d, encoding: .utf8) else { return "{}" }
        return s
    }
}

final class DialogueTracker {
    var stableNeeded = 2
    var emptyNeeded = 3
    private var lastRaw = ""
    private var stableCount = 0
    private var emptyCount = 0
    private(set) var current = ""

    func feed(text: String, name: String, t: Double) -> DialogueEvent? {
        let norm = Self.normalize(text)
        if norm.count < 2 {
            emptyCount += 1
            stableCount = 0
            lastRaw = ""
            if emptyCount == emptyNeeded && !current.isEmpty {
                current = ""
                return DialogueEvent(t: t, character: "", text: "", type: "cleared")
            }
            return nil
        }
        emptyCount = 0
        if Self.ratio(norm, lastRaw) >= 0.9 {
            stableCount += 1
        } else {
            lastRaw = norm
            stableCount = 1
        }
        guard stableCount == stableNeeded else { return nil }
        if !current.isEmpty && Self.ratio(norm, Self.normalize(current)) >= 0.85 { return nil }
        current = text
        return DialogueEvent(t: t, character: name, text: text, type: "new_line")
    }

    static func normalize(_ s: String) -> String {
        s.lowercased().filter { $0.isLetter || $0.isNumber || $0 == " " }
            .split(separator: " ").joined(separator: " ")
    }

    static func clean(_ s: String) -> String {
        var r = s.replacingOccurrences(of: "\u{2019}", with: "'")
            .replacingOccurrences(of: "\u{2018}", with: "'")
            .replacingOccurrences(of: "\u{201C}", with: "\"")
            .replacingOccurrences(of: "\u{201D}", with: "\"")
            .replacingOccurrences(of: "\u{2026}", with: "...")
        while r.contains("  ") { r = r.replacingOccurrences(of: "  ", with: " ") }
        return r.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func ratio(_ a: String, _ b: String) -> Double {
        if a.isEmpty && b.isEmpty { return 1 }
        let x = Array(a), y = Array(b)
        if x.isEmpty || y.isEmpty { return 0 }
        var prev = Array(0...y.count)
        var cur = [Int](repeating: 0, count: y.count + 1)
        for i in 1...x.count {
            cur[0] = i
            for j in 1...y.count {
                let cost = x[i - 1] == y[j - 1] ? 0 : 1
                cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            }
            swap(&prev, &cur)
        }
        return 1 - Double(prev[y.count]) / Double(max(x.count, y.count))
    }
}
