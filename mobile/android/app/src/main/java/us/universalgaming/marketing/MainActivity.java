package us.universalgaming.marketing;
import android.app.Activity;
import android.os.Bundle;
import android.content.Intent;
import android.net.Uri;
import android.webkit.*;
import android.widget.Toast;
import androidx.webkit.WebViewAssetLoader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;

public class MainActivity extends Activity {
    private WebView web;
    private ValueCallback<Uri[]> picker;
    private byte[] pendingExport;
    private static final String ORIGIN = "https://appassets.androidplatform.net/assets/";
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        web = new WebView(this);
        if (android.os.Build.VERSION.SDK_INT >= 35) {
            web.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets bars = insets.getInsets(android.view.WindowInsets.Type.systemBars() | android.view.WindowInsets.Type.displayCutout());
                v.setPadding(bars.left,bars.top,bars.right,bars.bottom); return insets;
            });
        }
        setContentView(web);
        WebSettings s=web.getSettings(); s.setJavaScriptEnabled(true); s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false); s.setAllowContentAccess(true);
        WebViewAssetLoader loader=new WebViewAssetLoader.Builder().addPathHandler("/assets/",new WebViewAssetLoader.AssetsPathHandler(this)).build();
        web.setWebViewClient(new WebViewClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) { return loader.shouldInterceptRequest(r.getUrl()); }
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return !r.getUrl().toString().startsWith(ORIGIN); }
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView w, ValueCallback<Uri[]> callback, FileChooserParams params) {
                if(picker!=null)picker.onReceiveValue(null); picker=callback;
                Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                String[] accepted=params.getAcceptTypes(); if(accepted!=null&&accepted.length>0){java.util.ArrayList<String> types=new java.util.ArrayList<>();for(String type:accepted){for(String mime:type.split(",")){mime=mime.trim();if(mime.equals("image/*")||mime.equals("video/*")||mime.equals("application/json"))types.add(mime);}}if(!types.isEmpty())i.putExtra(Intent.EXTRA_MIME_TYPES,types.toArray(new String[0]));}
                try{startActivityForResult(i,41);}catch(Exception e){picker.onReceiveValue(null);picker=null;}return true;
            }
        });
        web.addJavascriptInterface(new Object(){@JavascriptInterface public void exportBackup(String text){
            if(text.length()>10_000_000)return;
            createExport("ugn-marketing-backup.json","application/json",text.getBytes(StandardCharsets.UTF_8));
        }},"AndroidBackup");
        web.addJavascriptInterface(new Object(){@JavascriptInterface public void exportFile(String name,String mime,String encoded){
            if(encoded.length()>28_000_000||name.length()>200||!mime.matches("(image|video)/[a-zA-Z0-9.+-]+|text/csv|application/json"))return;
            try{byte[] bytes=android.util.Base64.decode(encoded,android.util.Base64.DEFAULT);if(bytes.length<=20*1024*1024)createExport(name.replace('/','_').replace((char)92,'_'),mime,bytes);}catch(IllegalArgumentException e){}
        }},"AndroidFiles");
        web.loadUrl(ORIGIN+"index.html");
    }
    private void createExport(String name,String mime,byte[] bytes){
        runOnUiThread(()->{if(pendingExport!=null)return;pendingExport=bytes;Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE,name);try{startActivityForResult(i,42);}catch(Exception e){pendingExport=null;Toast.makeText(this,"Could not open file picker",Toast.LENGTH_LONG).show();}});
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==41&&picker!=null){picker.onReceiveValue(result==RESULT_OK&&data!=null?new Uri[]{data.getData()}:null);picker=null;}
        if(request==42){if(result==RESULT_OK&&data!=null&&pendingExport!=null){try(OutputStream out=getContentResolver().openOutputStream(data.getData())){out.write(pendingExport);Toast.makeText(this,"File saved",Toast.LENGTH_SHORT).show();}catch(Exception e){Toast.makeText(this,"Could not save file",Toast.LENGTH_LONG).show();}}pendingExport=null;}
    }
}
