"""Loopback-only HTTPS interface and serial rendering queue."""
import argparse
import json
import os
import queue
import ssl
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .certificates import create_certificate
from .render import render, templates

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "runtime"
TEMPLATES = ROOT / "templates"


class Jobs:
    def __init__(self):
        self.items = {}
        self.lock = threading.Lock()
        self.queue = queue.Queue(maxsize=50)
        threading.Thread(target=self.work, daemon=True).start()

    def submit(self, data):
        ident = uuid.uuid4().hex
        item = {"id": ident, "status": "queued", "cancel": threading.Event()}
        with self.lock:
            self.queue.put_nowait((item, data))
            self.items[ident] = item
        return ident

    def work(self):
        while True:
            item, data = self.queue.get()
            try:
                with self.lock:
                    if item["cancel"].is_set():
                        item["status"] = "cancelled"
                        continue
                    item["status"] = "running"
                render(data, TEMPLATES, RUNTIME / "videos" / (item["id"] + ".mp4"), item["cancel"])
                with self.lock:
                    item["status"] = "done"
            except Exception as exc:
                with self.lock:
                    item["status"] = "cancelled" if item["cancel"].is_set() else "failed"
                    item["error"] = str(exc)
            finally:
                self.queue.task_done()

    def list(self):
        with self.lock:
            return [{k: v for k, v in item.items() if k != "cancel"}
                    for item in self.items.values()]

    def cancel(self, ident):
        with self.lock:
            item = self.items.get(ident)
            if not item or item["status"] not in ("queued", "running"):
                return False
            item["cancel"].set()
            return True


def validate(data):
    if not isinstance(data, dict):
        raise ValueError("请求必须为对象")
    result = {}
    for key in ("name", "birthday", "date"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip() or len(value) > 40 or "\n" in value or "\r" in value:
            raise ValueError(f"{key} 必须为 1 至 40 个单行字符")
        result[key] = value.strip()
    template = data.get("template", "demo")
    if not isinstance(template, str) or template not in templates(TEMPLATES):
        raise ValueError("模板不存在")
    result["template"] = template
    result["speak"] = data.get("speak") is True
    return result


class Handler(BaseHTTPRequestHandler):
    server_version = "Yuanm"

    def log_message(self, format, *args):
        pass

    def send_bytes(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def json(self, status, data):
        self.send_bytes(status, json.dumps(data, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def allowed(self):
        host = self.headers.get("Host", "")
        try:
            parsed = urlsplit("https://" + host)
            if parsed.hostname not in ("localhost", "127.0.0.1") or parsed.port != self.server.server_port:
                return False
        except ValueError:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin == "https://" + host

    def do_GET(self):
        if not self.allowed():
            return self.json(403, {"error": "仅允许本机访问"})
        path = urlsplit(self.path).path
        if path == "/":
            return self.send_bytes(200, (ROOT / "index.html").read_bytes(), "text/html; charset=utf-8")
        if path == "/api/templates":
            return self.json(200, [{"id": k, "label": v["label"]} for k, v in templates(TEMPLATES).items()])
        if path == "/api/jobs":
            return self.json(200, self.server.jobs.list())
        if path.startswith("/videos/"):
            ident = path.removeprefix("/videos/")
            if len(ident) == 32 and all(c in "0123456789abcdef" for c in ident):
                file = RUNTIME / "videos" / (ident + ".mp4")
                if file.is_file():
                    self.send_response(200)
                    self.send_header("Content-Type", "video/mp4")
                    self.send_header("Content-Disposition", f'attachment; filename="{ident}.mp4"')
                    self.send_header("Content-Length", str(file.stat().st_size))
                    self.end_headers()
                    import shutil
                    with file.open("rb") as stream:
                        shutil.copyfileobj(stream, self.wfile)
                    return
        self.json(404, {"error": "未找到"})

    def do_POST(self):
        if not self.allowed() or self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.json(403, {"error": "请求被拒绝"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8192:
                raise ValueError("请求大小无效")
            data = json.loads(self.rfile.read(length))
            path = urlsplit(self.path).path
            if path == "/api/jobs":
                return self.json(202, {"id": self.server.jobs.submit(validate(data))})
            if path == "/api/cancel" and isinstance(data, dict):
                return self.json(200, {"cancelled": self.server.jobs.cancel(data.get("id"))})
            self.json(404, {"error": "未找到"})
        except (ValueError, TypeError, queue.Full) as exc:
            self.json(400, {"error": str(exc) or "队列已满"})


def main():
    parser = argparse.ArgumentParser(description="本地 HTTPS 视频合成")
    parser.add_argument("--port", type=int, default=8443)
    parser.add_argument("--cert", type=Path)
    parser.add_argument("--key", type=Path)
    args = parser.parse_args()
    if bool(args.cert) != bool(args.key):
        parser.error("--cert 和 --key 必须同时提供")
    cert, key = (args.cert, args.key) if args.cert else create_certificate(RUNTIME / "tls")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.jobs = Jobs()
    print(f"HTTPS 已启动 https://localhost:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
