import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import models
from engine import Error


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.received = json.loads(
            self.rfile.read(int(self.headers["Content-Length"]))
        )
        self.send_response(200)
        self.end_headers()
        if self.server.received.get("stream"):
            self.wfile.write(
                b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\ndata: [DONE]\n\n'
            )
        else:
            self.wfile.write(
                b'{"choices":[{"message":{"content":"ok"}}],"content":[{"text":"ok"}],"output":[{"content":[{"text":"ok"}]}]}'
            )

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(
            b'{"data":[{"id":"paid","pricing":{"prompt":"0.000001","completion":"0.000002"},"context_length":32000},{"id":"good:free","pricing":{"prompt":"0","completion":"0"}}]}'
        )


class ModelTests(unittest.TestCase):
    def setUp(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.server = server
        self.url = "http://127.0.0.1:" + str(server.server_port) + "/v1"
        self.enterContext(
            patch.object(models.keyring, "get_password", return_value=None)
        )
        self.enterContext(
            patch.dict(models.ENDPOINTS, {k: self.url for k in models.ENDPOINTS})
        )

    def test_adapters(self):
        for provider in [*models.ENDPOINTS, "Chat Completions", "Responses"]:
            c = {
                "provider": provider,
                "model": "" if provider == "OpenRouter" else "test",
                "url": self.url,
            }
            self.assertEqual(
                models.chat(c, [{"role": "user", "content": "example"}]), "ok"
            )
            if provider == "OpenRouter":
                self.assertEqual(self.server.received["model"], "good:free")
                self.assertEqual(
                    self.server.received["provider"]["max_price"]["prompt"], 0
                )
        with self.assertRaises(Error):
            models.endpoint({"provider": "Borrowed", "url": self.url})

    def test_auto_prices(self):
        c = {"provider": "OpenRouter", "model": "paid", "allowPaid": True}
        cost, prices = models.auto_cost(c, [])
        self.assertAlmostEqual(cost, 0.040192)
        self.assertEqual(prices, {"prompt": 1, "completion": 2})
        with self.assertRaises(Error):
            models.auto_cost(dict(c, allowPaid=False), [])

    def test_compare_free(self):
        reply = json.dumps(
            [
                {"title": "search", "body": "test search"},
                {"title": "empty", "body": "test empty"},
            ]
        )
        with patch.object(models, "chat", return_value=reply):
            ranking = models.benchmark()
        self.assertEqual(ranking[0]["score"], 3)
        self.assertEqual(ranking[0]["model"], "good:free")

    def test_tls_relay(self):
        openssl = shutil.which("openssl") or "C:/Program Files/Git/usr/bin/openssl.exe"
        if not Path(openssl).exists():
            self.skipTest("OpenSSL unavailable")
        with tempfile.TemporaryDirectory() as temp:
            cert, key = [str(Path(temp) / name) for name in ["test.pem", "test.key"]]
            subprocess.run(
                [
                    openssl,
                    "req",
                    "-x509",
                    "-newkey",
                    "rsa:2048",
                    "-nodes",
                    "-subj",
                    "/CN=localhost",
                    "-addext",
                    "subjectAltName=IP:127.0.0.1",
                    "-days",
                    "1",
                    "-keyout",
                    key,
                    "-out",
                    cert,
                ],
                check=True,
                capture_output=True,
            )
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            url = f"https://127.0.0.1:{port}/v1"
            self.enterContext(
                patch.object(
                    models,
                    "config",
                    return_value={"Fast": {"provider": "Ollama", "model": "test"}},
                )
            )
            info = models.relay(
                {
                    "enable": True,
                    "host": "127.0.0.1",
                    "port": port,
                    "role": "Fast",
                    "limit": 1,
                    "cert": cert,
                    "keyfile": key,
                }
            )
            self.addCleanup(models.relay, {})
            with patch.dict(os.environ, SSL_CERT_FILE=cert):
                self.assertEqual(httpx.get(url + "/models").status_code, 401)
                with patch.object(
                    models.keyring, "get_password", return_value=info["token"]
                ):
                    out = list(
                        models.borrowed(
                            {"provider": "Borrowed", "model": "test", "url": url}, []
                        )
                    )
                    self.assertEqual(out, ["hello"])
                self.assertEqual(
                    httpx.post(
                        url + "/chat/completions",
                        headers={"authorization": "Bearer " + info["token"]},
                        json={"model": "other"},
                    ).status_code,
                    403,
                )
                self.assertEqual(httpx.get(url + "/../api/state").status_code, 404)
                models.relay({})
                self.assertFalse(models.relay_status())
