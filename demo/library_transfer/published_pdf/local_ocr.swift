import Foundation
import ImageIO
import Vision

struct OCRLine: Encodable {
    let text: String
    let x: Double
    let y: Double
    let w: Double
    let h: Double
    let confidence: Float
}

let encoder = JSONEncoder()
encoder.outputFormatting = [.sortedKeys]
for path in CommandLine.arguments.dropFirst() {
    do {
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["en-US"]
        request.usesLanguageCorrection = true
        let handler = VNImageRequestHandler(url: URL(fileURLWithPath: path))
        try handler.perform([request])
        let lines: [OCRLine] = (request.results ?? []).compactMap { item in
            guard let recognized = item.topCandidates(1).first else { return nil }
            let rect = item.boundingBox
            return OCRLine(text: recognized.string, x: rect.minX, y: 1-rect.maxY,
                           w: rect.width, h: rect.height, confidence: recognized.confidence)
        }
        print(String(decoding: try encoder.encode(lines), as: UTF8.self))
    } catch {
        FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
        exit(1)
    }
}
