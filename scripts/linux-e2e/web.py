"""Headless Chromium peer for the optional APKSim WebView socket."""
import asyncio
import base64
import json
import re
from urllib.parse import urlsplit


def unpack(value):
    return base64.b64decode(value, validate=True).decode()


def pack(value):
    return base64.b64encode(value.encode()).decode()


class Browser:
    def __init__(self, online, domains):
        self.online = online
        self.domains = [s.strip().lower() for s in domains.split(",")] if domains.strip() else []
        if any(not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", s) for s in self.domains):
            raise ValueError("invalid domain list")
        self.pages = []
        self.errors = []
        self.tasks = set()

    def allowed(self, url):
        try:
            u = urlsplit(url)
            host = u.hostname
            return bool(self.online and u.scheme == "https" and host and u.username is None
                        and u.port in (None, 443) and re.fullmatch("[a-z0-9.-]+", host)
                        and (not self.domains or any(host == s or host.endswith("." + s) for s in self.domains)))
        except ValueError:
            return False

    async def start(self):
        from playwright.async_api import async_playwright
        self.driver = await async_playwright().start()
        self.browser = await self.driver.chromium.launch(headless=True)
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0, limit=4194306)
        return str(self.server.sockets[0].getsockname()[1])

    async def close(self):
        if hasattr(self, "server"):
            self.server.close()
            await self.server.wait_closed()
            for task in list(self.tasks):
                task.cancel()
            await asyncio.gather(*list(self.tasks), return_exceptions=True)
        if hasattr(self, "browser"):
            await self.browser.close()
        if hasattr(self, "driver"):
            await self.driver.stop()

    def visible(self):
        return [p for p in self.pages if p.rect and p.page and not p.page.is_closed()]

    async def handle(self, reader, writer):
        if len(self.pages) >= 8:
            writer.close()
            return
        peer = Peer(self, writer)
        self.pages.append(peer)
        task = asyncio.current_task()
        self.tasks.add(task)
        try:
            while line := await reader.readline():
                await peer.receive(line.decode("ascii").rstrip("\n"))
                await writer.drain()
        except (ConnectionError, asyncio.CancelledError):
            pass
        except Exception as exc:
            self.errors.append(type(exc).__name__)
            if not writer.is_closing():
                peer.event("error", "navigation")
        finally:
            self.pages.remove(peer)
            writer.close()
            if peer.page:
                await peer.page.context.close()
            self.tasks.discard(task)


class Peer:
    def __init__(self, host, writer):
        self.host, self.writer = host, writer
        self.page = self.rect = self.last_load = None
        self.bindings = []
        self.enabled = False

    def event(self, name, value):
        if not self.writer.is_closing():
            self.writer.write(f"{name} {pack(value)}\n".encode())

    async def route(self, route):
        if self.host.allowed(route.request.url):
            await route.continue_()
        else:
            await route.abort()

    async def load(self, parts):
        kind, enabled, encoded = parts[:3]
        url = unpack(encoded)
        if url != "about:blank" and not self.host.allowed(url):
            self.event("error", "origin")
            return
        if self.page:
            await self.page.context.close()
        self.enabled = enabled == "1"
        context = await self.host.browser.new_context(java_script_enabled=self.enabled,
                                                      service_workers="block", accept_downloads=False)
        await context.route("**/*", self.route)
        await context.route_web_socket("**/*", lambda ws: ws.close())
        self.page = page = await context.new_page()
        page.set_default_timeout(10000)
        await self.resize()
        self.event("start", url)
        if kind == "asset" and self.enabled and self.bindings:
            # Only the original bundled, top-level document may call Java.
            methods = {key for _, _, key in self.bindings}

            def invoke(source, key, args):
                frame = source["frame"]
                if (source["page"] is page and frame == page.main_frame and frame.url == "about:blank"
                        and type(key) is int and key in methods and isinstance(args, list)
                        and all(isinstance(x, str) for x in args)):
                    self.event("invoke " + str(key), json.dumps(args))

            await page.expose_binding("__apkInvoke", invoke)
            await page.evaluate("""rows => {
                for (const [name,method,key] of rows) {
                    if (!(name in window)) window[name] = Object.create(null);
                    if (Object.getPrototypeOf(window[name]) === null)
                        window[name][method] = (...args) => window.__apkInvoke(key,args);
                }
            }""", self.bindings)
        if kind == "url":
            await page.goto(url)
        else:
            html = unpack(parts[3])
            if url != "about:blank":
                from html import escape
                html = '<base href="' + escape(url) + '">' + html
            await page.set_content(html)
        self.event("title", await page.title())
        self.event("progress", "100")
        self.event("finish", page.url if kind == "url" else url)

    async def resize(self):
        if self.rect and self.page:
            _, _, width, height = self.rect
            await self.page.set_viewport_size(dict(width=width, height=height))

    async def receive(self, line):
        parts = line.split(" ")
        op = parts[0]
        if op == "bindings":
            self.bindings = json.loads(unpack(parts[1]))
        elif op == "rect":
            x, y, w, h = map(int, parts[1:])
            if 0 < w <= 4096 and 0 < h <= 4096:
                self.rect = (x, y, w, h)
                await self.resize()
        elif op == "hide":
            self.rect = None
        elif op in {"asset", "html", "url"}:
            self.last_load = parts
            await self.load(parts)
        elif op == "reload" and self.last_load:
            await self.load(self.last_load)
        elif op == "eval":
            result = "null"
            if self.enabled and self.page:
                try:
                    value = await asyncio.wait_for(self.page.evaluate("s => (0,eval)(s)", unpack(parts[2])), 8)
                    result = json.dumps(value, allow_nan=False)
                except Exception:
                    # Android returns null for an invalid script or non-JSON value.
                    pass
            self.event("result " + parts[1], result)
