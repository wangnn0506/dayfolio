import Cocoa
import WebKit
import UniformTypeIdentifiers

final class Journal: NSObject, WKNavigationDelegate, WKUIDelegate, NSWindowDelegate {
    let project = Bundle.main.bundleURL.deletingLastPathComponent()
    let origin = URL(string: "http://127.0.0.1:8765")!
    let app = NSApplication.shared
    var window: NSWindow!
    var view: WKWebView!
    var service: Process?

    func show() {
        view = WKWebView(frame: .zero)
        view.navigationDelegate = self
        view.uiDelegate = self
        window = NSWindow(contentRect: NSMakeRect(0, 0, 1120, 790),
            styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
        window.title = "日笺 · 正在打开本机手账"
        window.minSize = NSSize(width: 720, height: 570)
        window.delegate = self
        window.contentView = view
        window.center()
        window.setFrameAutosaveName("DayfolioWindow")
        window.makeKeyAndOrderFront(nil)
        app.activate(ignoringOtherApps: true)
        connect(0)
    }

    func connect(_ attempt: Int) {
        var request = URLRequest(url: origin.appendingPathComponent("api/status"))
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.timeoutInterval = 1
        URLSession.shared.dataTask(with: request) { data, response, _ in
            DispatchQueue.main.async {
                if let data = data, let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                   object["app"] as? String == "dayfolio" {
                    self.view.load(URLRequest(url: self.origin.appendingPathComponent("journal/")))
                    return
                }
                if response != nil { self.fail("端口 8765 已被其他本机服务占用。"); return }
                if attempt == 0 {
                    let process = Process()
                    process.executableURL = self.project.appendingPathComponent("start.command")
                    process.currentDirectoryURL = self.project
                    do { try process.run(); self.service = process }
                    catch { self.fail("找不到项目启动程序。请从 dayfolio 文件夹打开日笺.app。"); return }
                }
                if attempt >= 90 || self.service?.isRunning == false {
                    self.fail("请在项目目录运行 ./start.command 查看启动信息。"); return
                }
                DispatchQueue.main.asyncAfter(deadline: .now()+0.5) { self.connect(attempt+1) }
            }
        }.resume()
    }

    func fail(_ text: String) {
        let alert = NSAlert()
        alert.messageText = "本机服务未就绪"
        alert.informativeText = text
        alert.runModal()
        app.terminate(nil)
    }

    func windowWillClose(_ notification: Notification) {
        app.terminate(nil)
    }

    func local(_ url: URL) -> Bool {
        url.scheme == origin.scheme && url.host == origin.host && url.port == origin.port
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        window.title = "日笺 · 每日手账"
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = navigationAction.request.url else { decisionHandler(.cancel); return }
        if local(url) { decisionHandler(.allow); return }
        if navigationAction.navigationType == .linkActivated && ["https","http"].contains(url.scheme ?? "") {
            NSWorkspace.shared.open(url)
        }
        decisionHandler(.cancel)
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame, let url = frame.request.url, local(url) else {
            completionHandler(nil); return
        }
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.jpeg, .png, .webP]
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.beginSheetModal(for: window) { result in
            completionHandler(result == .OK ? panel.urls : nil)
        }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle:"确定")
        alert.addButton(withTitle:"取消")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let menu = NSMenu()
let appItem = NSMenuItem()
let appMenu = NSMenu()
appMenu.addItem(withTitle: "退出日笺", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
appItem.submenu = appMenu
menu.addItem(appItem)
let edit = NSMenuItem()
let editMenu = NSMenu(title: "编辑")
for (label, action, key) in [("撤销","undo:","z"),("剪切","cut:","x"),("复制","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")] {
    editMenu.addItem(withTitle: label, action: Selector(action), keyEquivalent: key)
}
edit.submenu = editMenu
menu.addItem(edit)
app.mainMenu = menu
let journal = Journal()
journal.show()
app.run()
