import AppKit
import CryptoKit
import PDFKit
import Security
import SwiftUI
import UniformTypeIdentifiers
import WebKit

private struct WorkspaceError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

struct LibraryBrowser: NSViewRepresentable {
    let web: WKWebView
    func makeNSView(context: Context) -> WKWebView { web }
    func updateNSView(_ nsView: WKWebView, context: Context) {}
}

// Secrets go directly from a secure native field to Keychain. No web view or
// library file ever receives a credential. Only provider jobs request them.
enum ProviderKeys {
    private static let providers = [
        ("OpenAlex", "OPENALEX_API_KEY"),
        ("Semantic Scholar", "SEMANTIC_SCHOLAR_API_KEY"),
        ("OpenCitations", "OPENCITATIONS_TOKEN"),
        ("Unpaywall contact email", "UNPAYWALL_EMAIL"),
        ("Scopus", "SCOPUS_API_KEY")
    ]

    private static func query(_ name: String) -> [String: Any] {
        let service = (Bundle.main.bundleIdentifier ?? "CitedWhere") + ".providers"
        return [kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: service, kSecAttrAccount as String: name,
                kSecAttrSynchronizable as String: false]
    }

    static func environment() -> [String: String] {
        var result = ProcessInfo.processInfo.environment
        for (_, name) in providers {
            var fields = query(name)
            fields[kSecReturnData as String] = true
            var item: CFTypeRef?
            if SecItemCopyMatching(fields as CFDictionary, &item) == errSecSuccess,
               let data = item as? Data, let value = String(data: data, encoding: .utf8) {
                result[name] = value
            }
        }
        return result
    }

    @MainActor static func manage() {
        let alert = NSAlert()
        alert.messageText = "Provider credentials"
        alert.informativeText = "Choose one provider and enter a replacement value. Keychain stores it on this Mac for online checks across libraries. Remove deletes only the selected entry."
        let choice = NSPopUpButton(frame: NSRect(x: 0, y: 40, width: 310, height: 28))
        choice.addItems(withTitles: providers.map { $0.0 })
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 2, width: 310, height: 26))
        field.placeholderString = "Key, token or contact email"
        let box = NSView(frame: NSRect(x: 0, y: 0, width: 310, height: 76))
        box.addSubview(choice)
        box.addSubview(field)
        alert.accessoryView = box
        alert.addButton(withTitle: "Save")
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "Remove…")
        let answer = alert.runModal()
        let (title, name) = providers[choice.indexOfSelectedItem]
        var fields = query(name)
        var status: OSStatus
        let result = NSAlert()
        switch answer {
        case .alertFirstButtonReturn:
            let value = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !value.isEmpty, value.utf8.count <= 4096,
                  value.rangeOfCharacter(from: .controlCharacters) == nil else {
                result.messageText = "Enter a non-empty credential on one line."
                result.runModal()
                return
            }
            let update = [kSecValueData as String: Data(value.utf8)]
            status = SecItemUpdate(fields as CFDictionary, update as CFDictionary)
            if status == errSecItemNotFound {
                fields.merge(update) { _, value in value }
                fields[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
                status = SecItemAdd(fields as CFDictionary, nil)
            }
            result.messageText = "\(title) saved in Keychain"
            result.informativeText = "Check access with the provider when you next run an online check."
        case .alertThirdButtonReturn:
            let confirmation = NSAlert()
            confirmation.messageText = "Remove the saved \(title) credential?"
            confirmation.addButton(withTitle: "Cancel")
            confirmation.addButton(withTitle: "Remove")
            guard confirmation.runModal() == .alertSecondButtonReturn else { return }
            status = SecItemDelete(fields as CFDictionary)
            result.messageText = "\(title) credential removed"
            if status == errSecItemNotFound {
                result.messageText = "No saved \(title) credential"
                status = errSecSuccess
            }
        default: return
        }
        if status != errSecSuccess {
            result.messageText = "Keychain could not make that change"
            result.informativeText = "Apple Security error \(status)"
        }
        result.runModal()
    }
}

// Read and display the same bytes. Opening through one descriptor prevents a
// file replacement between the version check and the PDFKit page jump.
enum LocalPDF {
    static func read(root: URL, path: String, expected: String) throws -> Data {
        let parts = path.components(separatedBy: "/")
        guard parts.count >= 2, ["pdfs", "inbox"].contains(parts[0]),
              !parts.contains(where: { $0.isEmpty || $0 == "." || $0 == ".." }),
              !path.contains("\0"), path.lowercased().hasSuffix(".pdf") else {
            throw WorkspaceError("Choose a PDF in the current inbox or filed papers.")
        }
        let url = root.appendingPathComponent(path)
        let fd = url.withUnsafeFileSystemRepresentation { name -> Int32 in
            guard let name else { return -1 }
            return Darwin.open(name, O_RDONLY | O_NOFOLLOW_ANY | O_NONBLOCK | O_CLOEXEC)
        }
        guard fd >= 0 else { throw WorkspaceError("The PDF is unavailable. Check access and refresh the library.") }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        defer { try? handle.close() }
        var info = stat()
        guard fstat(fd, &info) == 0, (info.st_mode & S_IFMT) == S_IFREG,
              info.st_size > 0, info.st_size <= 512 * 1024 * 1024,
              let data = try handle.read(upToCount: Int(info.st_size)),
              data.count == info.st_size else {
            throw WorkspaceError("Choose a complete, readable PDF of up to 512 MB.")
        }
        if !expected.isEmpty {
            let hash = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
            guard hash == expected.lowercased() else {
                throw WorkspaceError("The PDF has changed. Check its version before relying on this page.")
            }
        }
        return data
    }

    static func match(_ quote: String, on page: PDFPage) -> PDFSelection? {
        guard !quote.isEmpty, let source = page.string as NSString? else { return nil }
        let range = source.range(of: quote, options: .literal)
        guard range.location != NSNotFound else { return nil }
        // Exclude ambiguous occurrences, including overlapping matches.
        let start = range.location + 1
        let rest = NSRange(location: start, length: source.length - start)
        guard source.range(of: quote, options: .literal, range: rest).location == NSNotFound else { return nil }
        return page.selection(for: range)
    }
}

@MainActor final class Workspace: NSObject, ObservableObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler, PDFViewDelegate {
    @Published private(set) var isOpen = false
    @Published private(set) var busy = false
    @Published private(set) var progress = ""
    var launcherBusy = false
    private var root: URL?
    private var reader: NSWindow?
    private var pendingNavigation: WKNavigation?
    private var pendingState: [String: Any]?
    private var trusted = false
    private var loading = false
    private(set) lazy var web: WKWebView = {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        let view = WKWebView(frame: .zero, configuration: config)
        view.navigationDelegate = self
        view.uiDelegate = self
        view.allowsBackForwardNavigationGestures = false
        return view
    }()

    func notice(_ message: String, _ details: String = "") {
        let alert = NSAlert()
        alert.messageText = message
        alert.informativeText = details
        alert.runModal()
    }

    func close() {
        guard !busy else { return }
        trusted = false
        loading = false
        pendingNavigation = nil
        pendingState = nil
        web.configuration.userContentController.removeScriptMessageHandler(forName: "citedwhere")
        web.stopLoading()
        reader?.close()
        reader = nil
        isOpen = false
        root = nil
    }

    func open(_ library: URL) {
        guard !busy else { return }
        let location = library.resolvingSymlinksInPath().standardizedFileURL
        if root?.path != location.path { close() }
        root = location
        start("Opening your library…")
        Task {
            do {
                try await rebuild()
            } catch {
                finish()
                notice("Unable to open the library", error.localizedDescription)
            }
        }
    }

    private func start(_ label: String) {
        progress = label
        busy = true
    }

    private func finish() {
        busy = false
        progress = ""
    }

    private func engine(_ action: String, _ payload: [String: Any]) async throws -> [String: Any] {
        guard let folder = root?.path else { throw WorkspaceError("Choose a library first.") }
        let input = try JSONSerialization.data(withJSONObject: ["action": action, "payload": payload])
        let credentials = ["discovery-update", "discovery-doi", "discovery-retry", "profiles-check"].contains(action)
        let response = await Task.detached {
            CommandResult.run(["--library", folder, "desktop"], input: input, credentials: credentials)
        }.value
        guard let reply = try? JSONSerialization.jsonObject(with: Data(response.message.utf8)) as? [String: Any] else {
            throw WorkspaceError("The local engine could not return a result. Validate the library before retrying.")
        }
        guard response.code == 0, reply["ok"] as? Bool == true,
              let result = reply["result"] as? [String: Any] else {
            throw WorkspaceError(reply["error"] as? String ?? "The library operation could not be completed.")
        }
        return result
    }

    private func rebuild(replyID: Any? = nil) async throws {
        // Only the bundled engine may construct executable HTML. Never open a
        // mutable Library.html file with privileged bridge access.
        let view = try await engine("workspace", [:])
        guard let html = view["html"] as? String, html.contains("<head>") else {
            throw WorkspaceError("The library view could not be assembled.")
        }
        pendingState = nil
        if trusted {
            pendingState = await javascript("return window.cw?.saveState?.() ?? {};") as? [String: Any]
        }
        if let replyID { await reply(replyID, true, [:] as [String: Any]) }
        trusted = false
        loading = true
        let host = web.configuration.userContentController
        host.removeScriptMessageHandler(forName: "citedwhere")
        host.add(self, name: "citedwhere")
        let policy = """
        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; frame-src 'none'; form-action 'none'; base-uri 'none'">
        """
        let page = html.replacingOccurrences(of: "<head>", with: "<head>" + policy)
        isOpen = true
        pendingNavigation = web.loadHTMLString(page, baseURL: nil)
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let url = action.request.url
        if loading, action.navigationType == .other, action.targetFrame?.isMainFrame == true,
           url?.absoluteString == "about:blank" {
            decisionHandler(.allow)
            return
        }
        decisionHandler(.cancel)
        if trusted, action.sourceFrame.isMainFrame, action.navigationType == .linkActivated,
           let url, url.scheme?.lowercased() == "https", !(url.host ?? "").isEmpty,
           url.user == nil, url.password == nil {
            NSWorkspace.shared.open(url)
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard loading, navigation === pendingNavigation else { return }
        loading = false
        pendingNavigation = nil
        trusted = true
        finish()
        webView.window?.makeFirstResponder(webView)
        if let state = pendingState {
            webView.callAsyncJavaScript("window.cw?.restoreState?.(state)", arguments: ["state": state],
                                       in: nil, in: .page, completionHandler: nil)
            pendingState = nil
        }
    }

    private func failed(_ navigation: WKNavigation?, _ error: Error) {
        guard loading, navigation === pendingNavigation else { return }
        finish()
        close()
        notice("Unable to display the library", error.localizedDescription)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        failed(navigation, error)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        failed(navigation, error)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        trusted = false
        if !busy || loading { finish(); close() }
        notice("The view closed. Reopen the library and check the last change before repeating it.")
    }

    private func javascript(_ source: String, _ arguments: [String: Any] = [:]) async -> Any? {
        await withCheckedContinuation { continuation in
            web.callAsyncJavaScript(source, arguments: arguments, in: nil, in: .page) { result in
                continuation.resume(returning: try? result.get())
            }
        }
    }

    private func reply(_ id: Any, _ ok: Bool, _ result: Any) async {
        guard trusted else { return }
        _ = await javascript("window.cw.reply(id, ok, result)", ["id": id, "ok": ok, "result": result])
    }

    // The profile import reads one user-selected file as inert text. It never
    // navigates the workspace to that file or grants access to its directory.
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard trusted, !busy, !launcherBusy, frame.isMainFrame else { completionHandler(nil); return }
        let dialog = NSOpenPanel()
        dialog.allowedContentTypes = [.html, .plainText]
        dialog.resolvesAliases = false
        dialog.canChooseDirectories = false
        dialog.allowsMultipleSelection = false
        dialog.message = "Read a saved HTML or text snapshot for review."
        guard dialog.runModal() == .OK, let url = dialog.url,
              ["txt", "html", "htm"].contains(url.pathExtension.lowercased()),
              let info = try? url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]),
              info.isRegularFile == true, info.isSymbolicLink == false else { completionHandler(nil); return }
        completionHandler([url])
    }

    nonisolated func pdfViewWillClick(onLink sender: PDFView, with url: URL) {
        guard url.scheme?.lowercased() == "https", !(url.host ?? "").isEmpty,
              url.user == nil, url.password == nil else { return }
        Task { @MainActor in NSWorkspace.shared.open(url) }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard trusted, message.webView === web, message.frameInfo.isMainFrame,
              message.name == "citedwhere", let request = message.body as? [String: Any],
              let id = request["id"] as? String, id.count <= 80,
              let action = request["action"] as? String, let payload = request["payload"] as? [String: Any]
        else { return }
        guard !busy && !launcherBusy else {
            Task { await reply(id, false, "Wait for the current operation to finish.") }
            return
        }
        let labels = [
            "refresh": "Refreshing saved records…",
            "pdf": "Opening PDF…",
            "add-pdfs": "Adding PDFs…",
            "discovery-update": "Checking citations…",
            "agent-summary": "Preparing summary…"
        ]
        start(labels[action] ?? "Working…")
        Task {
            do {
                if action == "refresh" {
                    try await rebuild(replyID: id)
                    return
                }
                let response = try await handle(action, payload)
                finish()
                await reply(id, true, response)
            } catch {
                finish()
                await reply(id, false, error.localizedDescription)
            }
        }
    }

    private func handle(_ action: String, _ payload: [String: Any]) async throws -> [String: Any] {
        switch action {
        case "pdf":
            try await openPDF(payload)
        case "add-pdfs":
            let panel = NSOpenPanel()
            panel.allowedContentTypes = [.pdf]
            panel.canChooseDirectories = false
            panel.allowsMultipleSelection = true
            panel.resolvesAliases = false
            panel.message = "Copy the selected PDFs into the library inbox."
            panel.prompt = "Add PDFs"
            guard panel.runModal() == .OK else { return ["cancelled": true] }
            return try await engine("files-import", ["paths": panel.urls.map(\.path)])
        case "copy":
            guard let text = payload["text"] as? String else { throw WorkspaceError("Choose text to copy.") }
            try copy(text)
        case "print":
            let operation = web.printOperation(with: NSPrintInfo.shared.copy() as! NSPrintInfo)
            operation.showsPrintPanel = true
            operation.showsProgressPanel = true
            operation.run()
        case "keys":
            ProviderKeys.manage()
        case "agent":
            showAgent()
        case "export":
            guard let text = payload["text"] as? String else { throw WorkspaceError("No CSV to save.") }
            let panel = NSSavePanel()
            panel.allowedContentTypes = [.commaSeparatedText]
            panel.allowsOtherFileTypes = false
            let name = (payload["filename"] as? String ?? "") as NSString
            panel.nameFieldStringValue = name.lastPathComponent.lowercased().hasSuffix(".csv")
                ? name.lastPathComponent : "citation-results.csv"
            guard panel.runModal() == .OK, let url = panel.url else { return ["cancelled": true] }
            guard url.pathExtension.lowercased() == "csv" else { throw WorkspaceError("Choose a CSV filename.") }
            try text.write(to: url, atomically: true, encoding: .utf8)
        case "workbook":
            openWorkbook()
        default:
            // No arbitrary arguments, import paths, workspace HTML or shell
            // commands are exposed to the page. The engine validates payloads.
            guard ["contexts-", "review-", "profiles-", "discovery-"].contains(where: { action.hasPrefix($0) })
                  || action == "agent-summary" || action == "agent-diagnose" else { throw WorkspaceError("Unsupported library operation.") }
            return try await engine(action, payload)
        }
        return [:]
    }

    func openWorkbook() {
        guard let url = root?.appendingPathComponent("citation_tracker.xlsx"),
              let info = try? url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey]),
              info.isRegularFile == true, info.isSymbolicLink == false, NSWorkspace.shared.open(url) else {
            notice("Unable to open the workbook", "Check file access and your default spreadsheet application.")
            return
        }
    }

    private func copy(_ text: String) throws {
        let board = NSPasteboard.general
        board.clearContents()
        guard board.setString(text, forType: .string) else { throw WorkspaceError("Unable to copy the selection.") }
    }

    func showAgent() {
        guard let path = root?.path,
              let engine = Bundle.main.resourceURL?.appendingPathComponent("engine/citations").path else { return }
        let quote: (String) -> String = { "'" + $0.replacingOccurrences(of: "'", with: "'\\''") + "'" }
        let command = "\(quote(engine)) --library \(quote(path)) mcp"
        let alert = NSAlert()
        alert.messageText = "Connect a local agent"
        alert.informativeText = """
        Add this server to a trusted desktop client with stdio transport. Copy the read-only configuration below. The client can send retrieved records to its AI provider.

        \(command)

        Add --updates only to allow an agent to request changes. Verify any proposed edit before authorizing it. Reconfigure after moving the app or library.
        """
        alert.addButton(withTitle: "Copy JSON")
        alert.addButton(withTitle: "Close")
        alert.addButton(withTitle: "Copy command")
        alert.addButton(withTitle: "Test server")
        let answer = alert.runModal()
        do {
            if answer == .alertFirstButtonReturn {
                let entry: [String: Any] = ["command": engine, "args": ["--library", path, "mcp"]]
                let data = try JSONSerialization.data(withJSONObject: ["mcpServers": ["citedwhere": entry]],
                                                      options: [.prettyPrinted, .withoutEscapingSlashes])
                try copy(String(decoding: data, as: UTF8.self))
            } else if answer == .alertThirdButtonReturn {
                try copy(command)
            } else if answer.rawValue == NSApplication.ModalResponse.alertFirstButtonReturn.rawValue + 3 {
                Task {
                    do {
                        let response = try await self.engine("agent-diagnose", [:])
                        notice("Agent connection test", response["message"] as? String ?? "Test finished.")
                    } catch { notice("Agent test failed", error.localizedDescription) }
                }
            }
        } catch { notice("Copy failed", error.localizedDescription) }
    }

    private func openPDF(_ payload: [String: Any]) async throws {
        guard let root, let path = payload["path"] as? String else { throw WorkspaceError("Choose a PDF.") }
        let pageNumber = payload["page"] as? Int ?? 1
        let expected = payload["sha256"] as? String ?? ""
        let quote = payload["quote"] as? String ?? ""
        let bytes = try await Task.detached {
            try LocalPDF.read(root: root, path: path, expected: expected)
        }.value
        guard let document = PDFDocument(data: bytes), !document.isLocked,
              pageNumber > 0, pageNumber <= document.pageCount,
              let page = document.page(at: pageNumber - 1) else {
            throw WorkspaceError("That page is unavailable. Check the document and its page number.")
        }
        let pdf = PDFView(frame: NSRect(x: 0, y: 0, width: 760, height: 850))
        pdf.delegate = self
        pdf.displayMode = .singlePageContinuous
        pdf.autoScales = true
        pdf.document = document
        let window = reader ?? NSWindow(contentRect: pdf.frame, styleMask: [.titled, .closable, .resizable, .miniaturizable],
                                       backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        if reader == nil { window.center() }
        window.contentView = pdf
        let name = (path as NSString).lastPathComponent
        window.title = "\(name) • Opened at PDF page \(pageNumber) of \(document.pageCount)"
        reader = window
        window.makeKeyAndOrderFront(nil)
        pdf.layoutDocumentView()
        pdf.go(to: page)
        if !quote.isEmpty, !expected.isEmpty, let selection = LocalPDF.match(quote, on: page) {
            selection.color = .systemYellow.withAlphaComponent(0.55)
            pdf.highlightedSelections = [selection]
            pdf.go(to: selection)
        }
    }
}
