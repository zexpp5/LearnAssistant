import Foundation
import Vision

// OCR is used for the video overlay. The published caption itself comes from the app.
struct TextBox: Encodable {
    let text: String
    let rail: Bool
    let x, y, w, h: Double

    init(_ text: String, _ box: CGRect, rail: Bool = false) {
        self.rail = rail
        self.text = text
        x = box.minX
        y = 1 - box.maxY
        w = box.width
        h = box.height
    }
}

let image = FileHandle.standardInput.readDataToEndOfFile()
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["zh-Hans", "en-US"]
try VNImageRequestHandler(data: image).perform([request])
var boxes = [TextBox]()
for observation in request.results ?? [] {
    guard let line = observation.topCandidates(1).first else { continue }
    boxes.append(TextBox(line.string, observation.boundingBox))
    if line.string != "展开", let range = line.string.range(of: "展开", options: .backwards),
       let word = try line.boundingBox(for: range) {
        boxes.append(TextBox("展开", word.boundingBox))
    }
}
// A narrow crop keeps high-contrast toolbar counts separate from video subtitles.
if !CommandLine.arguments.contains("cover") {
let rail = VNRecognizeTextRequest()
rail.recognitionLevel = .accurate
rail.recognitionLanguages = ["zh-Hans", "en-US"]
rail.usesLanguageCorrection = false
rail.regionOfInterest = CGRect(x: 0.86, y: 0.17, width: 0.14, height: 0.57)
try VNImageRequestHandler(data: image).perform([rail])
for observation in rail.results ?? [] {
    if let value = observation.topCandidates(1).first {
        boxes.append(TextBox(value.string, observation.boundingBox, rail: true))
    }
}
}
FileHandle.standardOutput.write(try JSONEncoder().encode(boxes))
