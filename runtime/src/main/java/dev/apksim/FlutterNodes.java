package dev.apksim;

import android.graphics.Rect;
import android.view.View;
import android.view.accessibility.AccessibilityManager;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityNodeProvider;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONObject;
import org.robolectric.RuntimeEnvironment;
import org.robolectric.shadow.api.Shadow;
import org.robolectric.shadows.ShadowAccessibilityManager;

/** Opt-in Flutter semantics. Resolve and act on the same main-thread turn, without retaining virtual ids. */
final class FlutterNodes {
  private record Item(Nodes.Node node, int depth) {}
  private static final Set<String> FIELDS = Set.of("text", "label", "hint", "identifier", "class",
      "enabled", "editable", "clickable", "scrollable", "checked");

  private static boolean flutter(View host) {
    for (Class<?> c = host.getClass(); c != null; c = c.getSuperclass()) {
      if (c.getName().equals("io.flutter.embedding.android.FlutterView")) return true;
    }
    return false;
  }

  private static JSONObject describe(Item item) throws Exception {
    Nodes.Node n = item.node;
    AccessibilityNodeInfo a = n.info;
    Rect r = new Rect();
    a.getBoundsInScreen(r);
    JSONObject o = new JSONObject();
    o.put("depth", item.depth).put("class", String.valueOf(a.getClassName()))
        .put("identifier", a.getViewIdResourceName() == null ? "" : a.getViewIdResourceName())
        .put("enabled", a.isEnabled()).put("clickable", a.isClickable()).put("editable", a.isEditable())
        .put("scrollable", a.isScrollable()).put("password", a.isPassword());
    if (a.isCheckable()) o.put("checked", a.isChecked());
    if (!a.isPassword()) {
      o.put("label", n.description()).put("hint", n.hint())
          .put("text", n.text().isEmpty() ? n.description() : n.text());
    }
    Rect clip = new Rect();
    boolean visible = a.isVisibleToUser() && n.host.getGlobalVisibleRect(clip) && r.intersect(clip);
    o.put("visible", visible).put("bounds", new JSONArray(List.of(r.left, r.top, r.right, r.bottom)));
    return o;
  }

  private static boolean matches(JSONObject node, JSONObject selector) throws Exception {
    for (String key : selector.keySet()) {
      if (!selector.get(key).equals(node.opt(key))) return false;
    }
    return true;
  }

  static String command(String[] args) throws Exception {
    if (args.length < 2) return "error: expected flutter tree or flutter ACTION BASE64";
    if (args[1].equals("frames")) return Long.toString(dev.apksim.video.VideoSurfaces.publishedCount());
    AccessibilityManager am = RuntimeEnvironment.getApplication().getSystemService(AccessibilityManager.class);
    if (!am.isEnabled()) {
      ShadowAccessibilityManager shadow = Shadow.extract(am);
      shadow.setEnabled(true); // Flutter publishes asynchronously. Do not enable touch exploration.
    }
    List<View> roots = AccessibleWindows.reported(Host.rootViews());
    List<Item> items = new ArrayList<>();
    if (!roots.isEmpty()) Nodes.walkDepth(List.of(roots.getLast()), (n, depth) -> {
      if (n.virtualId != AccessibilityNodeProvider.HOST_VIEW_ID && flutter(n.host)) items.add(new Item(n, depth));
    });
    JSONArray tree = new JSONArray();
    for (Item item : items) tree.put(describe(item));
    String op = args[1];
    if (op.equals("tree")) return tree.toString();
    if (args.length != 3 || !Set.of("visible", "tap", "fill", "forward", "backward").contains(op))
      return "error: invalid Flutter action";
    JSONObject request = new JSONObject(new String(Base64.getDecoder().decode(args[2]), StandardCharsets.UTF_8));
    JSONObject selector = request.getJSONObject("selector");
    if (selector.length() == 0 || !FIELDS.containsAll(selector.keySet())) return "error: invalid Flutter selector";
    int hit = -1;
    for (int i = 0; i < items.size(); i++) {
      JSONObject o = tree.getJSONObject(i);
      if (!o.getBoolean("visible") || !matches(o, selector)) continue;
      if (op.equals("visible")) return "ok";
      if (hit >= 0) return "ambiguous";
      hit = i;
    }
    if (hit < 0) return "pending";
    // Semantics(identifier: ...) can wrap a single actionable child.
    String role = switch (op) {
      case "tap" -> "clickable";
      case "fill" -> "editable";
      default -> "scrollable";
    };
    if (!tree.getJSONObject(hit).getBoolean("enabled")) return "disabled";
    int target = -1;
    for (int i = hit; i < items.size() && (i == hit || items.get(i).depth > items.get(hit).depth); i++) {
      JSONObject o = tree.getJSONObject(i);
      if (!o.getBoolean("visible") || !o.getBoolean(role)) continue;
      if (target >= 0) return "ambiguous";
      target = i;
      if (i == hit) break;
    }
    if (target < 0) return "unsupported";
    Nodes.Node n = items.get(target).node;
    if (!n.info.isEnabled()) return "disabled";
    if (op.equals("fill")) {
      String id = InspectTree.id(n.host) + ":" + n.virtualId;
      if (request.has("focus") && !id.equals(request.getString("focus"))) return "changed";
      // Flutter only installs onSetText after the focus update reaches the semantics tree.
      if (!n.info.isFocused()) {
        if (request.has("focus")) return "pending";
        return n.click() ? "focus " + id : "rejected";
      }
      if ((n.info.getActions() & AccessibilityNodeInfo.ACTION_SET_TEXT) == 0) return "unsupported";
    }
    boolean ok = switch (op) {
      case "tap" -> n.click();
      case "fill" -> n.setText(request.getString("value"));
      case "forward" -> n.perform(AccessibilityNodeInfo.ACTION_SCROLL_FORWARD, null);
      default -> n.perform(AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD, null);
    };
    return ok ? "ok" : "rejected";
  }
}
