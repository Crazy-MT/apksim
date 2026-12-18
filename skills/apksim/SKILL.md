---
name: apksim
description: 使用 APKSim 在 Linux Docker 云主机运行 Android APK、Flutter 控件、原生页面或 WebView 的无头 E2E 验收。适用于 vip_ai_member、mspay_flutter、LiveApp 的 APK 兼容性预检、自动选运行模式、冒烟、交互、截图、崩溃诊断和 JUnit 排查。需要真机、iOS 或仅做代码评审时不自动使用。
---

# APKSim 自动化验收

入口为本 Skill 目录下的 `scripts/run.py`。从项目当前目录用脚本绝对路径执行，保留项目相对路径。以下示例使用云端用户安装位置。

```bash
runner="${CODEX_HOME:-$HOME/.codex}/skills/apksim/scripts/run.py"
python3 "$runner" --doctor
python3 "$runner" --flutter-demo
python3 "$runner" --preflight --apk "$APK"
python3 "$runner" --apk "$APK" --plan "$PLAN" --profile hd
```

按任务选择命令。doctor 检查镜像和示例包，flutter-demo 运行独立 Flutter 示例，--self-test 检查内置原生页面及 WebView。指定应用时使用 --apk 和 --plan，报告不能用示例结果替代。--software 可请求 FlutterActivity 软件渲染，混合应用可能忽略。

## 预检与诊断

- 仅检查兼容性时用 --preflight --apk，读取包与本地 Docker 镜像，不启动应用。运行用例时自动预检。核对 preflight.json 的 sha256、libraries、usable_abis、missing_vs_union、warnings 和 selected。预检通过仅表示有匹配的架构与镜像，不能证明能启动或通过验收。
- 默认 --mode auto。在可用的 64 位架构中优先原生，另一架构的库名集合严格包含原生集合时优先库更全的一侧。可用 --mode native、--mode qemu-arm64 或 --image 限定已安装的镜像。自动模式不拉镜像、不重复执行用例。缺镜像时先查 --doctor，32 位包需另取兼容构建。
- 失败先看 diagnosis.json 的 category、index、step、exceptions、frames、hint 和 screenshots，再核对 result.json、junit.xml 与 preflight.json。区分 JNI、Java 异常、原生信号、ANR、内存、超时及普通断言。证据不足时说明无法确定根因。进程已退出时可能只有前序截图。不要自动重放登录、短信或支付。--failure-screen 0 关闭失败时额外截图。

## 执行

1. 先看项目规则和用户指定的 APK、构建产物、场景及已有用例。只对可信测试包执行。区分当前构建与历史示例，明确包名、路径和版本来源。如果没有可用的目标 APK，说明缺少的产物，不能用旧 APK 证明新代码。无需修改业务代码、切分支或在本机配置 Flutter 环境。
2. 若已有用例，先审查将触发的操作。若只有自然语言，按下方协议生成独立 UTF-8 JSON 数组，临时文件放在私有目录。没有明确目标状态时先用已知页面做只读探查，避免猜测点击位置。只在用户授权时接受协议或执行有副作用的操作。登录与验证交给用户或正式测试流程，不在用例中保存密码、验证码或支付信息。
3. 默认断网。明确需要授权测试环境时才传 --online。--web-domains 仅限制 WebView，不能限制原生网络。不要自动提交订单、付款或反复请求短信。失败后先定位到具体步骤，避免重放有副作用的动作。
4. 等待进程退出，云端预留至少 10 分钟并轮询正在执行的命令。每次启动容器都会从新状态开始。读取 REPORT_DIR 中的 result.json 和 junit.xml，检查最后一条业务断言并打开实际 PNG。核对文案和渲染状态，截图滞后、空白或缺失时明确报告。返回通过、失败、跳过、耗时、执行架构、报告目录和关键截图。区分云机 x86_64、应用 ARM64、真机和 GitLab 作业。默认报告目录为 ~/.local/state/apksim/reports，--reports 可以指定父目录。

## 用例协议

每步恰好一个操作。最后一次操作后必须有状态断言。截图和等待不算断言。参考 [Flutter 完整示例](assets/flutter-demo.json)。

- 原生 Android 使用 `{"visible":{"text":"账号登录"}}`、`{"tapNode":{"desc":"open-page"}}`，支持 text、desc、resId、class 精确匹配。activity 断言完整类名。screen 为 true 时保存当前截图。
- Flutter 使用 flutterVisible、flutterTap 配合 text、identifier、hint、label、class 或布尔 enabled、editable、clickable、checked、scrollable。flutterFill 替换文本，flutterScroll 按 forward 或 backward 滚动一步。flutterTree 保存可用的语义节点。flutterScreen 等待新帧后截图，静态页面可用 screen。原生弹窗和 Flutter 控件可能出现在同一个应用内。未暴露的语义节点不能保证定位。
- WebView 使用 webVisible 和 webClick 配合 CSS 选择器，webText 断言可见文本，webScreen 为 true 时保存网页截图。
- 需要额外操作时可用 tap [x,y]、swipe [x1,y1,x2,y2,毫秒]、type 字符串、back true、wait 毫秒，pixel [x,y,R,G,B,容差] 断言像素。坐标依赖 lite、fast、hd 档位。优先使用唯一语义选择器。
- 遇到 ambiguous 时增加条件，disabled 时确认前置状态。超时先排查页面类型、网络、ABI 与渲染模式。截图和控件树可能含个人数据，仅在需要时保存，分享前脱敏。
