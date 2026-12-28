import AVKit
import CoreMedia
import UIKit

struct PiPContent {
    var who = ""
    var en = ""
    var vi = ""
    var info = ""
}

final class PiPLayerView: UIView {
    override class var layerClass: AnyClass { AVSampleBufferDisplayLayer.self }
    var displayLayer: AVSampleBufferDisplayLayer { layer as! AVSampleBufferDisplayLayer }
}

/// PiP native: vẽ phụ đề thành CVPixelBuffer → CMSampleBuffer → AVSampleBufferDisplayLayer.
final class PiPController: NSObject, AVPictureInPictureControllerDelegate,
    AVPictureInPictureSampleBufferPlaybackDelegate
{
    let view = PiPLayerView()
    var contentProvider: (() -> PiPContent)?
    var onState: ((String) -> Void)?

    private var pip: AVPictureInPictureController?
    private let q = DispatchQueue(label: "wuwatr.pip")
    private var timer: DispatchSourceTimer?
    private let w = 1280, h = 400
    private var rendered = 0

    func setup() {
        view.backgroundColor = .black
        view.displayLayer.videoGravity = .resizeAspect
        let src = AVPictureInPictureController.ContentSource(
            sampleBufferDisplayLayer: view.displayLayer, playbackDelegate: self)
        let c = AVPictureInPictureController(contentSource: src)
        c.delegate = self
        c.canStartPictureInPictureAutomaticallyFromInline = true
        c.requiresLinearPlayback = true
        pip = c
        log("PiP supported=\(AVPictureInPictureController.isPictureInPictureSupported())")

        let t = DispatchSource.makeTimerSource(queue: q)
        t.schedule(deadline: .now(), repeating: .milliseconds(500))
        t.setEventHandler { [weak self] in self?.renderFrame() }
        t.resume()
        timer = t
    }

    func start() {
        guard let pip else { return }
        log("PiP start: possible=\(pip.isPictureInPicturePossible)")
        if pip.isPictureInPictureActive { pip.stopPictureInPicture() } else { pip.startPictureInPicture() }
    }

    // MARK: render

    private func renderFrame() {
        guard let content = contentProvider?(),
              let pb = makePixelBuffer(content),
              let sb = makeSampleBuffer(pb) else { return }
        rendered += 1
        DispatchQueue.main.async {
            let r = self.view.displayLayer.sampleBufferRenderer
            if r.status == .failed {
                log("PiP renderer failed: \(String(describing: r.error)) → flush")
                r.flush()
            }
            r.enqueue(sb)
        }
    }

    private func makePixelBuffer(_ c: PiPContent) -> CVPixelBuffer? {
        var pbOut: CVPixelBuffer?
        let attrs: [CFString: Any] = [
            kCVPixelBufferIOSurfacePropertiesKey: [:] as CFDictionary,
            kCVPixelBufferCGImageCompatibilityKey: true,
            kCVPixelBufferCGBitmapContextCompatibilityKey: true,
        ]
        CVPixelBufferCreate(kCFAllocatorDefault, w, h, kCVPixelFormatType_32BGRA, attrs as CFDictionary, &pbOut)
        guard let pb = pbOut else { return nil }
        CVPixelBufferLockBaseAddress(pb, [])
        defer { CVPixelBufferUnlockBaseAddress(pb, []) }
        guard let ctx = CGContext(
            data: CVPixelBufferGetBaseAddress(pb), width: w, height: h, bitsPerComponent: 8,
            bytesPerRow: CVPixelBufferGetBytesPerRow(pb), space: CGColorSpaceCreateDeviceRGB(),
            bitmapInfo: CGImageAlphaInfo.premultipliedFirst.rawValue | CGBitmapInfo.byteOrder32Little.rawValue)
        else { return nil }
        ctx.translateBy(x: 0, y: CGFloat(h))
        ctx.scaleBy(x: 1, y: -1)
        UIGraphicsPushContext(ctx)
        UIColor(white: 0.07, alpha: 1).setFill()
        UIRectFill(CGRect(x: 0, y: 0, width: w, height: h))

        let para = NSMutableParagraphStyle()
        para.lineBreakMode = .byWordWrapping
        let pad: CGFloat = 36
        let width = CGFloat(w) - 2 * pad

        let head = (c.who.isEmpty ? "" : c.who + "   ") + c.info
        (head as NSString).draw(in: CGRect(x: pad, y: 18, width: width, height: 40), withAttributes: [
            .font: UIFont.systemFont(ofSize: 28, weight: .semibold),
            .foregroundColor: UIColor(red: 0.95, green: 0.8, blue: 0.45, alpha: 1),
        ])
        let main = c.vi.isEmpty ? (c.en.isEmpty ? "Chờ thoại…" : c.en) : c.vi
        (main as NSString).draw(in: CGRect(x: pad, y: 70, width: width, height: 210), withAttributes: [
            .font: UIFont.systemFont(ofSize: 46, weight: .bold),
            .foregroundColor: UIColor.white, .paragraphStyle: para,
        ])
        if !c.vi.isEmpty {
            (c.en as NSString).draw(in: CGRect(x: pad, y: 285, width: width, height: 100), withAttributes: [
                .font: UIFont.systemFont(ofSize: 28),
                .foregroundColor: UIColor(white: 0.65, alpha: 1), .paragraphStyle: para,
            ])
        }
        UIGraphicsPopContext()
        return pb
    }

    private func makeSampleBuffer(_ pb: CVPixelBuffer) -> CMSampleBuffer? {
        var fmt: CMVideoFormatDescription?
        CMVideoFormatDescriptionCreateForImageBuffer(
            allocator: kCFAllocatorDefault, imageBuffer: pb, formatDescriptionOut: &fmt)
        guard let fmt else { return nil }
        var timing = CMSampleTimingInfo(
            duration: CMTime(value: 1, timescale: 2),
            presentationTimeStamp: CMClockGetTime(CMClockGetHostTimeClock()),
            decodeTimeStamp: .invalid)
        var sbOut: CMSampleBuffer?
        CMSampleBufferCreateReadyWithImageBuffer(
            allocator: kCFAllocatorDefault, imageBuffer: pb, formatDescription: fmt,
            sampleTiming: &timing, sampleBufferOut: &sbOut)
        guard let sb = sbOut else { return nil }
        if let arr = CMSampleBufferGetSampleAttachmentsArray(sb, createIfNecessary: true),
           CFArrayGetCount(arr) > 0
        {
            let dict = unsafeBitCast(CFArrayGetValueAtIndex(arr, 0), to: CFMutableDictionary.self)
            CFDictionarySetValue(
                dict,
                Unmanaged.passUnretained(kCMSampleAttachmentKey_DisplayImmediately).toOpaque(),
                Unmanaged.passUnretained(kCFBooleanTrue).toOpaque())
        }
        return sb
    }

    // MARK: AVPictureInPictureSampleBufferPlaybackDelegate

    func pictureInPictureController(_ c: AVPictureInPictureController, setPlaying playing: Bool) {
        log("PiP setPlaying \(playing)")
    }

    func pictureInPictureControllerTimeRangeForPlayback(_ c: AVPictureInPictureController) -> CMTimeRange {
        CMTimeRange(start: .negativeInfinity, duration: .positiveInfinity)
    }

    func pictureInPictureControllerIsPlaybackPaused(_ c: AVPictureInPictureController) -> Bool { false }

    func pictureInPictureController(
        _ c: AVPictureInPictureController, didTransitionToRenderSize newRenderSize: CMVideoDimensions
    ) {
        log("PiP render size \(newRenderSize.width)x\(newRenderSize.height)")
    }

    func pictureInPictureController(
        _ c: AVPictureInPictureController, skipByInterval skipInterval: CMTime,
        completion completionHandler: @escaping () -> Void
    ) { completionHandler() }

    // MARK: AVPictureInPictureControllerDelegate

    func pictureInPictureControllerDidStartPictureInPicture(_ c: AVPictureInPictureController) {
        log("PiP did start"); onState?("PiP: đang bật")
    }

    func pictureInPictureControllerDidStopPictureInPicture(_ c: AVPictureInPictureController) {
        log("PiP did stop"); onState?("PiP: tắt")
    }

    func pictureInPictureController(
        _ c: AVPictureInPictureController, failedToStartPictureInPictureWithError error: Error
    ) {
        log("PiP failed: \(error)"); onState?("PiP lỗi: \(error.localizedDescription)")
    }
}
