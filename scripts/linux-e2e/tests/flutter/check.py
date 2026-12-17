"""Run the Flutter semantics fixture against a freshly built Linux E2E image."""
import json
from pathlib import Path
import subprocess
import sys

TOOLS = Path(__file__).resolve().parents[2]
APK, OUT = map(Path, sys.argv[1:])
OUT.mkdir(parents=True, exist_ok=False)


def run(name, plan, expected=None):
    report = OUT / name
    if isinstance(plan, list):
        path = OUT / (name + ".json")
        path.write_text(json.dumps(plan), encoding="utf-8")
        plan = path
    proc = subprocess.run([TOOLS / "test.sh", APK, plan, report])
    result = json.loads((report / "result.json").read_text())
    if expected is None:
        assert proc.returncode == 0 and "failure" not in result, result
    else:
        assert proc.returncode != 0 and result["failure"]["reason"] == expected, result
    return report


success = run("success", TOOLS / "examples/flutter-semantics.json")
nodes = json.loads((success / "02-flutter.json").read_text())
assert any(n["identifier"] == "save" and n["visible"] for n in nodes)
assert any(n.get("hint") == "输入昵称" and n["editable"] for n in nodes)
assert (success / "07-app.png").stat().st_size > 0
assert (success / "12-app.png").stat().st_size > 0
ready = {"flutterVisible": {"text": "等待提交"}}
field = {"editable": True}
scroll = {"scrollable": True}
run("replace-and-scroll", [
    ready,
    {"flutterFill": {"selector": field, "value": "first"}},
    {"flutterVisible": {"text": "first"}},
    {"flutterFill": {"selector": field, "value": ""}},
    {"flutterVisible": {"hint": "输入昵称"}},
    {"flutterFill": {"selector": field, "value": "第二次"}},
    {"flutterTap": {"text": "提交"}},
    {"flutterVisible": {"text": "已提交 第二次"}},
    {"flutterScroll": {"selector": scroll, "direction": "forward"}},
    {"flutterVisible": {"text": "完成"}},
    {"flutterScroll": {"selector": scroll, "direction": "backward"}},
    {"flutterVisible": {"text": "已提交 第二次"}},
])
run("ambiguous", [ready, {"flutterTap": {"class": "android.widget.Button"}}, ready],
    "Flutter tap: ambiguous")
run("disabled", [ready, {"flutterTap": {"text": "不可用"}}, ready], "Flutter tap: disabled")
run("invalid", [{"flutterVisible": {"enabled": "false"}}], "Invalid Flutter selector")
run("unchecked", [ready, {"flutterTap": {"identifier": "save"}}, {"screen": True}],
    "Missing final assertion")
print("PASS Flutter semantics and expected failure cases")
