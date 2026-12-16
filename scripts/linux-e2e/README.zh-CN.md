# 在 Linux 上运行 APKSim E2E

[English](README.md)

运行器可以放在独立 GitLab 项目中。业务项目只需提供测试 APK，无须接入 SDK 或更改应用代码。测试在 Linux 容器中启动 APKSim，通过本机控制端口操作应用，使用 Chromium 无头模式处理 WebView。构建和执行均无需 macOS、Swift、Xcode、桌面、ADB 或真机。

## 首次运行

准备带有 Bash、Docker Engine 和 BuildKit 的专用 Linux Shell Runner，建议至少 8 GB 内存，预留 15 GB 磁盘。第一次构建需联网下载镜像、编译器、Python 依赖及 Chromium。测试默认断网。以下命令在 APKSim 工程根目录执行。

```bash
scripts/linux-e2e/build.sh
scripts/linux-e2e/test.sh --self-test work/check-01
```

自检用例会启动自带示例，断言 Android 状态文本，按内容描述点击按钮，等待网页出现，点击网页按钮，检查网页文案及 Java 回调更新后的 Android 文案，最后分别截图。共 10 个步骤，JUnit 另记启动项。

要验收自己的应用，将 APK 和 JSON 用例作为独立文件传入。输出目录必须为空或尚不存在。

```bash
scripts/linux-e2e/test.sh /path/to/app.apk /path/to/plan.json work/check-02
```

## GitLab CI

1. 将包含根目录 .gitlab-ci.yml 的 APKSim 工程放入独立的私有 GitLab 项目。配置一台可执行 Docker 命令的受信任 Linux Shell Runner。默认标签为 linux-arm64，可用项目变量 APKSIM_RUNNER_TAG 更改。改标签不会转换 CPU 架构。
2. 不设置业务参数时只运行 apksim_linux_selftest。运行 apksim_linux_e2e 时，同时设置 APP_APK 和 E2E_PLAN 两个路径变量，文件须在作业执行时可读。可以用前序任务的 artifacts，或由管理员只读挂载测试包到 Runner。不要把业务 APK 或账号信息提交到公开仓库。
3. 业务任务先执行隔离自检，通过后用新容器测试目标 APK。参数只提供一项会失败。构建或断言失败都会阻断任务。GitLab 收集 work/e2e-reports/<job-id>/ 下的 JUnit、JSON 和显式截图，保留 3 天。没有报告的构建错误见任务日志。
4. 若在其他私有项目复用，可将本工程放到 tools/apksim，按下面的示例引入隐藏任务。调用方必须为该任务准备源码和 APK。阶段名、上游作业名和文件路径按项目调整。

```yaml
include:
  - local: tools/apksim/scripts/linux-e2e/gitlab.yml
app_acceptance:
  extends: .apksim_e2e
  stage: test
  needs:
    - job: build_android
      artifacts: true
  variables:
    APKSIM_DIR: tools/apksim
    APP_APK: dist/app.apk
    E2E_PLAN: tests/checkout.json
```

## 用例

用例是按顺序运行的 JSON 数组，每步一个操作。参考 [原生与网页回调](examples/selftest.json)、[Flutter 变色测试](examples/flutter.json)。Flutter 样例需先将 scripts/mac-linux/tests/flutter/main.dart 放进示例项目并构建相应 APK，再使用 lite 档运行。示例中的坐标是物理像素。

| 操作 | 参数和判断 |
| --- | --- |
| activity | 完整 Activity 类名，等待精确匹配 |
| visible / tapNode | 对象，支持 text、desc、resId、class 多条件精确匹配。检查焦点窗口中有尺寸且未被标记为隐藏的节点。点击要求唯一匹配 |
| tap / swipe / back | [x,y]、[x1,y1,x2,y2,毫秒]、true |
| type | 向当前焦点输入普通测试文本。请勿写入密码或其他敏感数据 |
| pixel | [x,y,R,G,B,容差]，三个通道都需匹配 |
| webVisible / webClick | Playwright 定位器，例如 #go，作用在最近可见的 WebView |
| webText | 精确可见文本 |
| screen / webScreen | true，分别保存 Android 画面和网页截图，二者没有合成 |
| wait | 0 至 10000 毫秒。优先用状态断言等待 |

启动限时 60 秒，每步限时 15 秒。最后一次操作后必须有断言，单纯点击或截图不会通过。报告中的序号与 JSON 顺序一致。首次失败停止执行，后续步骤标记跳过。result.json 记录架构、网络、分辨率倍率、APK 和用例 SHA-256、耗时及失败位置。默认不上传完整日志和控件树。FAILURE_SCREEN=1 可在连接仍可用时保存失败截图。截图可能含业务数据，请控制产物访问权限。

## 隔离和边界

- ARM64 原生包使用 Linux ARM64 执行器。x86_64 需要对应的原生库，运行前会校验常规 lib/ 目录。此版本在 Linux ARM64 容器验证，未验证原生 x86_64 Runner。镜像复用固定版本 APKSim 的框架依赖，重新编译本仓库的 Java 运行时和 ELF 加载器。渲染使用 Mesa CPU。没有使用 Mac 画面转发。
- 默认 APKSIM_PROFILE=lite，另有 fast 和 hd。各档分别为 480×1040、576×1248、768×1664。默认内存限制 APKSIM_MEMORY=4g。可设置 APKSIM_IMAGE 指定本地镜像标签。
- 测试容器默认使用 --network none，每次运行独立，结束后删除。APKSIM_ONLINE=1 允许真实联网。APKSIM_WEB_DOMAINS 可选，用逗号分隔域名及其子域名范围，仅对 Chromium 的 HTTPS 请求有效，不限制 APK 自身的联网。默认拒绝 HTTP、非标准端口及网页 WebSocket。不要给不可信代码、外部 MR 或未知 APK 使用有 Docker 权限的 Runner。
- 网页步骤存在时才启用 Chromium。支持部分 Android WebView 行为，包括 APK 内置 HTML、JavaScript 求值和已注册的字符串回调。Android 截图不包含 Chromium 的 DOM。原生可见性判断不等于像素无遮挡，Flutter 自绘元素也不保证有语义节点。用可观察的状态断言验证操作结果。
- 该链路没有模拟真实支付、短信、第三方应用跳转或全部系统行为。请在独立测试环境验证相应业务。保留真机验收。
