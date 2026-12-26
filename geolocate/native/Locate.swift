import Cocoa
import ImageIO
import UniformTypeIdentifiers
@preconcurrency import WebKit

public typealias LocateCallback = @convention(c) (UnsafePointer<CChar>) -> UnsafePointer<CChar>?
private typealias Reply = @MainActor (Any?, String?) -> Void
private typealias Message = [String: Any]

// All calls run on PicLocate's serial worker. Copy the Python-owned reply before
// sending another request, including when a RAW file needs a second lookup.
private func request(_ action: String, _ payload: Message, _ callback: LocateCallback) -> Message {
    let body: Message = ["action": action, "payload": payload]
    guard JSONSerialization.isValidJSONObject(body),
        let data = try? JSONSerialization.data(withJSONObject: body),
        let json = String(data: data, encoding: .utf8)
    else { return ["error": "无法编码请求。"] }
    return json.withCString { buffer in
        guard let response = callback(buffer),
            let result = try? JSONSerialization.jsonObject(
                with: Data(bytes: response, count: strlen(response))
            ) as? Message
        else { return ["error": "无法读取处理结果。"] }
        return result
    }
}

// Render into a fresh sRGB bitmap. This also handles transparent images and
// prevents source metadata (including the camera and GPS tags) from carrying over.
private func jpegPreview(_ image: CGImage, limit: Int) -> String? {
    let scale = min(1, Double(limit) / Double(max(image.width, image.height)))
    let width = max(1, Int(Double(image.width) * scale))
    let height = max(1, Int(Double(image.height) * scale))
    guard let space = CGColorSpace(name: CGColorSpace.sRGB),
        let context = CGContext(
            data: nil, width: width, height: height, bitsPerComponent: 8, bytesPerRow: 0,
            space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
    else { return nil }
    let bounds = CGRect(x: 0, y: 0, width: width, height: height)
    context.setFillColor(CGColor(gray: 1, alpha: 1))
    context.fill(bounds)
    context.draw(image, in: bounds)

    let bytes = NSMutableData()
    guard let bitmap = context.makeImage(),
        let destination = CGImageDestinationCreateWithData(bytes, UTType.jpeg.identifier as CFString, 1, nil)
    else { return nil }
    let options = [kCGImageDestinationLossyCompressionQuality: 0.87] as CFDictionary
    CGImageDestinationAddImage(destination, bitmap, options)
    guard CGImageDestinationFinalize(destination) else { return nil }
    return "data:image/jpeg;base64," + bytes.base64EncodedString()
}

private func preview(_ payload: Message, _ callback: LocateCallback) -> Message {
    // File paths are authorized by the backend for this analysis and row.
    // Neither the path nor an original embedded JPEG may reach the WebView.
    let access = request("preview_path", payload, callback)
    guard let file = access["result"] as? Message,
        let path = file["path"] as? String, let raw = file["raw"] as? Bool
    else { return ["error": access["error"] as? String ?? "无法预览此照片，请重新分析。"] }
    let limit = payload["large"] as? Bool == true ? 3000 : 1120
    let source = CGImageSourceCreateWithURL(
        URL(fileURLWithPath: path) as CFURL, [kCGImageSourceShouldCache: false] as CFDictionary)
    var best: CGImage?
    var longest = 0
    func consider(_ input: CGImageSource?, embeddedOnly: Bool = false) {
        let options: [CFString: Any] = [
            kCGImageSourceCreateThumbnailFromImageAlways: !embeddedOnly,
            kCGImageSourceCreateThumbnailWithTransform: true,
            kCGImageSourceThumbnailMaxPixelSize: limit,
            kCGImageSourceShouldCacheImmediately: true,
        ]
        guard let input = input, CGImageSourceGetCount(input) > 0,
            let image = CGImageSourceCreateThumbnailAtIndex(
                input, CGImageSourceGetPrimaryImageIndex(input), options as CFDictionary)
        else { return }
        let size = max(image.width, image.height)
        if size > longest {
            best = image
            longest = size
        }
    }

    // Prefer fast camera previews. Decode the full RAW only if neither
    // preview covers at least three quarters of the requested long edge.
    let minimum = limit * 3 / 4
    if raw {
        consider(source, embeddedOnly: true)
        if longest < minimum,
            let embedded = request("embedded_preview", payload, callback)["result"] as? Message,
            let jpeg = embedded["jpeg"] as? String, let data = Data(base64Encoded: jpeg)
        {
            consider(CGImageSourceCreateWithData(data as CFData, nil))
        }
    }
    if longest < minimum { consider(source) }
    guard let image = best, let src = jpegPreview(image, limit: limit) else {
        return ["error": "无法生成此照片的预览。"]
    }
    return ["result": ["src": src]]
}

// Retain the original mouse-down until the toolbar asks AppKit to drag.
private final class LocateWindow: NSWindow {
    private var mouseDown: NSEvent?

    override func sendEvent(_ event: NSEvent) {
        if event.type == .leftMouseDown { mouseDown = event }
        if event.type == .leftMouseUp { mouseDown = nil }
        super.sendEvent(event)
    }

    func dragToolbar() {
        guard let event = mouseDown, event.locationInWindow.y >= frame.height - 52 else { return }
        mouseDown = nil
        if event.clickCount == 2 {
            performZoom(nil)
        } else {
            performDrag(with: event)
        }
    }
}

private final class PhotoView: WKWebView {
    var canDrop = false
    var onDrop: (([URL]) -> Bool)?

    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation {
        guard canDrop, sender.draggingPasteboard.types?.contains(.fileURL) == true else { return [] }
        evaluateJavaScript("window.locateDrag?.(true)")
        return .copy
    }

    override func draggingUpdated(_ sender: NSDraggingInfo) -> NSDragOperation {
        canDrop && sender.draggingPasteboard.types?.contains(.fileURL) == true ? .copy : []
    }

    override func draggingExited(_ sender: NSDraggingInfo?) {
        evaluateJavaScript("window.locateDrag?.(false)")
    }

    override func prepareForDragOperation(_ sender: NSDraggingInfo) -> Bool { canDrop }

    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        evaluateJavaScript("window.locateDrag?.(false)")
        guard canDrop,
            let urls = sender.draggingPasteboard.readObjects(
                forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]
            ) as? [URL]
        else { return false }
        return onDrop?(urls) ?? false
    }
}

private final class Locate: NSObject, NSApplicationDelegate, NSWindowDelegate,
    WKNavigationDelegate, WKScriptMessageHandlerWithReply
{
    private let entry: URL
    private let callback: LocateCallback
    private let worker = DispatchQueue(label: "locate.backend")
    private let window = LocateWindow(
        contentRect: NSRect(x: 0, y: 0, width: 1120, height: 735),
        styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
        backing: .buffered, defer: false
    )
    private let view: PhotoView
    private var photos: [URL] = []
    private var tracks: [URL] = []
    private var writing = false
    private var english = false
    private var menuTitles: [(NSMenuItem, String, String)] = []
    private let checking = CommandLine.arguments.contains("--check")
    private var ready = false
    private let trackTypes = ["gpx", "csv"]
    private let photoTypes = """
        3fr arw avif bmp cr2 cr3 dng erf gif heic heif iiq jp2 jpeg jpg jxl kdc nef nrw
        orf pef png psd raf raw rw2 rwl sr2 srw tif tiff webp x3f
        """.split(whereSeparator: \.isWhitespace).map(String.init)

    init(entry: URL, callback: @escaping LocateCallback) {
        self.entry = entry
        self.callback = callback
        let config = WKWebViewConfiguration()
        config.applicationNameForUserAgent = "PicLocate/0.2 (macOS)"
        view = PhotoView(frame: .zero, configuration: config)
        super.init()
        config.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "locate")
        view.navigationDelegate = self
        view.registerForDraggedTypes([.fileURL])
        view.onDrop = { [weak self] urls in
            guard let self = self else { return false }
            let names = self.select(urls)
            guard names.values.contains(where: { !$0.isEmpty }) else { return false }
            self.view.callAsyncJavaScript(
                "window.locateDrop?.(files)", arguments: ["files": names],
                in: nil, in: .page, completionHandler: nil)
            return true
        }
    }

    func run() -> Int32 {
        NSApp.delegate = self
        NSApp.mainMenu = menu()
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.title = "PicLocate"
        window.minSize = NSSize(width: 920, height: 600)
        window.titleVisibility = .hidden
        window.titlebarAppearsTransparent = true
        window.titlebarSeparatorStyle = .none
        window.toolbarStyle = .unified
        window.toolbar = NSToolbar(identifier: "PicLocate")
        window.contentView = view
        window.center()
        if checking {
            DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak self] in
                self?.window.close()
            }
        } else {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
        view.loadFileURL(entry, allowingReadAccessTo: entry.deletingLastPathComponent())
        NSApp.run()
        view.configuration.userContentController.removeScriptMessageHandler(forName: "locate")
        NSApp.delegate = nil
        // No Python callback may outlive the ctypes call that owns it.
        worker.sync {}
        return checking && !ready ? 3 : 0
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        window.performClose(nil)
        return .terminateCancel
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if writing { NSSound.beep() }
        return !writing
    }

    func windowWillClose(_ notification: Notification) {
        NSApp.stop(nil)
        // Closing from a sheet or menu may leave run() waiting for its next event.
        if let wake = NSEvent.otherEvent(
            with: .applicationDefined, location: .zero,
            modifierFlags: [], timestamp: 0, windowNumber: 0, context: nil,
            subtype: 0, data1: 0, data2: 0)
        {
            NSApp.postEvent(wake, atStart: true)
        }
    }

    @objc private func showSettings(_ sender: NSMenuItem) {
        guard view.canDrop else { return }
        window.makeKeyAndOrderFront(nil)
        view.callAsyncJavaScript(
            "window.showSettings(pane)", arguments: ["pane": sender.representedObject as? String ?? "general"],
            in: nil, in: .page, completionHandler: nil)
    }

    private func setLanguage(_ language: String) {
        guard ["zh-CN", "en"].contains(language), english != (language == "en") else { return }
        english = language == "en"
        // Keep AppKit's responder chain, shortcuts and settings targets intact.
        for (item, chineseTitle, englishTitle) in menuTitles {
            let title = english ? englishTitle : chineseTitle
            item.title = title
            item.submenu?.title = title
        }
    }

    private func menu() -> NSMenu {
        let bar = NSMenu()
        @discardableResult
        func add(_ parent: NSMenu, _ zh: String, _ en: String,
                 _ action: Selector? = nil, _ key: String = "") -> NSMenuItem {
            let item = parent.addItem(withTitle: zh, action: action, keyEquivalent: key)
            menuTitles.append((item, zh, en))
            return item
        }
        func section(_ zh: String, _ en: String) -> NSMenu {
            let submenu = NSMenu(title: zh)
            add(bar, zh, en).submenu = submenu
            return submenu
        }
        let app = section("PicLocate", "PicLocate")
        for (zh, en, pane, shortcut) in [
            ("关于 PicLocate", "About PicLocate", "about", ""),
            ("设置…", "Settings…", "general", ","),
            ("使用说明", "User Guide", "guide", ""),
        ] {
            let item = add(app, zh, en, #selector(showSettings(_:)), shortcut)
            item.target = self
            item.representedObject = pane
        }
        app.addItem(.separator())
        add(app, "隐藏 PicLocate", "Hide PicLocate", #selector(NSApplication.hide(_:)), "h")
        add(app, "退出 PicLocate", "Quit PicLocate", #selector(NSApplication.terminate(_:)), "q")
        let edit = section("编辑", "Edit")
        for (zh, en, action, key) in [
            ("撤销", "Undo", "undo:", "z"), ("重做", "Redo", "redo:", "Z"),
            ("剪切", "Cut", "cut:", "x"), ("复制", "Copy", "copy:", "c"),
            ("粘贴", "Paste", "paste:", "v"), ("全选", "Select All", "selectAll:", "a"),
        ] {
            add(edit, zh, en, Selector(action), key)
        }
        let windows = section("窗口", "Window")
        add(windows, "最小化", "Minimize", #selector(NSWindow.performMiniaturize(_:)), "m")
        add(windows, "缩放", "Zoom", #selector(NSWindow.performZoom(_:)))
        add(windows, "关闭", "Close", #selector(NSWindow.performClose(_:)), "w")
        return bar
    }

    func webView(
        _ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
        decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
    ) {
        let url = action.request.url
        if action.targetFrame?.isMainFrame == true, url == entry {
            decisionHandler(.allow)
            return
        }
        if action.navigationType == .linkActivated, let url = url,
            ["https://www.openstreetmap.org/copyright", "https://github.com/heyh31/PicLocate"]
                .contains(url.absoluteString)
        {
            NSWorkspace.shared.open(url)
        }
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        view.canDrop = true
        if checking {
            // Verify the actual packaged page, its local map assets, and the Python bridge.
            let check = """
                const info = await request('info');
                const prefs = await request('preferences');
                return !!info.version && !!info.appVersion && typeof prefs.backup === 'boolean' &&
                       document.querySelector('#pref-language').value === prefs.language &&
                       typeof window.showSettings === 'function' && typeof localizeMessage === 'function' &&
                       document.querySelector('#app-icon').naturalWidth > 0 &&
                       map instanceof LocateMap && photo instanceof PhotoPreview &&
                       !!document.querySelector('.locate-map') && document.querySelector('.art').naturalWidth > 0;
                """
            view.callAsyncJavaScript(check, arguments: [:], in: nil, in: .page) { [weak self] result in
                guard let self = self else { return }
                if case .success(let value) = result { self.ready = value as? Bool == true }
                self.window.close()
            }
        }
    }

    // Only names cross into JavaScript. The same selection rules apply to
    // Finder drops and native file panels, with each file group independent.
    private func select(_ urls: [URL], kind: String? = nil) -> [String: [String]] {
        var seen = Set<String>()
        let files = urls.map { $0.resolvingSymlinksInPath() }.filter {
            seen.insert($0.path).inserted
                && (try? $0.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile) == true
        }
        let images = files.filter {
            (kind == nil || kind == "photos") && photoTypes.contains($0.pathExtension.lowercased())
        }
        let logs = files.filter { kind != "photos" && trackTypes.contains($0.pathExtension.lowercased()) }
        if !images.isEmpty { photos = images }
        if !logs.isEmpty { tracks = logs }
        return ["photos": images.map(\.lastPathComponent), "tracks": logs.map(\.lastPathComponent)]
    }

    private func choose(_ kind: String, reply: @escaping Reply) {
        let panel = NSOpenPanel()
        let folder = kind == "folder"
        let images = kind == "photos"
        if folder {
            panel.title = english ? "Choose a Folder with GPX or CSV Tracks" : "选择包含 GPX 或 CSV 的文件夹"
        } else if images {
            panel.title = english ? "Choose Photos" : "选择照片"
        } else {
            panel.title = english ? "Choose GPX or CSV Tracks" : "选择 GPX 或 CSV 轨迹"
        }
        panel.prompt = english ? "Choose" : "选择"
        panel.canChooseDirectories = folder
        panel.canChooseFiles = !folder
        panel.allowsMultipleSelection = !folder
        if !folder {
            panel.allowedContentTypes = (images ? photoTypes : trackTypes).compactMap {
                UTType(filenameExtension: $0)
            }
        }
        view.canDrop = false
        panel.beginSheetModal(for: window) { [self] response in
            view.canDrop = true
            guard response == .OK else {
                reply(["names": [String]()], nil)
                return
            }
            var urls = panel.urls
            if folder, let directory = panel.url {
                do {
                    urls = try FileManager.default.contentsOfDirectory(
                        at: directory, includingPropertiesForKeys: [.isRegularFileKey],
                        options: .skipsHiddenFiles
                    ).filter { trackTypes.contains($0.pathExtension.lowercased()) }
                        .sorted {
                            $0.lastPathComponent.localizedStandardCompare($1.lastPathComponent)
                                == .orderedAscending
                        }
                } catch {
                    reply(nil, error.localizedDescription)
                    return
                }
            }
            let names = select(urls, kind: kind)[images ? "photos" : "tracks"] ?? []
            if names.isEmpty {
                reply(nil, images ? "没有找到支持的照片。" : "没有找到 GPX 或 CSV 轨迹文件。")
            } else {
                reply(["names": names], nil)
            }
        }
    }

    func userContentController(
        _ controller: WKUserContentController, didReceive message: WKScriptMessage,
        replyHandler reply: @escaping Reply
    ) {
        guard message.frameInfo.isMainFrame, message.frameInfo.request.url == entry,
            let body = message.body as? [String: Any], let action = body["action"] as? String
        else {
            reply(nil, "无效的页面请求。")
            return
        }
        var payload = body["payload"] as? Message ?? [:]
        if action != "preferences" && action != "save_preferences" {
            payload = payload.filter { !["photos", "tracks", "path"].contains($0.key) }
        }
        let busy: Bool
        switch action {
        case "drag":
            window.dragToolbar()
            reply([:], nil)
            return
        case "choose":
            guard view.canDrop, let kind = payload["kind"] as? String,
                ["photos", "tracks", "folder"].contains(kind)
            else {
                reply(nil, "暂时无法选择文件。")
                return
            }
            choose(kind, reply: reply)
            return
        case "inspect", "analyze", "write", "clear_location":
            guard view.canDrop else {
                reply(nil, "正在处理，请稍候。")
                return
            }
            if action == "inspect" {
                payload = ["photos": photos.map(\.path)]
            } else if action == "analyze" {
                payload["photos"] = photos.map(\.path)
                payload["tracks"] = tracks.map(\.path)
            }
            view.canDrop = false
            writing = action == "write" || action == "clear_location"
            busy = true
        case "info", "nearby", "edit", "preview", "preferences", "save_preferences":
            busy = false
        default:
            reply(nil, "未知操作。")
            return
        }

        worker.async { [callback, payload] in
            let result = autoreleasepool {
                action == "preview" ? preview(payload, callback) : request(action, payload, callback)
            }
            DispatchQueue.main.async { [self] in
                if busy {
                    view.canDrop = true
                    writing = false
                }
                if let value = result["result"] {
                    if action == "preferences" || action == "save_preferences",
                        let language = (value as? Message)?["language"] as? String
                    {
                        setLanguage(language)
                    }
                    reply(value, nil)
                } else {
                    reply(nil, result["error"] as? String ?? "无法读取处理结果。")
                }
            }
        }
    }
}

@_cdecl("locate_run")
@MainActor public func locateRun(_ path: UnsafePointer<CChar>, _ callback: @escaping LocateCallback) -> Int32 {
    guard Thread.isMainThread else { return 1 }
    let entry = URL(fileURLWithPath: String(cString: path)).standardizedFileURL
    guard FileManager.default.isReadableFile(atPath: entry.path) else { return 2 }
    return autoreleasepool {
        ProcessInfo.processInfo.processName = "PicLocate"
        NSApplication.shared.setActivationPolicy(CommandLine.arguments.contains("--check") ? .accessory : .regular)
        let app = Locate(entry: entry, callback: callback)
        return withExtendedLifetime(app) { app.run() }
    }
}
