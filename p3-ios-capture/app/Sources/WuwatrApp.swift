import SwiftUI
import Translation
import UIKit

@main
struct WuwatrApp: App {
    @StateObject private var model = CaptureModel()

    var body: some Scene {
        WindowGroup { ContentView(model: model) }
    }
}

struct PiPHost: UIViewRepresentable {
    let view: UIView
    func makeUIView(context: Context) -> UIView { view }
    func updateUIView(_ uiView: UIView, context: Context) {}
}

struct ContentView: View {
    @ObservedObject var model: CaptureModel

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("wuwatr · P3").font(.title2.bold())
                PiPHost(view: model.pip.view)
                    .aspectRatio(1280.0 / 400.0, contentMode: .fit)
                    .clipShape(RoundedRectangle(cornerRadius: 8))

                Text(model.status).font(.headline)
                Text(model.pipState)
                Text(String(format: "%.1f fps · %d frame", model.fps, model.frameCount))
                    .font(.system(.body, design: .monospaced))

                Button("1 · Bắt đầu chụp màn hình") { model.startCapture() }
                    .buttonStyle(.borderedProminent)
                Button("2 · Bật / tắt PiP") { model.startPiP() }
                    .buttonStyle(.borderedProminent)
                HStack {
                    Button("Lưu 1 frame") { model.requestSave() }
                    Button("Dừng chụp") { model.stopCapture() }
                }.buttonStyle(.bordered)

                Text("Hướng ảnh cho OCR").font(.caption)
                Picker("Hướng", selection: $model.orientation) {
                    Text("Auto").tag(0)
                    Text("0°").tag(1)
                    Text("Left").tag(2)
                    Text("Right").tag(3)
                    Text("180°").tag(4)
                }.pickerStyle(.segmented)

                Group {
                    Text("OCR: \(model.rawOCR)").font(.caption)
                    Text("EN: \(model.en)")
                    Text("VI: \(model.vi)").bold()
                }

                HStack {
                    Button("Copy log") { UIPasteboard.general.string = AppLog.shared.allText() }
                    Button("Xóa log") { AppLog.shared.clear() }
                }.buttonStyle(.bordered)

                VStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(model.logLines.suffix(100).reversed().enumerated()), id: \.offset) { _, line in
                        Text(line).font(.system(size: 11, design: .monospaced))
                    }
                }
            }
            .padding()
        }
        .translationTask(
            source: Locale.Language(identifier: "en"),
            target: Locale.Language(identifier: "vi")
        ) { session in
            await model.runTranslator(session)
        }
    }
}
