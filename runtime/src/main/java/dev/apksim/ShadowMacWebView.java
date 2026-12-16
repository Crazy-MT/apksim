package dev.apksim;

import android.graphics.Rect;
import android.os.Handler;
import android.os.Looper;
import android.view.View;
import android.webkit.*;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;
import java.nio.charset.StandardCharsets;
import org.robolectric.annotation.*;
import org.robolectric.util.ReflectionHelpers;
import java.lang.reflect.Proxy;
import org.robolectric.shadows.ShadowWebView;

/** Optional macOS renderer. One private container-local connection per view.
 * Only the embedding launcher opts in. The normal headless shadow remains usable. */
@Implements(WebView.class)
public class ShadowMacWebView extends ShadowWebView {
  @RealObject private WebView view;
  private static final String PORT = System.getenv("APKSIM_WEB_PORT");
  private final BlockingQueue<String> queue = new LinkedBlockingQueue<>(128);
  private final Map<Integer,ValueCallback<String>> pending = new HashMap<>();
  private boolean started, closed;
  private static final Set<ShadowMacWebView> active = new HashSet<>();
  static void sync(List<View> roots) {
    if (active.isEmpty()) return;
    for (ShadowMacWebView page : List.copyOf(active)) {
      if (roots.contains(page.view.getRootView())) page.layout();
      else page.hide();
    }
  }
  private String bounds, current;
  private int serial;
  private volatile Socket socket;

  private static String encode(String s) {
    return Base64.getEncoder().encodeToString((s == null ? "" : s).getBytes(StandardCharsets.UTF_8));
  }

  private void emit(String line) {
    if (closed || line.length() > 4194304) return;
    if (!started) {
      started = true;
      active.add(this);
      Thread t = new Thread(this::connect, "APKSim web output");
      t.setDaemon(true);
      t.start();

    }
    if (!queue.offer(line)) closeBridge();
  }

  private void hide() {
    if (bounds != null) { bounds = null; emit("hide"); }
  }

  // The flattened framework calls the provider's view delegate directly.
  // Forward frame changes to the Android View implementation, keeping the
  // existing Robolectric defaults for all other provider operations.
  @Implementation @Override public void ensureProviderCreated() {
    super.ensureProviderCreated();
    WebViewProvider base = ReflectionHelpers.getField(view,"mProvider");
    WebViewProvider.ViewDelegate delegate = base.getViewDelegate();
    WebView.PrivateAccess access = view.new PrivateAccess();
    var loader = WebViewProvider.class.getClassLoader();
    Object layout = Proxy.newProxyInstance(loader,new Class<?>[]{WebViewProvider.ViewDelegate.class},
        (proxy,method,args) -> {
          if (method.getName().equals("setFrame")) {
            return access.super_setFrame((int)args[0],(int)args[1],(int)args[2],(int)args[3]);
          }
          return method.invoke(delegate,args);
        });
    Object provider = Proxy.newProxyInstance(loader,new Class<?>[]{WebViewProvider.class},
        (proxy,method,args) -> method.getName().equals("getViewDelegate") ? layout : method.invoke(base,args));
    ReflectionHelpers.setField(view,"mProvider",provider);
  }

  private void layout() {
    if (closed) return;
    if (!view.isShown() || view.getWindowVisibility()!=View.VISIBLE || view.getAlpha()==0) {
      hide(); return;
    }
    Rect r = new Rect();
    int[] offset = new int[2];
    if (view.getGlobalVisibleRect(r)) {
      view.getRootView().getLocationOnScreen(offset);
      r.offset(offset[0],offset[1]);
    } else {
      // ShadowWebView can have a valid measured size but no layout frame.
      if (view.getWidth()>0 || view.getMeasuredWidth()<=0 || view.getMeasuredHeight()<=0
          || !(view.getParent() instanceof View parent) || !parent.getGlobalVisibleRect(r)) {
        hide(); return;
      }
      view.getRootView().getLocationOnScreen(offset);
      r.offset(offset[0],offset[1]);
      view.getLocationOnScreen(offset);
      if (!r.intersect(offset[0],offset[1],offset[0]+view.getMeasuredWidth(),offset[1]+view.getMeasuredHeight())) {
        hide(); return;
      }
    }
    String next = "rect " + r.left + " " + r.top + " " + r.width() + " " + r.height();
    if (!next.equals(bounds)) { bounds = next; emit(next); }
  }

  private void connect() {
    Handler main = new Handler(Looper.getMainLooper());
    try (Socket s = new Socket()) {
      socket = s;
      s.connect(new InetSocketAddress("127.0.0.1",Integer.parseInt(PORT)),2000);
      OutputStream out = s.getOutputStream();
      Thread reader = new Thread(() -> {
        try (BufferedReader in = new BufferedReader(new InputStreamReader(s.getInputStream(),StandardCharsets.US_ASCII))) {
          for (String line; (line=in.readLine())!=null;) {
            String event = line;
            main.post(() -> receive(event));
          }
        } catch (IOException ignored) {
        } finally { main.post(this::closeBridge); }
      }, "APKSim web events");
      reader.setDaemon(true);
      reader.start();
      while (true) {
        String line = queue.take();
        if (line.isEmpty()) break;
        out.write((line+"\n").getBytes(StandardCharsets.US_ASCII));
        out.flush();
      }
    } catch (IOException | InterruptedException ex) {
      main.post(this::closeBridge);
    }
  }

  private void closeBridge() {
    if (closed) return;
    closed = true;
    active.remove(this);
    pending.clear();
    bindings.clear();
    interfaces.clear();
    queue.clear();
    queue.offer("");
    try { if (socket != null) socket.close(); } catch (IOException ignored) {}
  }

  // The bundled document may call only public, explicitly annotated void
  // methods accepting strings. No arbitrary object lookup from the browser.
  private final Map<String,Object> interfaces = new HashMap<>();
  private final Map<Integer,java.util.function.Consumer<org.json.JSONArray>> bindings = new HashMap<>();
  @Implementation @Override protected void addJavascriptInterface(Object obj,String name) {
    super.addJavascriptInterface(obj,name);
    if (name!=null && obj!=null) interfaces.put(name,obj);
  }
  @Implementation @Override protected void removeJavascriptInterface(String name) {
    super.removeJavascriptInterface(name);
    interfaces.remove(name);
  }
  private void bindAssetInterfaces() {
    bindings.clear();
    org.json.JSONArray names=new org.json.JSONArray();
    if (getSettings().getJavaScriptEnabled()) interfaces.forEach((name,obj)->{
      for (var method:obj.getClass().getMethods()) {
        if (!java.lang.reflect.Modifier.isPublic(method.getModifiers())
            || !method.isAnnotationPresent(JavascriptInterface.class) || method.getReturnType()!=void.class
            || java.lang.reflect.Modifier.isStatic(method.getModifiers())
            || Arrays.stream(method.getParameterTypes()).anyMatch(x->x!=String.class)) continue;
        // A public @JavascriptInterface method can belong to an anonymous
        // or package-private class. Keep the method filters above intact.
        if (!method.canAccess(obj) && !method.trySetAccessible()) continue;
        int key=++serial;
        names.put(new org.json.JSONArray().put(name).put(method.getName()).put(key));
        bindings.put(key, args->{
          if (interfaces.get(name)!=obj || args.length()!=method.getParameterCount()) return;
          Object[] values=new Object[args.length()];
          for (int j=0;j<values.length;j++) {
            if (!(args.opt(j) instanceof String)) return;
            values[j]=args.opt(j);
          }
          try {
            method.invoke(obj,values);
          } catch (ReflectiveOperationException ex) {
            System.err.println("[apksim] WebView interface invocation failed");
          }
        });
      }
    });
    emit("bindings "+encode(names.toString()));
  }

  // Android's virtual asset URL refers to APK data, never to a Mac file.
  private String assetUrl;
  private boolean loadAsset(String url) {
    if (!url.startsWith("file:///android_asset/")) return false;
    String path = android.net.Uri.parse(url).getPath();
    current=url;
    assetUrl=url;
    try {
      if (path==null || !path.startsWith("/android_asset/") || path.indexOf('\\')>=0
          || Arrays.asList(path.split("/")).contains("..")) throw new IOException();
      try (InputStream in = view.getContext().getAssets().open(path.substring("/android_asset/".length()))) {
        byte[] data = in.readNBytes(3*1024*1024);
        if (data.length>=3*1024*1024) throw new IOException();
        bindAssetInterfaces();
        emit("asset "+(getSettings().getJavaScriptEnabled()?1:0)+" "+encode("about:blank")+" "+
            Base64.getEncoder().encodeToString(data));
      }
    } catch (IOException ex) {
      if (getWebViewClient()!=null) getWebViewClient().onReceivedError(view,WebViewClient.ERROR_FILE_NOT_FOUND,"APK asset unavailable",url);
    }
    return true;
  }

  private void receive(String event) {
    if (closed) return;
    String[] f = event.split(" ",3);
    if (f.length < 2) return;
    String value = new String(Base64.getDecoder().decode(f[f.length-1]),StandardCharsets.UTF_8);
    WebViewClient client = getWebViewClient();
    switch (f[0]) {
      case "start" -> {
        if (assetUrl!=null && value.equals("about:blank")) value=assetUrl;
        current = value;
        if (client!=null) client.onPageStarted(view,value,null);
      }
      case "finish" -> {
        if (assetUrl!=null && value.equals("about:blank")) value=assetUrl;
        current = value;
        if (client!=null) client.onPageFinished(view,value);
      }
      case "error" -> {
        if (client!=null) client.onReceivedError(view,WebViewClient.ERROR_UNKNOWN,"WebKit navigation failed",current);
      }
      case "progress" -> {
        if (getWebChromeClient()!=null) getWebChromeClient().onProgressChanged(view,Integer.parseInt(value));
      }
      case "title" -> {
        if (getWebChromeClient()!=null) getWebChromeClient().onReceivedTitle(view,value);
      }
      case "invoke" -> {
        if (assetUrl==null || f.length!=3 || !getSettings().getJavaScriptEnabled()) return;
        var callback=bindings.get(Integer.parseInt(f[1]));
        if (callback!=null) try { callback.accept(new org.json.JSONArray(value)); }
        catch (org.json.JSONException invalid) { return; }
      }
      case "result" -> {
        ValueCallback<String> cb=pending.remove(Integer.parseInt(f[1]));
        if (cb!=null) cb.onReceiveValue(value);
      }
    }
  }

  @Implementation @Override protected void loadUrl(String url) { loadUrl(url,null); }
  @Implementation @Override protected void loadUrl(String url, Map<String,String> headers) {
    if (PORT==null) { super.loadUrl(url,headers); return; }
    if (url.regionMatches(true,0,"javascript:",0,11)) {
      evaluateJavascript(url.substring(11),null);
      return;
    }
    assetUrl=null;
    if (loadAsset(url)) return;
    current=url;
    emit("url "+(getSettings().getJavaScriptEnabled()?1:0)+" "+encode(url));
  }
  @Implementation @Override protected void loadData(String data,String mime,String encoding) {
    if (PORT==null) { super.loadData(data,mime,encoding); return; }
    loadDataWithBaseURL(null,data,mime,encoding,null);
  }
  @Implementation @Override protected void loadDataWithBaseURL(String base,String data,String mime,String encoding,String history) {
    if (PORT==null) { super.loadDataWithBaseURL(base,data,mime,encoding,history); return; }
    assetUrl=null;
    current=base==null?"about:blank":base;
    String html="base64".equalsIgnoreCase(encoding)?data.replaceAll("\\s",""):encode(data);
    if (current.startsWith("file:///android_asset/")) assetUrl=current;
    emit("html "+(getSettings().getJavaScriptEnabled()?1:0)+" "+encode(assetUrl==null?current:"about:blank")+" "+html);
  }
  @Implementation @Override protected void evaluateJavascript(String js,ValueCallback<String> cb) {
    if (PORT==null) { super.evaluateJavascript(js,cb); return; }
    int id=++serial;
    if (cb!=null) pending.put(id,cb);
    emit("eval "+id+" "+encode(js));
  }
  @Implementation @Override protected String getUrl() { return PORT==null?super.getUrl():current; }
  @Implementation @Override protected void reload() { if (PORT==null) super.reload(); else emit("reload"); }
  @Implementation @Override protected void destroy() { closeBridge(); super.destroy(); }
}
