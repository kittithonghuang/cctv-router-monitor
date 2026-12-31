import SwiftUI
import AVFoundation

struct QRScannerSheet: View {
    let theme: ThemeTokens
    let onScanned: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var torchOn = false
    @State private var permissionDenied = false

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()

            if permissionDenied {
                VStack(spacing: 16) {
                    Image(systemName: "camera.fill")
                        .font(.system(size: 44))
                        .foregroundColor(theme.accentHighlight)
                    Text("ยังไม่ได้อนุญาตให้ใช้กล้อง")
                        .font(.headline)
                        .foregroundColor(.white)
                    Text("เปิดการตั้งค่า iOS → CCTV บ้าน → เปิดสิทธิ์กล้อง เพื่อสแกน QR Code จากหน้าจอคอมค่ะ")
                        .font(.subheadline)
                        .foregroundColor(.gray)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 28)
                    Button("ปิดหน้าต่าง") { dismiss() }
                        .font(.headline)
                        .padding(.horizontal, 24)
                        .padding(.vertical, 12)
                        .background(theme.accentBg)
                        .foregroundColor(.white)
                        .cornerRadius(12)
                }
            } else {
                QRCameraRepresentable(torchOn: $torchOn, onScanned: { code in
                    onScanned(code)
                    dismiss()
                }, onDenied: {
                    permissionDenied = true
                })
                .ignoresSafeArea()

                VStack {
                    HStack {
                        Button(action: { dismiss() }) {
                            Label("ปิด", systemImage: "xmark")
                                .font(.subheadline.bold())
                                .padding(.horizontal, 14)
                                .padding(.vertical, 9)
                                .background(Color.black.opacity(0.65))
                                .foregroundColor(.white)
                                .clipShape(Capsule())
                        }
                        Spacer()
                        Button(action: { torchOn.toggle() }) {
                            Image(systemName: torchOn ? "flashlight.on.fill" : "flashlight.off.fill")
                                .font(.title3)
                                .frame(width: 44, height: 44)
                                .background(Color.black.opacity(0.65))
                                .foregroundColor(torchOn ? .yellow : .white)
                                .clipShape(Circle())
                        }
                    }
                    .padding(.horizontal, 18)
                    .padding(.top, 16)

                    Spacer()

                    RoundedRectangle(cornerRadius: 22)
                        .stroke(Color(hex: 0x38BDF8), lineWidth: 3)
                        .frame(width: 248, height: 248)
                        .shadow(color: Color(hex: 0x0284C7).opacity(0.7), radius: 14)

                    Text("ส่อง QR Code ด้านขวาในหน้าต่าง 'เปิดดูบนมือถือ' บนคอม")
                        .font(.subheadline.bold())
                        .foregroundColor(.white)
                        .multilineTextAlignment(.center)
                        .padding(.horizontal, 20)
                        .padding(.vertical, 10)
                        .background(Color.black.opacity(0.68))
                        .cornerRadius(14)
                        .padding(.top, 20)

                    Spacer()
                }
            }
        }
    }
}

private struct QRCameraRepresentable: UIViewControllerRepresentable {
    @Binding var torchOn: Bool
    let onScanned: (String) -> Void
    let onDenied: () -> Void

    func makeUIViewController(context: Context) -> QRCameraViewController {
        let vc = QRCameraViewController()
        vc.onScanned = onScanned
        vc.onDenied = onDenied
        return vc
    }

    func updateUIViewController(_ uiViewController: QRCameraViewController, context: Context) {
        uiViewController.setTorch(torchOn)
    }
}

private final class QRCameraViewController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    var onScanned: ((String) -> Void)?
    var onDenied: (() -> Void)?

    private let session = AVCaptureSession()
    private var previewLayer: AVCaptureVideoPreviewLayer?
    private var didEmit = false

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black

        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            setupCapture()
        case .notDetermined:
            AVCaptureDevice.requestAccess(for: .video) { [weak self] granted in
                DispatchQueue.main.async {
                    if granted { self?.setupCapture() }
                    else { self?.onDenied?() }
                }
            }
        default:
            DispatchQueue.main.async { [weak self] in self?.onDenied?() }
        }
    }

    private func setupCapture() {
        guard let device = AVCaptureDevice.default(for: .video),
              let input = try? AVCaptureDeviceInput(device: device),
              session.canAddInput(input) else {
            onDenied?()
            return
        }
        session.addInput(input)

        let output = AVCaptureMetadataOutput()
        if session.canAddOutput(output) {
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: DispatchQueue.main)
            output.metadataObjectTypes = [.qr]
        }

        let layer = AVCaptureVideoPreviewLayer(session: session)
        layer.videoGravity = .resizeAspectFill
        layer.frame = view.bounds
        view.layer.addSublayer(layer)
        previewLayer = layer

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            self?.session.startRunning()
        }
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        previewLayer?.frame = view.bounds
    }

    override func viewWillDisappear(_ animated: Bool) {
        super.viewWillDisappear(animated)
        setTorch(false)
        if session.isRunning {
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                self?.session.stopRunning()
            }
        }
    }

    func setTorch(_ on: Bool) {
        guard let dev = AVCaptureDevice.default(for: .video), dev.hasTorch else { return }
        try? dev.lockForConfiguration()
        dev.torchMode = on ? .on : .off
        dev.unlockForConfiguration()
    }

    func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput metadataObjects: [AVMetadataObject], from connection: AVCaptureConnection) {
        guard !didEmit,
              let obj = metadataObjects.first as? AVMetadataMachineReadableCodeObject,
              let val = obj.stringValue, !val.isEmpty else { return }
        didEmit = true
        UINotificationFeedbackGenerator().notificationOccurred(.success)
        session.stopRunning()
        onScanned?(val)
    }
}
