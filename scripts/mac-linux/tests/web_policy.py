"""Drive the macOS WebKit window with synthetic pages, without an APK or a login."""
import base64
import os
import struct
import subprocess
import sys
from pathlib import Path


def encode(value):
    return base64.b64encode(value.encode()).decode()


def page(url):
    # An HTML document with a base URL exercises the same navigation policy
    # as a remote page without downloading it.
    html = "<html><body>WebKit policy test</body></html>"
    payload = f"1 html 1 {encode(url)} {encode(html)}".encode()
    sys.stdout.buffer.write(struct.pack(">I", len(payload) | 0x80000000) + payload)
    sys.stdout.buffer.flush()
    for line in sys.stdin:
        if line.startswith("web 1 finish "):
            return 0
        if line.startswith("web 1 error "):
            return 2
    return 3


def check(url, domains, allowed, online=True):
    env = os.environ.copy()
    env.pop("APKSIM_WEB_DOMAINS", None)
    if domains is not None:
        env["APKSIM_WEB_DOMAINS"] = domains
    args = ["work/mac-linux/Window", sys.executable, str(Path(__file__).resolve()), url]
    if online:
        args += ["bridge", "APKSIM_MAC_WEB=1"]
    else:
        env["APKSIM_LOCAL_WEB_TEST"] = "1"
    result = subprocess.run(args, env=env, capture_output=True, timeout=12)
    expected = b"WebKit event: finish" if allowed else b"WebKit blocked unsupported origin"
    if expected not in result.stderr:
        raise AssertionError((url, domains, result.stderr[-400:]))
    print("PASS", "allow" if allowed else "deny", url, domains, flush=True)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        # Always exit cleanly so the test window won't show an exit alert.
        page(sys.argv[1])
    else:
        check("https://cdn.example.org/", None, True)
        check("https://cdn.example.org/", " example.ORG ,example.net", True)
        check("https://notexample.org/", "example.org", False)
        check("https://example.org/", "invalid!", False)
        check("http://example.org/", None, False)
        check("https://example.org:8080/", None, False)
        check("https://example.org/", None, False, online=False)
