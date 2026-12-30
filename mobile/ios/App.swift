import SwiftUI
import WebKit
import UIKit
@main struct UGNMarketingApp: App {
    var body: some Scene { WindowGroup { StudioView().preferredColorScheme(.dark) } }
}
struct StudioView: UIViewRepresentable {
    func makeCoordinator() -> Coordinator { Coordinator() }
    func makeUIView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        config.userContentController.add(context.coordinator, name: "backup")
        let view = WKWebView(frame: .zero, configuration:config)
        view.isOpaque = false
        view.backgroundColor = UIColor(red: 9/255, green: 14/255, blue: 30/255, alpha: 1)
        view.navigationDelegate = context.coordinator
        context.coordinator.view = view
        if let url = Bundle.main.url(forResource:"index",withExtension:"html",subdirectory:"web") {
            view.loadFileURL(url, allowingReadAccessTo:url.deletingLastPathComponent())
        } else { view.loadHTMLString("<h1>UGN Marketing resources missing</h1>",baseURL:nil) }
        return view
    }
    func updateUIView(_ view: WKWebView, context: Context) {}
    class Coordinator: NSObject, WKNavigationDelegate, WKScriptMessageHandler {
        weak var view: WKWebView?
        func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy)->Void) {
            decisionHandler(navigationAction.request.url?.isFileURL == true ? .allow : .cancel)
        }
        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            guard message.name == "backup", let text = message.body as? String, text.utf8.count < 10_000_000 else { return }
            let url = FileManager.default.temporaryDirectory.appendingPathComponent("ugn-marketing-backup.json")
            do { try text.write(to:url,atomically:true,encoding:.utf8) } catch { return }
            let activity = UIActivityViewController(activityItems:[url],applicationActivities:nil)
            if let v = view, let root = v.window?.rootViewController {
                activity.popoverPresentationController?.sourceView = v
                activity.popoverPresentationController?.sourceRect = CGRect(x:v.bounds.midX,y:v.bounds.midY,width:1,height:1)
                var target = root
                while let presented = target.presentedViewController { target = presented }
                target.present(activity,animated:true)
            }
        }
    }
}
