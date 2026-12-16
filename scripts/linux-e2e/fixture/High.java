// Uses the compiled manifest of the repository's launch-priority fixture.
package dev.apksim.launchpriority;

import android.app.Activity;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

public final class High extends Activity {
  @Override protected void onCreate(Bundle state) {
    super.onCreate(state);
    LinearLayout panel = new LinearLayout(this);
    panel.setOrientation(LinearLayout.VERTICAL);
    TextView status = new TextView(this);
    status.setText("Ready");
    Button open = new Button(this);
    open.setText("Open");
    open.setContentDescription("open-page");
    WebView web = new WebView(this);
    web.getSettings().setJavaScriptEnabled(true);
    web.addJavascriptInterface(new Object() {
      @JavascriptInterface public void done(String result) {
        status.post(() -> status.setText(result));
      }
      public void hidden() { status.setText("Unexpected"); }
    }, "Demo");
    open.setOnClickListener(v -> web.loadUrl("file:///android_asset/local.html"));
    panel.addView(status, -1, 100);
    panel.addView(open, -1, 120);
    panel.addView(web, -1, 400);
    setContentView(panel);
  }
}
