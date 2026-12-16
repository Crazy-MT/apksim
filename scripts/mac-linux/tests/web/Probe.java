package local.compat.web;
import android.webkit.*;
public class Probe extends android.app.Activity implements ValueCallback<String>, Runnable {
 WebView web;
 public void onReceiveValue(String s){System.out.println("WEB_VALUE="+s);}
 protected void onCreate(android.os.Bundle b){
  super.onCreate(b);
  web=new WebView(this);
  android.widget.LinearLayout panel=new android.widget.LinearLayout(this);
  panel.setOrientation(1);
  panel.addView(new android.widget.TextView(this),582,100);
  panel.addView(web,582,440);
  android.app.Dialog dialog = new android.app.Dialog(this);
  dialog.requestWindowFeature(1);
  dialog.setContentView(panel);
  dialog.show();
  dialog.getWindow().setLayout(582,540);
  web.getSettings().setJavaScriptEnabled(true);
  web.setVisibility(8);web.addJavascriptInterface(new Object(){public void plain(){} @JavascriptInterface private void secret(){} @JavascriptInterface public void pressed(String s){System.out.println("WEB_CALLBACK_OK");web.setVisibility(0);web.postDelayed(()->System.out.println("WEB_VISIBLE="+web.isShown()+" "+web.getWidth()+"x"+web.getHeight()),500);}},"Demo");
  web.setWebViewClient(new WebViewClient(){
    public void onPageFinished(WebView w,String url){System.out.println("WEB_FINISHED_ASSET="+url.equals("file:///android_asset/local.html"));}
  });
  web.loadUrl("file:///android_asset/local.html");
  new android.os.Handler().postDelayed(this,600);
  System.out.println("WEB_REQUESTED");
 }
 @JavascriptInterface public void pressed(String value){System.out.println("WEB_PRESSED="+value);}
 public void run(){int[] pos=new int[2];web.getLocationOnScreen(pos);System.out.println("WEB_GEOMETRY "+pos[0]+","+pos[1]+" "+web.getWidth()+"x"+web.getHeight());web.evaluateJavascript("typeof Demo.plain + typeof Demo.secret",this);web.evaluateJavascript("document.getElementById('b').click();document.title",this);System.out.println("WEB_JS_REQUESTED");}
}
