import AppKit
import Foundation

struct Phrase: Codable {
    let start: Double
    let end: Double
    let text: String
    let file: String
}

struct ClipOverlaySpec: Codable {
    let id: String
    let brand: String
    let title: String
    let footer: String
    let chromeFile: String
    let phrases: [Phrase]
}

let W: CGFloat = 1080
let H: CGFloat = 1920

func savePNG(_ image: NSImage, to path: String) throws {
    guard let tiff = image.tiffRepresentation,
          let rep = NSBitmapImageRep(data: tiff),
          let png = rep.representation(using: .png, properties: [:]) else {
        throw NSError(domain: "Overlay", code: 1, userInfo: [NSLocalizedDescriptionKey: "Failed to encode PNG"])
    }
    try png.write(to: URL(fileURLWithPath: path))
}

func makeImage(_ draw: () -> Void) -> NSImage {
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: Int(W),
        pixelsHigh: Int(H),
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0,
        bitsPerPixel: 0
    )!
    rep.size = NSSize(width: W, height: H)
    NSGraphicsContext.saveGraphicsState()
    let ctx = NSGraphicsContext(bitmapImageRep: rep)!
    NSGraphicsContext.current = ctx
    NSColor.clear.setFill()
    NSRect(x: 0, y: 0, width: W, height: H).fill()
    draw()
    NSGraphicsContext.restoreGraphicsState()
    let img = NSImage(size: NSSize(width: W, height: H))
    img.addRepresentation(rep)
    return img
}

let args = CommandLine.arguments
guard args.count >= 2 else {
    fputs("Usage: make_overlays.swift <spec.json>\n", stderr)
    exit(1)
}
let specData = try Data(contentsOf: URL(fileURLWithPath: args[1]))
let specs = try JSONDecoder().decode([ClipOverlaySpec].self, from: specData)

let cream = NSColor(calibratedRed: 0.96, green: 0.93, blue: 0.87, alpha: 0.94)
let amber = NSColor(calibratedRed: 0.85, green: 0.64, blue: 0.30, alpha: 0.95)
let softWhite = NSColor(calibratedRed: 1.0, green: 1.0, blue: 1.0, alpha: 0.98)
let mutedCream = NSColor(calibratedRed: 0.90, green: 0.86, blue: 0.78, alpha: 0.88)

let centerStyle = NSMutableParagraphStyle()
centerStyle.alignment = .center
centerStyle.lineSpacing = 12

for spec in specs {
    let trimmedBrand = spec.brand.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !trimmedBrand.isEmpty else {
        fputs("ERROR: Empty brand for clip \(spec.id)\n", stderr)
        exit(2)
    }

    let chrome = makeImage {
        let shadow = NSShadow()
        shadow.shadowColor = NSColor(calibratedWhite: 0, alpha: 0.65)
        shadow.shadowBlurRadius = 10
        shadow.shadowOffset = NSSize(width: 0, height: -2)

        let brandFont = NSFont(name: "HelveticaNeue-Bold", size: 28) ?? NSFont.boldSystemFont(ofSize: 28)
        let brandAttrs: [NSAttributedString.Key: Any] = [
            .font: brandFont,
            .foregroundColor: amber,
            .kern: 5.5,
            .paragraphStyle: centerStyle,
            .shadow: shadow
        ]
        NSAttributedString(string: trimmedBrand.uppercased(), attributes: brandAttrs)
            .draw(in: NSRect(x: 80, y: H - 235, width: W - 160, height: 48))

        amber.withAlphaComponent(0.70).setFill()
        NSBezierPath(roundedRect: NSRect(x: (W - 64) / 2, y: H - 252, width: 64, height: 3), xRadius: 1.5, yRadius: 1.5).fill()

        let epFont = NSFont(name: "Georgia-Italic", size: 42) ?? NSFont.systemFont(ofSize: 42)
        let epAttrs: [NSAttributedString.Key: Any] = [
            .font: epFont,
            .foregroundColor: cream,
            .paragraphStyle: centerStyle,
            .shadow: shadow
        ]
        NSAttributedString(string: spec.title, attributes: epAttrs)
            .draw(in: NSRect(x: 90, y: H - 335, width: W - 180, height: 70))

        let footFont = NSFont(name: "HelveticaNeue-Medium", size: 28) ?? NSFont.systemFont(ofSize: 28)
        let footAttrs: [NSAttributedString.Key: Any] = [
            .font: footFont,
            .foregroundColor: mutedCream,
            .kern: 0.8,
            .paragraphStyle: centerStyle,
            .shadow: shadow
        ]
        NSAttributedString(string: spec.footer, attributes: footAttrs)
            .draw(in: NSRect(x: 90, y: 205, width: W - 180, height: 48))
    }
    try savePNG(chrome, to: spec.chromeFile)

    let capFont = NSFont(name: "HelveticaNeue-Bold", size: 58) ?? NSFont.boldSystemFont(ofSize: 58)
    for ph in spec.phrases {
        let img = makeImage {
            let shadow = NSShadow()
            shadow.shadowColor = NSColor(calibratedWhite: 0, alpha: 0.78)
            shadow.shadowBlurRadius = 16
            shadow.shadowOffset = NSSize(width: 0, height: -4)

            let attrs: [NSAttributedString.Key: Any] = [
                .font: capFont,
                .foregroundColor: softWhite,
                .paragraphStyle: centerStyle,
                .shadow: shadow
            ]
            let attrStr = NSAttributedString(string: ph.text, attributes: attrs)
            let maxW: CGFloat = W - 170
            let bounds = attrStr.boundingRect(
                with: NSSize(width: maxW, height: 600),
                options: [.usesLineFragmentOrigin, .usesFontLeading]
            )
            let drawH = ceil(bounds.height) + 12
            let drawY = (H - drawH) / 2.0 + 30.0
            let pillPadX: CGFloat = 34
            let pillPadY: CGFloat = 24
            let pillW = min(W - 100, ceil(bounds.width) + pillPadX * 2)
            let pillH = drawH + pillPadY * 2
            let pillRect = NSRect(x: (W - pillW) / 2.0, y: drawY - pillPadY, width: pillW, height: pillH)
            NSColor(calibratedWhite: 0.05, alpha: 0.42).setFill()
            NSBezierPath(roundedRect: pillRect, xRadius: 24, yRadius: 24).fill()

            attrStr.draw(in: NSRect(x: (W - maxW) / 2.0, y: drawY, width: maxW, height: drawH))
        }
        try savePNG(img, to: ph.file)
    }
    print("Overlays ready for clip \(spec.id) [\(trimmedBrand)]: \(spec.phrases.count) captions")
}
