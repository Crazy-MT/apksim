# 在 Mac 上用 Linux ARM64 运行 APK

简体中文 · [English](README.md)

本分支提供了一种实验性运行方式。Docker 容器运行一个 ARM64 APK，Mac 上的 AppKit 窗口显示 JPEG 画面，并把鼠标、滚轮和键盘输入传回容器。

Flutter Debug 和 Release 包都可以通过原生 EGL 窗口显示画面，具体兼容性取决于应用。**当前由 Mesa softpipe 在 CPU 上绘制，尚未接入 Metal GPU 加速。**

## 构建和启动

准备一台 Apple 芯片 Mac，安装 Xcode 命令行工具和支持 Linux ARM64 的 Docker Desktop。按照[从源码构建](../../README.md#building-from-source)准备 JDK 和项目依赖，然后在仓库根目录执行以下命令。请把示例路径换成自己的 APK 路径。

```bash
bash scripts/build.sh
scripts/mac-linux/build.sh
scripts/mac-linux/run.sh /path/to/app.apk
```

首次构建时，如果本地缺少编译镜像，Docker 会下载一个较大的镜像。启动脚本使用固定版本的运行镜像，以只读方式挂载 APK、重新构建的运行时 JAR、ELF 加载器和输入与画面转发脚本。

默认离线启动。关闭窗口后容器停止，应用数据保存在 Docker 数据卷 `apksim-arm64-data` 中。不同应用或 Debug、Release 版本建议分别设置 `APKSIM_CONTAINER`，数据卷名称为容器名加上 `-data`。

## 选择清晰度

三档都使用 384 × 832 的逻辑尺寸。降低渲染分辨率可以减少 CPU 的绘制工作量，文字和图像细节也会减少。

| 模式 | APKSIM_PROFILE | 渲染分辨率 | JPEG 质量 |
| --- | --- | --- | --- |
| 高清（默认） | `hd` | 768 × 1664 | 100 |
| 流畅 | `fast` | 576 × 1248 | 93 |
| 轻量 | `lite` | 480 × 1040 | 93 |

例如，用独立的 Debug 数据卷启动轻量模式。

```bash
export APKSIM_CONTAINER=demo-debug
APKSIM_PROFILE=lite scripts/mac-linux/run.sh /path/to/app.apk
```

如需数字键盘，在另一个终端进入仓库根目录，使用相同的容器名。

```bash
export APKSIM_CONTAINER=demo-debug
work/mac-linux/Keypad "$(command -v docker)"
```

## 联网与 WebView

只运行可信 APK。设置 `APKSIM_ONLINE=1` 会启用 Docker 桥接网络和 macOS WebKit，应用可以向真实服务发送请求。终端和 Docker 日志可能包含应用数据，请勿公开分享。

联网模式默认允许通过标准端口 443 加载 HTTPS 网页和资源，无需填写域名。WebKit 使用临时网站数据存储。

```bash
APKSIM_ONLINE=1 scripts/mac-linux/run.sh /path/to/app.apk
```

需要限制网页访问范围时，可设置 `APKSIM_WEB_DOMAINS=example.org,example.net`。设置后，WebKit 只允许列表中的域名及其子域名加载 HTTPS 网页、脚本、请求、图片、字体和样式表。请同时列出需要的 CDN 域名。留空使用默认行为，列表中有无效条目时该窗口会阻止 HTTPS。修改后需重新启动窗口。

此配置只影响 WebKit，不限制应用自身的联网请求，也不会开启离线模式的网络。运行 `python3 scripts/mac-linux/tests/web_policy.py` 可以用模拟页面检查导航规则。

目前仅支持部分 Android WebView 功能，包括加载 APK 内置网页，以及调用带有 `@JavascriptInterface` 注解、参数均为字符串的 `public void` 方法。外部支付应用跳转和完整交易流程尚未验证。

## 回归测试

需要 Android SDK Platform 36、Build Tools 36.0.0、JDK、zip 和可交互的 macOS 桌面。将 `ANDROID_HOME` 设为本机 Android SDK 目录，完成构建后执行以下命令。

```bash
scripts/mac-linux/test.sh
```

脚本会临时构建两个 APK 并离线运行，检查以下行为。

- RSA 分块长度、加解密往返、重新初始化及 AES 分块长度符合预期。
- 初始隐藏的 WebView 可以通过匿名 Java 对象的回调显示出来。
- 网页无法调用私有方法或未标注的方法。

手动验证 Flutter 时，将 [main.dart](tests/flutter/main.dart) 用作示例项目入口，分别构建 ARM64 Debug 和 Release APK。用 `scripts/mac-linux/run.sh` 依次打开两个包，确认中文显示正常，点击上半屏能在红色与绿色之间切换。
