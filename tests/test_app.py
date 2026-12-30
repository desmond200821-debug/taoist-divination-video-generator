import json
import os
import ssl
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from yuanm.certificates import create_certificate
from yuanm.render import render, templates
from yuanm import server


class AppTests(unittest.TestCase):
    def test_validation(self):
        data = {"name": "测试", "birthday": "2000-01-01", "date": "2026-01-01"}
        self.assertEqual(server.validate(data)["template"], "demo")
        with self.assertRaises(ValueError):
            server.validate({**data, "template": "../outside"})
        with self.assertRaises(ValueError):
            server.validate({**data, "name": "a\nb"})

    def test_certificate_and_https(self):
        with tempfile.TemporaryDirectory() as tmp:
            cert, key = create_certificate(Path(tmp))
            self.assertEqual(create_certificate(Path(tmp)), (cert, key))
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
            httpd.socket = context.wrap_socket(httpd.socket, server_side=True)
            httpd.jobs = server.Jobs()
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                client = ssl.create_default_context(cafile=str(cert))
                base = f"https://localhost:{httpd.server_port}"
                with urllib.request.urlopen(base + "/api/templates", context=client) as response:
                    self.assertEqual(json.load(response)[0]["id"], "demo")
                request = urllib.request.Request(base + "/api/jobs", data=b'{}',
                                                  headers={"Content-Type": "application/json"})
                with self.assertRaises(urllib.error.HTTPError) as error:
                    urllib.request.urlopen(request, context=client)
                self.assertEqual(error.exception.code, 400)
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join()

    @unittest.skipUnless(os.environ.get("TEST_RENDER") == "1", "需要 FFmpeg，设置 TEST_RENDER=1")
    def test_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / "result.mp4"
            render({"name": "Demo", "birthday": "2000-01-01", "date": "2026-01-01",
                    "template": "demo", "speak": False}, root, output, threading.Event())
            self.assertGreater(output.stat().st_size, 1000)


if __name__ == "__main__":
    unittest.main()
