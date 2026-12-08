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

    /// Answers the location prompt if the screen asks for it. Declining keeps later tests on the sample trip.
    private func answerLocationPrompt() {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        for label in ["Don’t Allow", "Don't Allow", "عدم السماح"] {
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
        answerLocationPrompt()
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

/// The Fastest / Fewest changes switch must always visibly answer.
final class RoutePreferenceUITests: XCTestCase {
    func testSwitchExplainsWhenBothOptionsGiveTheSameRoute() {
        continueAfterFailure = false
        let app = XCUIApplication()
        app.launchArguments += ["-AppleLanguages", "(en)", "-AppleLocale", "en_SA", "-plan.preference", "fastest"]
        app.launch()
        // Sample trip airport T1-2 → Qasr Al Hokm: one change at KAFD either way.
        // The screen scrolls to the result on launch, so the switch starts above the fold.
        let picker = app.segmentedControls["route.preference"]
        var tries = 0
        while !(picker.exists && picker.isHittable) && tries < 6 { app.swipeDown(); tries += 1 }
        XCTAssertTrue(picker.waitForExistence(timeout: 8), "no route switch on screen: \(screenTree(app))")
        let fewest = picker.buttons.element(boundBy: 1)
        fewest.tap()
        XCTAssertTrue(fewest.isSelected)
        XCTAssertTrue(app.descendants(matching: .any)["route.same"].waitForExistence(timeout: 3),
                      "no same-route note: \(screenTree(app))")
        picker.buttons.element(boundBy: 0).tap()
        XCTAssertEqual(app.state, .runningForeground)
    }

    /// The element tree on one line, so it survives the CI log filter (which keeps only "error:" lines).
    private func screenTree(_ app: XCUIApplication) -> String {
        app.debugDescription.split(separator: "\n")
            .filter { $0.contains("Button") || $0.contains("Segmented") || $0.contains("StaticText") || $0.contains("Alert") || $0.contains("NavigationBar") }
            .prefix(60).map { $0.trimmingCharacters(in: .whitespaces) }.joined(separator: " | ")
    }
}
