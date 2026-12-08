import XCTest

/// Smoke tests for the screens a rider opens from the trip screen: each must open and stay open.
/// The app starts on the sample trip (airport T1-2 → Qasr Al Hokm), so a journey is drawn on both maps.
final class MapScreensUITests: XCTestCase {
    private var app: XCUIApplication!

    override func setUp() {
        continueAfterFailure = false
        app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages", "(ar)", "-AppleLocale", "ar_SA"]
        app.launch()
    }

    /// Scrolls the trip screen until the row is on screen, then taps it.
    private func open(_ id: String) {
        let row = app.buttons[id]
        var tries = 0
        while !(row.exists && row.isHittable) && tries < 8 { app.swipeUp(); tries += 1 }
        XCTAssertTrue(row.waitForExistence(timeout: 5), "\(id) not found")
        row.tap()
    }

    /// Answers the location prompt if the screen asks for it.
    private func allowLocationIfAsked() {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        for label in ["Allow While Using App", "السماح أثناء استخدام التطبيق", "Allow Once", "السماح مرة واحدة"] {
            let b = springboard.buttons[label]
            if b.waitForExistence(timeout: 2) { b.tap(); return }
        }
    }

    private func assertStillRunning(_ screen: String) {
        // Give the map time to draw every station and the route.
        let alive = expectation(description: "settle"); alive.isInverted = true
        wait(for: [alive], timeout: 4)
        XCTAssertEqual(app.state, .runningForeground, "the app quit on \(screen)")
    }

    func testCityMapOpensAndStays() {
        open("map.city")
        allowLocationIfAsked()
        assertStillRunning("city map")
        XCTAssertTrue(app.navigationBars.firstMatch.exists)
    }

    func testLineDiagramOpensZoomsAndStays() {
        open("map.schematic")
        assertStillRunning("line diagram")
        let plus = app.buttons["map.zoomIn"]
        if plus.waitForExistence(timeout: 3) { plus.tap(); plus.tap() }
        assertStillRunning("line diagram after zoom")
    }
}
