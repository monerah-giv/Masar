import SwiftUI

/// Schematic network map drawn from the coordinates in network.json, with the current journey highlighted.
///
/// Every station gets a dot and, wherever there is room, its name. Names are placed one by one, most
/// important first (the trip, interchanges, terminals), trying several spots around the station
/// (slanted along horizontal stretches, beside or above/below elsewhere) and keeping the first spot that
/// does not cover another line, station or name. Zooming in makes room for more names.
struct NetworkMapView: View {
    @Environment(MetroNetwork.self) private var network
    let journey: Journey?

    @State private var scale: CGFloat = 0           // 0 until the first layout picks a readable default
    @State private var pinchStart: CGFloat?
    @State private var picked: Station?
    @State private var viewWidth: CGFloat = 390

    /// Canvas units. The network spans x 40…960, y 30…940; the offset and extra size leave room for names.
    private static let offset = CGPoint(x: 30, y: 60)
    private static let canvas = CGSize(width: 1130, height: 1040)
    private static let maxScale: CGFloat = 2.4

    private var fitScale: CGFloat { max(0.3, viewWidth / Self.canvas.width) }
    private var defaultScale: CGFloat { max(0.82, fitScale) }

    var body: some View {
        GeometryReader { geo in
            let s = scale > 0 ? scale : max(0.82, geo.size.width / Self.canvas.width)
            ScrollViewReader { proxy in
                ScrollView([.horizontal, .vertical]) {
                    ZStack(alignment: .topLeading) {
                        Canvas { ctx, _ in draw(&ctx, scale: s) }
                            .frame(width: Self.canvas.width * s, height: Self.canvas.height * s)
                            .accessibilityHidden(true)
                        ForEach(network.stations) { st in
                            Button { picked = st } label: { Color.clear.frame(width: 30, height: 30).contentShape(Rectangle()) }
                                .position(screen(st.id, scale: s))
                                .accessibilityLabel(L10n.stationName(st))
                        }
                        Color.clear.frame(width: 1, height: 1)
                            .position(x: focus.x * s, y: focus.y * s)
                            .id("focus")
                    }
                    .frame(width: Self.canvas.width * s, height: Self.canvas.height * s)
                }
                .simultaneousGesture(
                    MagnifyGesture()
                        .onChanged { v in
                            let base = pinchStart ?? s
                            pinchStart = base
                            scale = min(Self.maxScale, max(fitScale, base * v.magnification))
                        }
                        .onEnded { _ in pinchStart = nil }
                )
                .onAppear {
                    viewWidth = geo.size.width
                    if scale == 0 { scale = defaultScale }
                    DispatchQueue.main.async { proxy.scrollTo("focus", anchor: .center) }
                }
                .onChange(of: geo.size.width) { viewWidth = geo.size.width }
                .overlay(alignment: .bottomTrailing) { zoomControls(proxy) }
            }
        }
        .environment(\.layoutDirection, .leftToRight)
        .safeAreaInset(edge: .top, spacing: 0) { legend }
        .navigationTitle(L10n.t("map_title"))
        .navigationBarTitleDisplayMode(.inline)
        .stationActions($picked)
    }

    // MARK: chrome

    /// Line colours and names, in the reading direction of the app.
    private var legend: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 14) {
                ForEach(network.lines) { line in
                    HStack(spacing: 6) {
                        Capsule().fill(Theme.lineColor(line)).frame(width: 18, height: 6)
                        Text(L10n.lineName(line.id)).font(.caption.weight(.semibold))
                    }
                    .opacity(journey == nil || journey!.legs.contains { $0.line == line.id } ? 1 : 0.45)
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 8)
        }
        .background(.bar)
    }

    private func zoomControls(_ proxy: ScrollViewProxy) -> some View {
        HStack(spacing: 0) {
            Button { setScale(scale / 1.4, proxy) } label: { Image(systemName: "minus").frame(width: 44, height: 44) }
                .accessibilityIdentifier("map.zoomOut")
            Divider().frame(height: 24)
            Button { setScale(fitScale, proxy) } label: {
                Image(systemName: "arrow.down.right.and.arrow.up.left").frame(width: 44, height: 44)
            }
            .accessibilityIdentifier("map.zoomFit")
            Divider().frame(height: 24)
            Button { setScale(scale * 1.4, proxy) } label: { Image(systemName: "plus").frame(width: 44, height: 44) }
                .accessibilityIdentifier("map.zoomIn")
        }
        .font(.body.weight(.semibold))
        .background(.regularMaterial, in: Capsule())
        .padding()
    }

    private func setScale(_ v: CGFloat, _ proxy: ScrollViewProxy) {
        scale = min(Self.maxScale, max(fitScale, v))
        DispatchQueue.main.async { withAnimation(.easeOut(duration: 0.25)) { proxy.scrollTo("focus", anchor: .center) } }
    }

    // MARK: geometry

    private func screen(_ id: String, line: Int? = nil, scale s: CGFloat) -> CGPoint {
        guard let st = network.stationByID[id] else { return .zero }
        // The shared Yellow/Purple stretch: draw the two lines side by side.
        var dy: CGFloat = 0
        if let line, ["kafd", "rabi", "uthman", "sabic"].contains(id) { dy = line == 4 ? -5 : (line == 6 ? 5 : 0) }
        return CGPoint(x: (st.x + Self.offset.x) * s, y: (st.y + dy + Self.offset.y) * s)
    }

    /// Canvas point the map opens on: the middle of the trip, or the city centre.
    private var focus: CGPoint {
        let ids = journey?.legs.flatMap(\.stops) ?? []
        let pts = ids.compactMap { network.stationByID[$0] }
        guard !pts.isEmpty else { return CGPoint(x: 430 + Self.offset.x, y: 420 + Self.offset.y) }
        let xs = pts.map(\.x), ys = pts.map(\.y)
        return CGPoint(x: (xs.min()! + xs.max()!) / 2 + Self.offset.x, y: (ys.min()! + ys.max()!) / 2 + Self.offset.y)
    }

    /// True when the station sits on a level stretch of every line through it.
    private func onLevelStretch(_ id: String) -> Bool {
        guard let st = network.stationByID[id], let lines = network.linesAt[id] else { return false }
        for lid in lines {
            guard let line = network.lineByID[lid], let i = line.stations.firstIndex(of: id) else { continue }
            for j in [i - 1, i + 1] where line.stations.indices.contains(j) {
                if let n = network.stationByID[line.stations[j]], abs(n.y - st.y) > 3 { return false }
            }
        }
        return true
    }

    // MARK: drawing

    private func draw(_ ctx: inout GraphicsContext, scale s: CGFloat) {
        let routed = journey != nil
        let dim: Double = routed ? 0.3 : 1
        let keys = Set(journey?.legs.flatMap { [$0.boarding, $0.alighting] } ?? [])
        let onRoute = Set(journey?.legs.flatMap(\.stops) ?? [])
        let bg = Color(.systemBackground)
        let lineWidth = max(4, 7 * s)

        // 1. lines
        var obstacles = ObstacleGrid()
        for line in network.lines {
            var path = Path()
            var prev: CGPoint?
            for (i, id) in line.stations.enumerated() {
                let p = screen(id, line: line.id, scale: s)
                if i == 0 { path.move(to: p) } else { path.addLine(to: p) }
                if let a = prev { obstacles.addSegment(a, p, radius: lineWidth / 2 + 1, owner: nil) }
                prev = p
            }
            ctx.stroke(path, with: .color(Theme.lineColor(line).opacity(dim)),
                       style: StrokeStyle(lineWidth: lineWidth, lineCap: .round, lineJoin: .round))
        }
        if let journey {
            for leg in journey.legs {
                var path = Path()
                for (i, id) in leg.stops.enumerated() {
                    let p = screen(id, line: leg.line, scale: s)
                    if i == 0 { path.move(to: p) } else { path.addLine(to: p) }
                }
                let color = network.lineByID[leg.line].map(Theme.lineColor) ?? .gray
                ctx.stroke(path, with: .color(color), style: StrokeStyle(lineWidth: lineWidth * 1.6, lineCap: .round, lineJoin: .round))
            }
        }

        // 2. stations: a dot on every stop, a ring on interchanges, the gold-centred ring at the ends of the trip
        for st in network.stations {
            let p = screen(st.id, scale: s)
            let inTrip = onRoute.contains(st.id)
            let a: Double = routed && !inTrip ? 0.45 : 1
            if keys.contains(st.id) {
                let r = max(7, 9 * s)
                let rect = CGRect(x: p.x - r, y: p.y - r, width: r * 2, height: r * 2)
                ctx.fill(Path(ellipseIn: rect), with: .color(bg))
                ctx.stroke(Path(ellipseIn: rect), with: .color(.primary), lineWidth: max(2.5, 3.5 * s))
                if st.id == journey?.legs.last?.alighting {
                    let g = r * 0.45
                    ctx.fill(Path(ellipseIn: CGRect(x: p.x - g, y: p.y - g, width: g * 2, height: g * 2)), with: .color(Brand.gold))
                }
                obstacles.add(p, radius: r + 2, owner: st.id)
            } else if network.isInterchange(st.id) {
                let r = max(5.5, 7.5 * s)
                let rect = CGRect(x: p.x - r, y: p.y - r, width: r * 2, height: r * 2)
                ctx.fill(Path(ellipseIn: rect), with: .color(bg))
                ctx.stroke(Path(ellipseIn: rect), with: .color(Color.primary.opacity(a)), lineWidth: max(2, 2.5 * s))
                obstacles.add(p, radius: r + 2, owner: st.id)
            } else {
                let r = max(3, 3.6 * s)
                let rect = CGRect(x: p.x - r, y: p.y - r, width: r * 2, height: r * 2)
                ctx.fill(Path(ellipseIn: rect), with: .color(bg.opacity(a)))
                ctx.stroke(Path(ellipseIn: rect), with: .color(Color.primary.opacity(0.75 * a)), lineWidth: 1.5)
                obstacles.add(p, radius: r + 2, owner: st.id)
            }
        }

        // 3. names, most important first
        let terminals = Set(network.lines.flatMap { [$0.stations.first!, $0.stations.last!] })
        func rank(_ id: String) -> Int {
            if keys.contains(id) { return 0 }
            if onRoute.contains(id) { return 1 }
            if network.isInterchange(id) { return 2 }
            if terminals.contains(id) { return 3 }
            return 4
        }
        let order = network.stations.sorted { (rank($0.id), $0.id) < (rank($1.id), $1.id) }
        let roomy = s >= 0.6        // below this only the important names are tried
        for st in order {
            let r = rank(st.id)
            if !roomy && r > 3 { continue }
            let important = r <= 1
            let size: CGFloat = r == 0 ? 13 : (r <= 2 ? 11.5 : 10.5)
            let weight: Font.Weight = r == 0 ? .bold : (r <= 2 ? .semibold : .regular)
            let faded = routed && !onRoute.contains(st.id)
            let text = ctx.resolve(Text(L10n.stationName(st))
                .font(.system(size: size, weight: weight))
                .foregroundStyle(Color.primary.opacity(faded ? 0.5 : 1)))
            let size2 = text.measure(in: CGSize(width: 400, height: 100))
            let p = screen(st.id, scale: s)
            let gap: CGFloat = (keys.contains(st.id) ? 12 : 8) + 2

            var spots: [LabelSpot] = []
            if onLevelStretch(st.id) {
                spots += [LabelSpot.slanted(-40), LabelSpot.slanted(40), LabelSpot.above, LabelSpot.below]
            } else {
                // Beside the dot first; the diagonal corners suit stations on sloping stretches.
                spots += st.x > 860
                    ? [LabelSpot.left, .right, .aboveLeft, .belowLeft, .aboveRight, .belowRight, .above, .below]
                    : [LabelSpot.right, .left, .belowRight, .aboveRight, .belowLeft, .aboveLeft, .above, .below]
            }
            var best: (LabelSpot, Int)?
            for spot in spots {
                let n = obstacles.hits(spot.samples(at: p, size: size2, gap: gap), ignoring: st.id, around: p, clear: gap + 8)
                if n == 0 { best = (spot, 0); break }
                if best == nil || n < best!.1 { best = (spot, n) }
            }
            guard let pick = best, pick.1 == 0 || important || s >= 1.6 else { continue }
            let spot = pick.0
            spot.draw(text, in: &ctx, at: p, gap: gap, halo: bg)
            obstacles.addLabel(spot.samples(at: p, size: size2, gap: gap), owner: st.id)
        }
    }
}

/// Where a station name goes relative to its dot.
private enum LabelSpot {
    case right, left, above, below
    case aboveRight, belowRight, aboveLeft, belowLeft
    case slanted(Double)     // degrees; reads left-to-right, rising (negative) or falling (positive)

    /// Points covering the label's box, in screen space.
    func samples(at p: CGPoint, size: CGSize, gap: CGFloat) -> [CGPoint] {
        let w = size.width, hh = size.height / 2
        var start: CGPoint, u = CGPoint(x: 1, y: 0)
        switch self {
        case .right: start = CGPoint(x: p.x + gap, y: p.y)
        case .left: start = CGPoint(x: p.x - gap - w, y: p.y)
        case .above: start = CGPoint(x: p.x - w / 2, y: p.y - gap - hh)
        case .below: start = CGPoint(x: p.x - w / 2, y: p.y + gap + hh)
        case .aboveRight: start = CGPoint(x: p.x + gap * 0.7, y: p.y - gap * 0.7 - hh)
        case .belowRight: start = CGPoint(x: p.x + gap * 0.7, y: p.y + gap * 0.7 + hh)
        case .aboveLeft: start = CGPoint(x: p.x - gap * 0.7 - w, y: p.y - gap * 0.7 - hh)
        case .belowLeft: start = CGPoint(x: p.x - gap * 0.7 - w, y: p.y + gap * 0.7 + hh)
        case .slanted(let deg):
            let a = deg * .pi / 180
            u = CGPoint(x: cos(a), y: sin(a))
            start = CGPoint(x: p.x + u.x * gap, y: p.y + u.y * gap)
        }
        let n = CGPoint(x: -u.y, y: u.x)
        var out: [CGPoint] = []
        var t: CGFloat = 0
        while t <= w {
            for k in [-0.5 * hh, 0, 0.5 * hh] {
                out.append(CGPoint(x: start.x + u.x * t + n.x * k, y: start.y + u.y * t + n.y * k))
            }
            t += 5
        }
        return out
    }

    func draw(_ text: GraphicsContext.ResolvedText, in ctx: inout GraphicsContext, at p: CGPoint, gap: CGFloat, halo: Color) {
        ctx.drawLayer { l in
            l.addFilter(.shadow(color: halo, radius: 1.2))
            l.addFilter(.shadow(color: halo, radius: 1.2))
            switch self {
            case .right: l.draw(text, at: CGPoint(x: p.x + gap, y: p.y), anchor: .leading)
            case .left: l.draw(text, at: CGPoint(x: p.x - gap, y: p.y), anchor: .trailing)
            case .above: l.draw(text, at: CGPoint(x: p.x, y: p.y - gap), anchor: .bottom)
            case .below: l.draw(text, at: CGPoint(x: p.x, y: p.y + gap), anchor: .top)
            case .aboveRight: l.draw(text, at: CGPoint(x: p.x + gap * 0.7, y: p.y - gap * 0.7), anchor: .bottomLeading)
            case .belowRight: l.draw(text, at: CGPoint(x: p.x + gap * 0.7, y: p.y + gap * 0.7), anchor: .topLeading)
            case .aboveLeft: l.draw(text, at: CGPoint(x: p.x - gap * 0.7, y: p.y - gap * 0.7), anchor: .bottomTrailing)
            case .belowLeft: l.draw(text, at: CGPoint(x: p.x - gap * 0.7, y: p.y + gap * 0.7), anchor: .topTrailing)
            case .slanted(let deg):
                l.translateBy(x: p.x, y: p.y)
                l.rotate(by: .degrees(deg))
                l.draw(text, at: CGPoint(x: gap, y: 0), anchor: .leading)
            }
        }
    }
}

/// Things a name must not cover (line strokes, station dots, names already placed), bucketed on a grid.
private struct ObstacleGrid {
    private struct Item { let p: CGPoint; let r: CGFloat; let owner: String? }
    private var cells: [Int: [Item]] = [:]
    private let cell: CGFloat = 16

    private func key(_ x: Int, _ y: Int) -> Int { x &* 73_856_093 ^ y &* 19_349_663 }

    mutating func add(_ p: CGPoint, radius: CGFloat, owner: String?) {
        cells[key(Int((p.x / cell).rounded(.down)), Int((p.y / cell).rounded(.down))), default: []]
            .append(Item(p: p, r: radius, owner: owner))
    }

    mutating func addSegment(_ a: CGPoint, _ b: CGPoint, radius: CGFloat, owner: String?) {
        let len = hypot(b.x - a.x, b.y - a.y), steps = max(1, Int(len / 4))
        for i in 0...steps {
            let t = CGFloat(i) / CGFloat(steps)
            add(CGPoint(x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t), radius: radius, owner: owner)
        }
    }

    mutating func addLabel(_ samples: [CGPoint], owner: String) {
        for p in samples { add(p, radius: 3, owner: owner) }
    }

    /// How many samples touch something. The station's own dot and the strokes right next to it
    /// (within `clear` of `center`) don't count.
    func hits(_ samples: [CGPoint], ignoring owner: String, around center: CGPoint, clear: CGFloat) -> Int {
        var n = 0
        let reach = 24 / cell + 1
        for p in samples {
            let cx = Int((p.x / cell).rounded(.down)), cy = Int((p.y / cell).rounded(.down))
            var hit = false
            for dx in -Int(reach)...Int(reach) where !hit {
                for dy in -Int(reach)...Int(reach) where !hit {
                    for o in cells[key(cx + dx, cy + dy)] ?? [] where o.owner != owner
                        && hypot(o.p.x - center.x, o.p.y - center.y) >= clear {
                        if hypot(o.p.x - p.x, o.p.y - p.y) < o.r + 2 { hit = true; break }
                    }
                }
            }
            if hit { n += 1 }
        }
        return n
    }
}
