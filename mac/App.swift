import AppKit
import SwiftUI
import UniformTypeIdentifiers

@main
struct Citedwhere: App {
    var body: some Scene {
        Window("CitedWhere", id: "library") {
            LibraryView()
                .frame(minWidth: 770, minHeight: 550)
        }
        .defaultSize(width: 1140, height: 770)
    }
}

struct CommandResult: Sendable {
    let code: Int32
    let message: String

    static func run(_ arguments: [String], input: Data? = nil, credentials: Bool = false) -> CommandResult {
        let engine = Bundle.main.resourceURL!.appendingPathComponent("engine/citations")
        let task = Process()
        task.executableURL = engine
        task.arguments = arguments
        let output = Pipe()
        task.standardOutput = output
        // The desktop protocol uses only stdout. Keep diagnostics separate from JSON.
        task.standardError = input == nil ? output : FileHandle.nullDevice
        let request = Pipe()
        if input != nil { task.standardInput = request }
        if credentials || arguments.last == "search" {
            task.environment = ProviderKeys.environment()
        }
        do {
            try task.run()
            if let input {
                let writer = request.fileHandleForWriting
                _ = fcntl(writer.fileDescriptor, F_SETNOSIGPIPE, 1)
                DispatchQueue.global().async {
                    defer { try? writer.close() }
                    try? writer.write(contentsOf: input)
                }
            }
            let data = output.fileHandleForReading.readDataToEndOfFile()
            task.waitUntilExit()
            return CommandResult(code: task.terminationStatus,
                                 message: String(decoding: data, as: UTF8.self))
        } catch {
            return CommandResult(code: -1, message: error.localizedDescription)
        }
    }
}

private struct LibraryView: View {
    @AppStorage("libraryFolder") private var folder = ""
    @State private var busy = false
    @State private var status = ""
    @State private var details = ""
    @State private var failed = false
    @State private var addingWork = false
    @State private var review: URL?
    @StateObject private var workspace = Workspace()
    @State private var initialLaunch = true
    private var root: URL { URL(fileURLWithPath: folder, isDirectory: true) }
    private let green = Color(red: 0.13, green: 0.38, blue: 0.31)

    var body: some View {
        VStack(spacing: 0) {
            if workspace.isOpen {
                HStack(spacing: 14) {
                    Menu("Library") {
                        Button("Library manager…") { workspace.close() }
                        Button("Show folder in Finder") { NSWorkspace.shared.open(root) }
                        Button("Open workbook in spreadsheet app") { workspace.openWorkbook() }
                        Divider()
                        Button("Apply a review file…") { chooseReview() }
                        Button("Manage API keys…") { ProviderKeys.manage() }
                        Button("Connect a local agent…") { workspace.showAgent() }
                    }.fixedSize()
                    Text(root.lastPathComponent).lineLimit(1).truncationMode(.middle)
                        .font(.headline).help(folder)
                    Spacer()
                    if busy || workspace.busy {
                        ProgressView().controlSize(.small)
                        Text(busy ? status : workspace.progress).font(.callout).lineLimit(1)
                    }
                    Button("Add publication", systemImage: "plus") { addingWork = true }
                }.padding(.horizontal, 16).padding(.vertical, 9)
                    .disabled(busy || workspace.busy)
                Divider()
                LibraryBrowser(web: workspace.web)
                    .disabled(busy)
            } else {
                launcher
                    .frame(maxWidth: 820)
                    .disabled(workspace.busy || busy)
                if workspace.busy {
                    ProgressView(workspace.progress).padding()
                }
            }
        }
        .onAppear {
            guard initialLaunch else { return }
            initialLaunch = false
            if !folder.isEmpty { workspace.open(root) }
        }
        .sheet(isPresented: $addingWork) {
            PublicationForm { args in run(args, "Adding publication") }
        }
        .alert("File this reviewed paper?", isPresented: Binding(
            get: { review != nil }, set: { if !$0 { review = nil } }
        ), presenting: review) { url in
            Button("Apply review") { run(["apply", url.path], "Filing paper") }
            Button("Cancel", role: .cancel) {}
        } message: { url in
            Text("Use \(url.lastPathComponent) to update the workbook and file the inbox PDF after checking its references.")
        }
    }

    private var launcher: some View {
        VStack(alignment: .leading, spacing: 20) {
            HStack(spacing: 14) {
                Image(nsImage: NSApplication.shared.applicationIconImage)
                    .resizable()
                    .frame(width: 56, height: 56)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 3) {
                    Text("CitedWhere").font(.largeTitle.bold())
                    Text(folder.isEmpty ? "Find citations and review the evidence." : folder)
                        .foregroundStyle(.secondary).lineLimit(2).truncationMode(.middle)
                        .textSelection(.enabled)
                }
                Spacer()
                if !folder.isEmpty {
                    Button("refresh view", systemImage: "arrow.clockwise") {
                        workspace.open(root)
                    }
                    .keyboardShortcut("r", modifiers: [.command, .shift])
                    .help("Rebuild and open the local view without scanning the inbox or searching online.")
                }
            }
            Divider()
            if folder.isEmpty {
                Spacer()
                Text("Choose a home for your citations").font(.title2.bold())
                Text("Create a folder for your workbook, inbox and papers, or start with a fictional two-page example.")
                    .foregroundStyle(.secondary)
                libraryButtons
                Spacer()
            } else {
                HStack {
                    Button("Scan and browse", systemImage: "doc.text.magnifyingglass") { run(["scan"], "Checking inbox") }
                        .buttonStyle(.borderedProminent).tint(green)
                    Button("show folder", systemImage: "folder") { NSWorkspace.shared.open(root) }
                    Button("open workbook") { openFile("citation_tracker.xlsx") }
                    Spacer()
                    Menu("library") {
                        libraryButtons
                        Divider()
                        Button("validate records") { run(["validate"], "checking records") }
                        Button("recover interrupted filing") { run(["recover"], "recovering files") }
                    }.fixedSize()
                }
                GroupBox {
                    VStack(alignment: .leading, spacing: 12) {
                        Text("tracked publications").font(.headline)
                        HStack {
                            Button("add a publication", systemImage: "plus") { addingWork = true }
                            Button("search for citations", systemImage: "magnifyingglass") {
                                run(["search"], "searching configured providers")
                            }
                        }
                        Divider()
                        Text("inbox").font(.headline)
                        Text("Use the in-app inbox to add PDFs and review each reference, or apply a prepared review file.")
                            .foregroundStyle(.secondary)
                        HStack {
                            Button("open inbox") { openFile("inbox") }
                            Button("apply review…") { chooseReview() }
                            Button("review guide") { openGuide() }
                        }
                    }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
                }
                Spacer(minLength: 0)
            }
            HStack {
                if busy { ProgressView().controlSize(.small) }
                Text(status).foregroundStyle(failed ? Color.red : Color.secondary)
                    .textSelection(.enabled)
                Spacer()
                if !details.isEmpty {
                    Button("show details") {
                        let alert = NSAlert()
                        alert.messageText = status
                        alert.informativeText = String(details.suffix(1800))
                        alert.runModal()
                    }
                }
            }
        }
        .padding(28)
    }

    @ViewBuilder private var libraryButtons: some View {
        Button("New library…") { chooseFolder(create: true) }
        Button("Open library…") { chooseFolder(create: false) }.keyboardShortcut("o")
        Button("Try the demo…") { chooseFolder(create: true, demo: true) }
    }

    private func openFile(_ name: String) {
        let url = root.appendingPathComponent(name)
        let info = try? url.resourceValues(forKeys: [.isSymbolicLinkKey])
        if info?.isSymbolicLink != false || !NSWorkspace.shared.open(url) {
            status = "could not open \(name). check the library folder."
            failed = true
            details = ""
        }
    }

    private func openGuide() {
        NSWorkspace.shared.open(URL(string: "https://github.com/mehmet-bicakci/citedwhere#collect-and-review-papers")!)
    }

    private func chooseFolder(create: Bool, demo: Bool = false) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.message = create ? "choose where to create a new library folder" : "choose a citedwhere library folder"
        guard panel.runModal() == .OK, let parent = panel.url else { return }
        if !create {
            run(["refresh"], "opening library", destination: parent)
            return
        }
        let name = demo ? "citedwhere demo" : "citedwhere"
        var target = parent.appendingPathComponent(name)
        var number = 2
        while FileManager.default.fileExists(atPath: target.path) {
            target = parent.appendingPathComponent("\(name) \(number)")
            number += 1
        }
        run([demo ? "--demo" : "init", target.path], "Creating library", destination: target)
    }

    private func chooseReview() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        panel.directoryURL = root
        if panel.runModal() == .OK { review = panel.url }
    }

    private func run(_ arguments: [String], _ label: String, destination: URL? = nil) {
        let path = destination?.path ?? folder
        let creating = arguments.first == "init" || arguments.first == "--demo"
        let command = creating ? arguments : ["--library", path] + arguments
        busy = true
        workspace.launcherBusy = true
        failed = false
        status = label + "…"
        details = ""
        Task {
            let result = await Task.detached {
                let response = CommandResult.run(command)
                if response.code == 0 && command.first == "--demo" {
                    return CommandResult.run(["--library", path, "scan"])
                }
                return response
            }.value
            busy = false
            workspace.launcherBusy = false
            details = result.message
            failed = result.code != 0
            if failed {
                status = arguments.first == "search" && result.code == 1
                    ? "Partial search. Check coverage in the library."
                    : "could not finish. see details."
                if workspace.isOpen {
                    workspace.notice(status, String(details.suffix(1800)))
                } else if arguments.first == "search" && result.code == 1 {
                    workspace.open(root)
                }
                return
            }
            if let destination {
                folder = destination.path
                status = arguments.first == "--demo"
                    ? "demo ready. check page 2 in the inbox, then apply review.json."
                    : "library ready"
            } else if arguments.first == "refresh" {
                status = "view refreshed offline · inbox scan unchanged"
            } else {
                status = "Completed · \(label)"
            }
            if arguments.first != "validate" && arguments.first != "recover" {
                workspace.open(destination ?? root)
            }
        }
    }
}

private struct PublicationForm: View {
    @Environment(\.dismiss) private var dismiss
    @State private var title = ""
    @State private var authors = ""
    @State private var year = ""
    @State private var doi = ""
    let save: ([String]) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("add a publication").font(.title2.bold())
            Form {
                TextField("title", text: $title)
                TextField("authors", text: $authors, prompt: Text("separate names with a semicolon"))
                TextField("year", text: $year)
                TextField("doi (optional)", text: $doi)
            }
            HStack {
                Spacer()
                Button("cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("add publication") {
                    dismiss()
                    save(["add-work", "--title", title, "--authors", authors, "--year", year, "--doi", doi])
                }
                .keyboardShortcut(.defaultAction)
                .disabled(title.isEmpty || authors.isEmpty || year.count != 4 || Int(year) == nil)
            }
        }.padding(24).frame(width: 480)
    }
}
