import CoreGraphics
import FreefallUI
import Testing

@Test func theSharedCloudFillsItsBox() {
    let rect = CGRect(x: 10, y: 4, width: 100, height: 60)
    let box = cloudPath(in: rect).boundingBoxOfPath

    #expect(abs(box.minX - rect.minX) < 0.5)
    #expect(abs(box.minY - rect.minY) < 0.5)
    #expect(abs(box.width - rect.width) < 0.5)
    #expect(abs(box.height - rect.height) < 0.5)
}

@Test func theCloudKeepsTheBrandProportions() {
    #expect(CloudBrand.aspectRatio > 0.6)
    #expect(CloudBrand.aspectRatio < 0.75)
}
