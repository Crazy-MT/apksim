package dev.apksim;

import android.app.AppComponentFactory;
import android.app.Application;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** One manifest registration, with a fresh receiver instance per delivery as on Android. */
final class DesktopReceiver extends BroadcastReceiver {
  @Override public Object $$robo$getData() {
    try {
      return BroadcastReceiver.class.getField("__robo_data__").get(this);
    } catch (ReflectiveOperationException e) {
      throw new IllegalStateException(e);
    }
  }

  final String name;
  private final Application app;

  DesktopReceiver(Application app, String name) {
    this.app = app;
    this.name = name;
  }

  @Override public void onReceive(Context context, Intent intent) {
    AppComponentFactory factory = app.mLoadedApk == null ? null : app.mLoadedApk.getAppFactory();
    if (factory == null) factory = new AppComponentFactory();
    try {
      BroadcastReceiver target = factory.instantiateReceiver(DesktopLoader.view(app.getClassLoader()), name, intent);
      target.setPendingResult(getPendingResult());
      target.onReceive(context, intent);
      if (target.getPendingResult() == null) goAsync();
    } catch (ReflectiveOperationException e) {
      throw new IllegalStateException("Cannot instantiate receiver " + name, e);
    }
  }
}
