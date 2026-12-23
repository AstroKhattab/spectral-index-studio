// Spectral Index Studio for Mac: a native window around the local Python app.
// It starts the private Python inside the bundle, shows its page, and stops it again on quit.
import Cocoa
import WebKit

let appName = "Spectral Index Studio"
let site = "https://github.com/AstroKhattab/spectral-index-studio"
let cacheDir = FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0].appendingPathComponent("com.ozmosoft.spectral-index-studio")

final class App: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    var window: NSWindow!, web: WKWebView!, splash: NSStackView!
    var engine: Process?, keepAlive: Pipe?, base: URL?, quitting = false, errorShown = false
    var log = "", saved: [ObjectIdentifier: URL] = [:]
    let env = ProcessInfo.processInfo.environment

    // MARK: start
    func applicationDidFinishLaunching(_ n: Notification) {
        try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
        buildMenu()
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1440, height: 900)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: min(1520, screen.width - 40), height: min(940, screen.height - 50)),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = appName
        window.appearance = NSAppearance(named: .aqua)
        window.backgroundColor = NSColor(srgbRed: 0.957, green: 0.965, blue: 0.98, alpha: 1)
        window.minSize = NSSize(width: 760, height: 520)
        window.collectionBehavior.insert(.fullScreenPrimary)
        window.isReleasedWhenClosed = false

        let conf = WKWebViewConfiguration()
        conf.applicationNameForUserAgent = "SpectralIndexStudio"
        web = WKWebView(frame: window.contentView!.bounds, configuration: conf)
        web.autoresizingMask = [.width, .height]
        web.navigationDelegate = self
        web.uiDelegate = self
        web.isHidden = true
        web.pageZoom = max(0.5, min(2, UserDefaults.standard.object(forKey: "zoom") as? Double ?? 1))
        window.contentView!.addSubview(web)
        showSplash()
        window.center()
        window.setFrameAutosaveName("main")
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startEngine()
    }

    func showSplash() {
        let icon = NSImageView(image: NSApp.applicationIconImage)
        icon.widthAnchor.constraint(equalToConstant: 128).isActive = true
        icon.heightAnchor.constraint(equalToConstant: 128).isActive = true
        let text = NSTextField(labelWithString: "Starting \(appName)…")
        text.font = .systemFont(ofSize: 15, weight: .medium)
        text.textColor = NSColor(srgbRed: 0.14, green: 0.22, blue: 0.37, alpha: 1)
        let spin = NSProgressIndicator()
        spin.style = .spinning
        spin.controlSize = .small
        spin.startAnimation(nil)
        splash = NSStackView(views: [icon, text, spin])
        splash.orientation = .vertical
        splash.spacing = 14
        splash.translatesAutoresizingMaskIntoConstraints = false
        window.contentView!.addSubview(splash)
        splash.centerXAnchor.constraint(equalTo: window.contentView!.centerXAnchor).isActive = true
        splash.centerYAnchor.constraint(equalTo: window.contentView!.centerYAnchor).isActive = true
    }

    // MARK: the Python engine
    func startEngine() {
        let p = Process(), out = Pipe(), keep = Pipe()
        p.executableURL = Bundle.main.resourceURL!.appendingPathComponent("python/bin/python3")
        // -I: nothing from the user's own Python. -B: never write into the signed app.
        p.arguments = ["-I", "-B", "-m", "spectral_index_studio", "--no-browser", "--port", "8653", "--stop-with-stdin"]
        var e = env.filter { !$0.key.hasPrefix("PYTHON") }
        e["MPLCONFIGDIR"] = cacheDir.appendingPathComponent("matplotlib").path
        e["MPLBACKEND"] = "agg"
        e["LC_ALL"] = "en_US.UTF-8"
        p.environment = e
        p.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser
        p.standardInput = keep          // when this app ends, even by a crash, the pipe closes and Python stops
        p.standardOutput = out
        p.standardError = out
        out.fileHandleForReading.readabilityHandler = { [weak self] h in
            let d = h.availableData
            if d.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async { self?.heard(String(decoding: d, as: UTF8.self)) }
        }
        p.terminationHandler = { [weak self] _ in DispatchQueue.main.async { self?.engineStopped() } }
        do { try p.run(); engine = p; keepAlive = keep } catch { fail("The app could not start.", error.localizedDescription) }
    }

    func heard(_ s: String) {
        log = String((log + s).suffix(20000))
        guard base == nil, let r = log.range(of: #"http://127\.0\.0\.1:\d+/"#, options: .regularExpression) else { return }
        base = URL(string: String(log[r]))
        waitForPage(Date().addingTimeInterval(120))
    }

    func waitForPage(_ until: Date) {
        guard let base, !quitting, engine?.isRunning == true else { return }
        URLSession.shared.dataTask(with: base.appendingPathComponent("api/info")) { _, r, _ in
            DispatchQueue.main.async {
                if (r as? HTTPURLResponse)?.statusCode == 200 { self.web.load(URLRequest(url: base)) }
                else if Date() > until { self.fail("The app did not start in time.", self.log) }
                else { DispatchQueue.main.asyncAfter(deadline: .now() + 0.15) { self.waitForPage(until) } }
            }
        }.resume()
    }

    func engineStopped() {
        guard !quitting else { return }
        fail("The app stopped unexpectedly.", String(log.suffix(1200)))
    }

    func fail(_ title: String, _ text: String) {
        guard !errorShown else { return }
        errorShown = true
        let a = NSAlert()
        a.alertStyle = .critical
        a.messageText = title
        a.informativeText = text + "\n\nHelp: \(site)/issues"
        a.addButton(withTitle: "Quit")
        a.runModal()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ n: Notification) {
        quitting = true
        try? keepAlive?.fileHandleForWriting.close()
        engine?.terminate()
    }
    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    // MARK: pages and links
    func webView(_ w: WKWebView, didFinish navigation: WKNavigation!) {
        web.isHidden = false
        splash.removeFromSuperview()
        window.makeFirstResponder(web)
        #if TESTHOOK
        if let f = env["SIS_TEST_JS"], let js = try? String(contentsOfFile: f, encoding: .utf8) {
            web.callAsyncJavaScript(js, arguments: [:], in: nil, in: .page) { r in
                var t = "\(r)"
                if case .success(let v) = r { t = "\(v)" }
                self.web.takeSnapshot(with: nil) { img, _ in
                    if let d = img?.tiffRepresentation, let b = NSBitmapImageRep(data: d) { try? b.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: f + ".png")) }
                    try? t.write(toFile: f + ".out", atomically: true, encoding: .utf8)
                }
            }
        }
        #endif
    }
    func webView(_ w: WKWebView, didFail n: WKNavigation!, withError e: Error) { failedLoad(e) }
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { failedLoad(e) }
    func failedLoad(_ e: Error) {
        if web.isHidden && (e as NSError).code != NSURLErrorCancelled { fail("The page could not be shown.", e.localizedDescription) }
    }
    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { w.reload() }

    func ours(_ u: URL?) -> Bool { u?.host == base?.host && u?.port == base?.port }
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if a.shouldPerformDownload { return decisionHandler(.download) }
        guard let u = a.request.url, let s = u.scheme, ["http", "https"].contains(s), !ours(u) else { return decisionHandler(.allow) }
        NSWorkspace.shared.open(u)                       // other websites belong in the browser
        decisionHandler(.cancel)
    }
    func webView(_ w: WKWebView, decidePolicyFor r: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let att = (r.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition")?.hasPrefix("attachment") ?? false
        decisionHandler(att || !r.canShowMIMEType ? .download : .allow)
    }
    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for a: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = a.request.url, let s = u.scheme, ["http", "https"].contains(s) { NSWorkspace.shared.open(u) }
        return nil
    }

    // MARK: saving and opening files
    func webView(_ w: WKWebView, navigationAction: WKNavigationAction, didBecome d: WKDownload) { d.delegate = self }
    func webView(_ w: WKWebView, navigationResponse: WKNavigationResponse, didBecome d: WKDownload) { d.delegate = self }
    func download(_ d: WKDownload, decideDestinationUsing r: URLResponse, suggestedFilename name: String, completionHandler: @escaping (URL?) -> Void) {
        #if TESTHOOK
        if let dir = env["SIS_TEST_SAVE"] { return completionHandler(URL(fileURLWithPath: dir).appendingPathComponent(name)) }
        #endif
        let p = NSSavePanel()
        p.nameFieldStringValue = name
        p.canCreateDirectories = true
        p.beginSheetModal(for: window) { ok in
            guard ok == .OK, let u = p.url else { return completionHandler(nil) }
            if FileManager.default.fileExists(atPath: u.path) {       // the panel asked already; the old file goes to the Trash
                do { try FileManager.default.trashItem(at: u, resultingItemURL: nil) } catch { return completionHandler(nil) }
            }
            self.saved[ObjectIdentifier(d)] = u
            completionHandler(u)
        }
    }
    func downloadDidFinish(_ d: WKDownload) { saved.removeValue(forKey: ObjectIdentifier(d)) }
    func download(_ d: WKDownload, didFailWithError e: Error, resumeData: Data?) {
        guard saved.removeValue(forKey: ObjectIdentifier(d)) != nil else { return }
        let a = NSAlert()
        a.messageText = "The file could not be saved."
        a.informativeText = e.localizedDescription
        a.beginSheetModal(for: window)
    }
    func webView(_ w: WKWebView, runOpenPanelWith q: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let p = NSOpenPanel()
        p.allowsMultipleSelection = q.allowsMultipleSelection
        p.canChooseDirectories = false
        p.beginSheetModal(for: window) { completionHandler($0 == .OK ? p.urls : nil) }
    }

    // MARK: menus
    func buildMenu() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [NSMenuItem]) {
            let m = NSMenu(title: title), top = NSMenuItem()
            items.forEach(m.addItem)
            top.submenu = m
            bar.addItem(top)
        }
        func item(_ t: String, _ a: Selector?, _ k: String = "", _ mods: NSEvent.ModifierFlags = .command, mine: Bool = false) -> NSMenuItem {
            let i = NSMenuItem(title: t, action: a, keyEquivalent: k)
            i.keyEquivalentModifierMask = mods
            if mine { i.target = self }
            return i
        }
        menu(appName, [item("About \(appName)", #selector(about), mine: true), .separator(), item("Hide \(appName)", #selector(NSApplication.hide(_:)), "h"),
                       item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]), item("Show All", #selector(NSApplication.unhideAllApplications(_:))),
                       .separator(), item("Quit \(appName)", #selector(NSApplication.terminate(_:)), "q")])
        menu("File", [item("Single Source", #selector(go(_:)), "1", mine: true), item("Catalogue", #selector(go(_:)), "2", mine: true), item("Statistics", #selector(go(_:)), "3", mine: true),
                      .separator(), item("Open in Browser", #selector(openInBrowser), mine: true), .separator(), item("Close Window", #selector(NSWindow.performClose(_:)), "w")])
        menu("Edit", [item("Undo", Selector(("undo:")), "z"), item("Redo", Selector(("redo:")), "z", [.command, .shift]), .separator(), item("Cut", #selector(NSText.cut(_:)), "x"),
                      item("Copy", #selector(NSText.copy(_:)), "c"), item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        menu("View", [item("Actual Size", #selector(zoomReset), "0", mine: true), item("Zoom In", #selector(zoomIn), "+", mine: true), item("Zoom Out", #selector(zoomOut), "-", mine: true),
                      .separator(), item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control])])
        menu("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"), item("Zoom", #selector(NSWindow.performZoom(_:)))])
        menu("Help", [item("Formulas and Tests", #selector(openFormulas), mine: true), item("How to Cite", #selector(openCite), mine: true), item("Report a Problem", #selector(openIssues), mine: true)])
        NSApp.mainMenu = bar
        NSApp.windowsMenu = bar.items[4].submenu
        NSApp.helpMenu = bar.items[5].submenu
    }
    @objc func about() {
        let t = NSMutableAttributedString(string: "By Omar K. Khattab\nORCID 0009-0003-9157-7904\nFree to use. Please cite the author.\n\nPowered by Ozmosoft",
                                          attributes: [.font: NSFont.systemFont(ofSize: 11.5), .foregroundColor: NSColor.labelColor])
        t.addAttribute(.link, value: "https://orcid.org/0009-0003-9157-7904", range: (t.string as NSString).range(of: "0009-0003-9157-7904"))
        let c = NSMutableParagraphStyle()
        c.alignment = .center
        t.addAttribute(.paragraphStyle, value: c, range: NSRange(location: 0, length: t.length))
        NSApp.orderFrontStandardAboutPanel(options: [.credits: t])
    }
    @objc func go(_ i: NSMenuItem) {
        let page = ["Single Source": "single", "Catalogue": "catalogue", "Statistics": "stats"][i.title]!
        web.evaluateJavaScript("location.hash = '#/\(page)'")
    }
    @objc func openInBrowser() { if let base { NSWorkspace.shared.open(base) } }
    @objc func openFormulas() { NSWorkspace.shared.open(URL(string: site + "/blob/main/docs/FORMULAS.md")!) }
    @objc func openCite() { NSWorkspace.shared.open(URL(string: site + "#cite")!) }
    @objc func openIssues() { NSWorkspace.shared.open(URL(string: site + "/issues")!) }
    func zoom(_ z: Double) { web.pageZoom = max(0.5, min(2, z)); UserDefaults.standard.set(Double(web.pageZoom), forKey: "zoom") }
    @objc func zoomReset() { zoom(1) }
    @objc func zoomIn() { zoom(Double(web.pageZoom) + 0.1) }
    @objc func zoomOut() { zoom(Double(web.pageZoom) - 0.1) }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
