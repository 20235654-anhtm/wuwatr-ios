import AVFoundation
import CoreImage
import ScreenCaptureKit
import SwiftUI
import Translation
import UIKit
import Vision

/// Chụp màn hình (ScreenCaptureKit iOS 27) → OCR vùng thoại (Vision) → tracker → dịch → PiP.
final class CaptureModel: NSObject, ObservableObject, SCContentSharingPickerObserver, SCStreamDelegate,
    SCStreamOutput
{
    @Published var status = "Chưa chụp màn hình"
    @Published var pipState = "PiP: tắt"
    @Published var fps: Double = 0
    @Published var frameCount = 0
    @Published var rawOCR = ""
    @Published var who = ""
    @Published var en = ""
    @Published var vi = ""
    @Published var logLines: [String] = []
    /// 0 auto, 1 up, 2 left, 3 right, 4 down
    @Published var orientation = 0 { didSet { withLock { orientationRaw = orientation } } }

    let pip = PiPController()

    // ROI chuẩn hóa (gốc trên-trái), lấy từ P2
    static let textROI = CGRect(x: 0.17, y: 0.785, width: 0.66, height: 0.14)
    static let nameROI = CGRect(x: 0.36, y: 0.715, width: 0.28, height: 0.06)

    private var stream: SCStream?
    private let frameQ = DispatchQueue(label: "wuwatr.frames")
    private let ocrQ = DispatchQueue(label: "wuwatr.ocr")
    private let lock = NSLock()
    private let ciContext = CIContext()
    private let t0 = CACurrentMediaTime()

    // frameQ state
    private var frames = 0
    private var winFrames = 0
    private var winStart = CACurrentMediaTime()
    private var lastOCR: CFTimeInterval = 0
    private var ocrBusy = false
    private var loggedDims = false
    private var lastFrameAt: CFTimeInterval = 0

    // lock-protected state
    private var orientationRaw = 0
    private var wantSave = false
    private var snap = PiPContent()
    private var translateCont: AsyncStream<String>.Continuation?

    // ocrQ state
    private let tracker = DialogueTracker()
    private var ocrRuns = 0

    override init() {
        super.init()
        AppLog.shared.onChange = { [weak self] lines in self?.logLines = lines }
        log("app start, iOS \(UIDevice.current.systemVersion)")
        configureAudio()
        pip.contentProvider = { [weak self] in self?.pipContent() ?? PiPContent() }
        pip.onState = { [weak self] s in DispatchQueue.main.async { self?.pipState = s } }
        pip.setup()
        NotificationCenter.default.addObserver(
            forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main
        ) { _ in log("app → background") }
        NotificationCenter.default.addObserver(
            forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main
        ) { _ in log("app → foreground") }
    }

    private func withLock<T>(_ f: () -> T) -> T {
        lock.lock(); defer { lock.unlock() }
        return f()
    }

    private func configureAudio() {
        do {
            try AVAudioSession.sharedInstance().setCategory(.playback, mode: .default, options: [.mixWithOthers])
            try AVAudioSession.sharedInstance().setActive(true)
            log("audio session .playback active")
        } catch { log("audio session error: \(error)") }
    }

    private func pipContent() -> PiPContent {
        let f = DateFormatter()
        f.dateFormat = "HH:mm:ss"
        return withLock {
            var c = snap
            let age = lastFrameAt > 0 ? CACurrentMediaTime() - lastFrameAt : -1
            let frameInfo = age < 0 ? "chưa có frame" : (age > 2 ? String(format: "mất frame %.0fs", age) : "")
            c.info = "\(f.string(from: Date()))  #\(frames)  \(frameInfo)"
            return c
        }
    }

    // MARK: actions

    func startCapture() {
        let picker = SCContentSharingPicker.shared
        picker.add(self)
        var cfg = SCContentSharingPickerConfiguration()
        cfg.showsMicrophoneControl = false
        picker.defaultConfiguration = cfg
        picker.isActive = true
        log("picker present (available=\(picker.isAvailable))")
        picker.present()
    }

    func stopCapture() {
        guard let s = stream else { return }
        Task {
            do { try await s.stopCapture() } catch { log("stopCapture error: \(error)") }
            log("capture stopped")
            await MainActor.run { self.stream = nil; self.status = "Đã dừng chụp" }
        }
    }

    func startPiP() { pip.start() }

    func requestSave() { withLock { wantSave = true } }

    // MARK: SCContentSharingPickerObserver

    func contentSharingPicker(
        _ picker: SCContentSharingPicker, didUpdateWith filter: SCContentFilter, for stream: SCStream?
    ) {
        log("picker: đã chọn nội dung (stream có sẵn=\(stream != nil))")
        if let stream {
            stream.updateContentFilter(filter) { err in log("updateContentFilter: \(String(describing: err))") }
            return
        }
        Task { await self.startStream(filter) }
    }

    func contentSharingPicker(_ picker: SCContentSharingPicker, didCancelFor stream: SCStream?) {
        log("picker: hủy")
    }

    func contentSharingPickerStartDidFailWithError(_ error: Error) {
        log("picker lỗi: \(error)")
        DispatchQueue.main.async { self.status = "Picker lỗi: \(error.localizedDescription)" }
    }

    private func startStream(_ filter: SCContentFilter) async {
        do {
            let cfg = SCStreamConfiguration()
            let s = SCStream(filter: filter, configuration: cfg, delegate: self)
            try s.addStreamOutput(self, type: .screen, sampleHandlerQueue: frameQ)
            try await s.startCapture()
            log("SCStream started")
            await MainActor.run { self.stream = s; self.status = "Đang chụp màn hình" }
        } catch {
            log("startStream error: \(error)")
            await MainActor.run { self.status = "Lỗi chụp: \(error.localizedDescription)" }
        }
    }

    // MARK: SCStreamDelegate

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        log("stream stopped with error: \(error)")
        DispatchQueue.main.async { self.status = "Stream dừng: \(error.localizedDescription)"; self.stream = nil }
    }

    // MARK: SCStreamOutput (frameQ)

    func stream(_ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .screen, let pb = sampleBuffer.imageBuffer else { return }
        let now = CACurrentMediaTime()
        frames += 1
        winFrames += 1
        withLock { lastFrameAt = now }
        if !loggedDims {
            loggedDims = true
            log("frame đầu: \(CVPixelBufferGetWidth(pb))x\(CVPixelBufferGetHeight(pb)) fmt=\(CVPixelBufferGetPixelFormatType(pb))")
        }
        if now - winStart >= 2 {
            let f = Double(winFrames) / (now - winStart)
            let n = frames
            winFrames = 0
            winStart = now
            DispatchQueue.main.async { self.fps = f; self.frameCount = n }
            if n % 300 < Int(f * 2) + 1 { log(String(format: "capture alive: %d frames, %.1f fps", n, f)) }
        }
        if withLock({ let w = wantSave; wantSave = false; return w }) { saveFrame(pb) }

        if now - lastOCR >= 0.33 && !ocrBusy {
            lastOCR = now
            ocrBusy = true
            let t = now - t0
            ocrQ.async {
                self.runOCR(pb, t: t)
                self.frameQ.async { self.ocrBusy = false }
            }
        }
    }

    private func saveFrame(_ pb: CVPixelBuffer) {
        let ci = CIImage(cvPixelBuffer: pb)
        guard let cg = ciContext.createCGImage(ci, from: ci.extent),
              let data = UIImage(cgImage: cg).pngData() else { log("save frame failed"); return }
        let f = DateFormatter()
        f.dateFormat = "HHmmss"
        let url = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("frame-\(f.string(from: Date())).png")
        do { try data.write(to: url); log("đã lưu \(url.lastPathComponent) (\(cg.width)x\(cg.height))") }
        catch { log("save frame error: \(error)") }
    }

    // MARK: OCR (ocrQ)

    private func visionOrientation(w: Int, h: Int) -> CGImagePropertyOrientation {
        switch withLock({ orientationRaw }) {
        case 1: return .up
        case 2: return .left
        case 3: return .right
        case 4: return .down
        default: return w >= h ? .up : .left
        }
    }

    /// Vision dùng gốc dưới-trái.
    private static func visionRect(_ r: CGRect) -> CGRect {
        CGRect(x: r.minX, y: 1 - r.maxY, width: r.width, height: r.height)
    }

    private static func makeRequest(_ roi: CGRect, correction: Bool) -> VNRecognizeTextRequest {
        let r = VNRecognizeTextRequest()
        r.recognitionLevel = .accurate
        r.recognitionLanguages = ["en-US"]
        r.usesLanguageCorrection = correction
        r.regionOfInterest = visionRect(roi)
        return r
    }

    private static func joined(_ obs: [VNRecognizedTextObservation]?) -> String {
        guard let obs else { return "" }
        let sorted = obs.sorted {
            abs($0.boundingBox.midY - $1.boundingBox.midY) > 0.02
                ? $0.boundingBox.midY > $1.boundingBox.midY
                : $0.boundingBox.minX < $1.boundingBox.minX
        }
        return sorted.compactMap { o -> String? in
            guard let c = o.topCandidates(1).first, c.confidence >= 0.3 else { return nil }
            return c.string
        }.joined(separator: " ")
    }

    private func runOCR(_ pb: CVPixelBuffer, t: Double) {
        let orient = visionOrientation(w: CVPixelBufferGetWidth(pb), h: CVPixelBufferGetHeight(pb))
        let textReq = Self.makeRequest(Self.textROI, correction: true)
        let nameReq = Self.makeRequest(Self.nameROI, correction: false)
        let handler = VNImageRequestHandler(cvPixelBuffer: pb, orientation: orient, options: [:])
        do { try handler.perform([textReq, nameReq]) } catch { log("vision error: \(error)"); return }
        let text = DialogueTracker.clean(Self.joined(textReq.results))
        let name = DialogueTracker.clean(Self.joined(nameReq.results))
        ocrRuns += 1
        if ocrRuns % 30 == 1 { log("ocr#\(ocrRuns) [\(name)] \(text.prefix(60))") }
        DispatchQueue.main.async { self.rawOCR = name.isEmpty ? text : "[\(name)] \(text)" }

        guard let ev = tracker.feed(text: text, name: name, t: t) else { return }
        AppLog.shared.event(ev.json)
        if ev.type == "new_line" {
            withLock { snap.who = ev.character; snap.en = ev.text; snap.vi = "" }
            DispatchQueue.main.async { self.who = ev.character; self.en = ev.text; self.vi = "" }
            let cont = withLock { translateCont }
            if let cont { cont.yield(ev.text) } else { log("translator chưa sẵn sàng") }
        }
    }

    // MARK: Translation

    func runTranslator(_ session: TranslationSession) async {
        log("translator: bắt đầu")
        do {
            try await session.prepareTranslation()
            log("translator: gói ngôn ngữ sẵn sàng")
        } catch { log("translator prepare error: \(error)") }
        let stream = AsyncStream<String> { c in self.withLock { self.translateCont = c } }
        for await text in stream {
            let start = CACurrentMediaTime()
            do {
                let r = try await session.translate(text)
                let vi = r.targetText
                log(String(format: "dịch %.2fs: %@", CACurrentMediaTime() - start, vi))
                withLock { if snap.en == text { snap.vi = vi } }
                await MainActor.run { if self.en == text { self.vi = vi } }
            } catch { log("translate error: \(error)") }
        }
        withLock { translateCont = nil }
        log("translator: kết thúc")
    }
}
