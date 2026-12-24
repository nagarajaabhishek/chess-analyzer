import UIKit

/// Draws a position as one picture, so tinted and clear home screens treat the board as a whole.
enum BoardImage {
    static func draw(fen: String, fromBlack: Bool, side: CGFloat = 132) -> UIImage {
        let rows = fen.prefix { $0 != " " }.split(separator: "/", omittingEmptySubsequences: false)
        let square = side / 8
        let format = UIGraphicsImageRendererFormat()
        format.scale = 3
        format.opaque = true
        return UIGraphicsImageRenderer(size: CGSize(width: side, height: side), format: format).image { context in
            for row in 0..<8 {
                for column in 0..<8 {
                    ((row + column).isMultiple(of: 2) ? light : dark).setFill()
                    context.fill(CGRect(x: CGFloat(column) * square, y: CGFloat(row) * square, width: square, height: square))
                }
            }
            for (row, pieces) in rows.prefix(8).enumerated() {
                var column = 0
                for piece in pieces {
                    if let empty = piece.wholeNumberValue { column += empty; continue }
                    guard column < 8 else { break }
                    let x = CGFloat(fromBlack ? 7 - column : column) * square
                    let y = CGFloat(fromBlack ? 7 - row : row) * square
                    UIImage(named: (piece.isUppercase ? "w" : "b") + piece.uppercased())?
                        .draw(in: CGRect(x: x, y: y, width: square, height: square))
                    column += 1
                }
            }
        }
    }

    private static let light = UIColor(red: 0xF0 / 255, green: 0xD9 / 255, blue: 0xB5 / 255, alpha: 1)
    private static let dark = UIColor(red: 0xB5 / 255, green: 0x88 / 255, blue: 0x63 / 255, alpha: 1)
}
