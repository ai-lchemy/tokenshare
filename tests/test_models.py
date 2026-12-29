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

    @patch.object(models, "executable", side_effect=lambda argv: argv)
    @patch.object(models.subprocess, "run")
    def test_codex_oauth(self, run, executable):
        def status(code, text):
            return subprocess.CompletedProcess([], code, "", text)

        run.return_value = status(0, "Logged in using an API key")
        with self.assertRaisesRegex(Error, "different login"):
            models.codex_auth(True)
        with self.assertRaisesRegex(Error, "Sign in"):
            models.chat({"provider": models.OAUTH}, [])
        self.assertEqual(run.call_count, 2)

        run.side_effect = [
            status(1, "Not logged in"), status(0, "success"),
            status(0, "Logged in using ChatGPT"),
        ]
        self.assertEqual(models.codex_auth(True), {"connected": True})
        self.assertEqual(run.call_args_list[-2].args[0], ["codex", "login"])

    @patch.object(models, "executable", side_effect=lambda argv: argv)
    @patch.object(models, "codex_auth", return_value={"connected": True})
    def test_codex_picker(self, auth, executable):
        import io

        with patch.object(models.subprocess, "Popen") as spawn:
            proc = spawn.return_value.__enter__.return_value
            proc.stdin = io.StringIO()
            proc.stdout = io.StringIO(
                '{"id":1,"result":{}}\n'
                '{"method":"notice"}\n'
                '{"id":2,"result":{"data":[{"model":"internal","hidden":true}],"nextCursor":"b"}}\n'
                '{"id":3,"result":{"data":[{"model":"sample","displayName":"Sample"}]}}\n'
            )
            self.assertEqual(models.codex_models(), {"sample": "Sample"})
            self.assertEqual(json.loads(proc.stdin.getvalue().splitlines()[-1])["params"],
                             {"cursor": "b"})
        with patch.object(models.subprocess, "run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, "ok", "")
            models.chat({"provider": models.OAUTH, "model": "sample"}, [])
            self.assertIn("--model=sample", run.call_args.args[0])

    def test_openai_session(self):
        self.enterContext(patch.object(models, "_session_key", None))
        self.enterContext(patch.object(models.keyring, "set_password",
                                       side_effect=models.keyring.errors.InitError()))
        save = self.enterContext(patch.object(models, "save"))
        fast = {"provider": "OpenAI", "model": "gpt-6-luna"}
        smart = dict(fast, model="gpt-5.4-mini")
        with self.assertRaisesRegex(Error, "API key"):
            models.catalog(fast)
        fast["key"] = "stub-secret"
        self.assertIn("paid", models.catalog(fast))
        result = models.configure({"Fast": fast, "Smart": smart})
        self.assertTrue(result["sessionOnly"])
        self.assertNotIn("stub-secret", repr(save.call_args))
        for c in (fast, smart):
            self.assertEqual(models.credentials(c)[1]["Authorization"], "Bearer stub-secret")
            self.assertEqual(models.chat(c, [{"role": "user", "content": "Hi"}]), "ok")
            self.assertEqual(self.server.received["model"], c["model"])
            if c is fast:
                self.assertEqual(self.server.received["reasoning_effort"], "none")

    def test_adapters(self):
        for provider in [*models.ENDPOINTS, "Chat Completions", "Responses"]:
            c = {
                "provider": provider,
                "key": "stub" if provider == "OpenAI" else "",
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
