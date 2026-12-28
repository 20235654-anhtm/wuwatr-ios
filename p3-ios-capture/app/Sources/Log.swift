import Foundation

/// Log ra màn hình + file Documents/wuwatr-log.txt (mở được bằng app Files).
final class AppLog {
    static let shared = AppLog()

    private let q = DispatchQueue(label: "wuwatr.log")
    private var lines: [String] = []
    private let fmt: DateFormatter
    let logURL: URL
    let eventsURL: URL
    var onChange: (([String]) -> Void)?

    private init() {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        logURL = docs.appendingPathComponent("wuwatr-log.txt")
        eventsURL = docs.appendingPathComponent("wuwatr-events.jsonl")
        fmt = DateFormatter()
        fmt.dateFormat = "HH:mm:ss.SSS"
    }

    func log(_ s: String) {
        let line = "\(fmt.string(from: Date())) \(s)"
        q.async {
            self.lines.append(line)
            if self.lines.count > 500 { self.lines.removeFirst(self.lines.count - 500) }
            Self.append(line + "\n", to: self.logURL)
            let snap = self.lines
            DispatchQueue.main.async { self.onChange?(snap) }
        }
    }

    func event(_ json: String) {
        q.async { Self.append(json + "\n", to: self.eventsURL) }
        log("EVENT " + json)
    }

    func allText() -> String { q.sync { lines.joined(separator: "\n") } }

    func clear() {
        q.async {
            self.lines.removeAll()
            try? FileManager.default.removeItem(at: self.logURL)
            DispatchQueue.main.async { self.onChange?([]) }
        }
    }

    private static func append(_ s: String, to url: URL) {
        guard let data = s.data(using: .utf8) else { return }
        if let h = try? FileHandle(forWritingTo: url) {
            h.seekToEndOfFile()
            h.write(data)
            try? h.close()
        } else {
            try? data.write(to: url)
        }
    }
}

func log(_ s: String) { AppLog.shared.log(s) }
