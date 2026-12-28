from pathlib import Path
from email.message import Message
from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from http.client import HTTPConnection
from threading import Thread
from http.server import ThreadingHTTPServer
from unittest.mock import Mock, patch

import kivrenza
from kivrenza_play import GALLERY, Handler, execute, worker

ROOT = Path(__file__).resolve().parent


def local_request(framing):
    handler = Handler.__new__(Handler)
    handler.server = SimpleNamespace(server_port=12345)
    handler.path = "/run"
    handler.headers = Message()
    for key, value in [("Host", "127.0.0.1:12345"), ("Origin", "http://127.0.0.1:12345"),
                       ("Content-Type", "application/json"), *framing]:
        handler.headers[key] = value
    return handler


class PlaygroundTests(unittest.TestCase):
    def test_worker_bounds_encoded_response(self):
        app = "kivrenza_play"
        for response, expected in (({"report": "ok"}, 0), ({"report": "é"*100}, 2)):
            with self.subTest(response_size=len(response["report"])):
                output = BytesIO()
                with (patch(app+".MAX_BODY", 64),
                      patch(app+".handle_request", return_value=response),
                      patch(app+".sys.stdin", SimpleNamespace(buffer=BytesIO(b"{}"))),
                      patch(app+".sys.stdout", SimpleNamespace(buffer=output))):
                    self.assertEqual(worker(), expected)
                if expected:
                    self.assertEqual(output.getvalue(), b"")
                else:
                    self.assertEqual(json.loads(output.getvalue()), response)

    def test_worker_bounds_input_before_parsing(self):
        app = "kivrenza_play"
        with (patch(app+".MAX_BODY", 12),
              patch(app+".handle_request") as handler,
              patch(app+".sys.stdin", SimpleNamespace(buffer=BytesIO(b" "*13)))):
            self.assertEqual(worker(), 2)
        handler.assert_not_called()

    def test_rejected_request_framing_skips_worker(self):
        for framing in ([], [("Content-Length", "2"), ("Content-Length", "2")],
                        [("Content-Length", "2"), ("Transfer-Encoding", "chunked")]):
            with self.subTest(framing=framing):
                handler = local_request(framing)
                with patch.object(handler, "send") as send, patch("kivrenza_play.run") as execute:
                    handler.do_POST()
                self.assertEqual(send.call_args.args[0], 400)
                execute.assert_not_called()

    def test_incomplete_or_idle_body_skips_worker(self):
        for expected, stream in ((400, BytesIO(b"{")), (408, Mock(read=Mock(side_effect=TimeoutError)))):
            with self.subTest(status=expected):
                handler = local_request([("Content-Length", "2")])
                handler.rfile = stream
                with patch.object(handler, "send") as send, patch("kivrenza_play.run") as execute:
                    handler.do_POST()
                self.assertEqual(send.call_args.args[0], expected)
                execute.assert_not_called()

    def test_examples(self):
        for name, source in GALLERY["examples"].items():
            with self.subTest(name=name):
                self.assertEqual((ROOT/name).read_text(), source.replace("\r\n", "\n"))
                result = execute({"source": source})
                reference = kivrenza.run(ROOT/name, workers=1)
                for k in ("program_sha256", "csv_sha256"):
                    result.pop(k, None)
                    reference.pop(k, None)
                self.assertEqual(result, reference)

    def test_in_memory_only(self):
        for key in ("demo.kvz", "effect.kvz"):
            source = GALLERY["examples"][key]
            filename = source.split('"')[1]
            with self.assertRaisesRegex(ValueError, "CSV"):
                execute({"source":source.replace(filename, "../README.md")})

    def test_isolation(self):
        request = {"source":GALLERY["examples"]["demo.kvz"]}
        upload = dict(name="appointments.csv",content="year,days\n2025,20\n2026,19\n")
        self.assertEqual(execute(dict(request, upload=upload))["minimum"], 1)
        self.assertEqual(execute(request)["minimum"], 2)

    def test_http(self):
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(srv.server_close)
        Thread(target=srv.serve_forever,daemon=True).start()
        self.addCleanup(srv.shutdown)
        def call(method,path,origin=None,body=None):
            conn = HTTPConnection(*srv.server_address, timeout=20)
            try:
                conn.request(method,path,None if body is None else json.dumps(body),headers={
                    "Content-Type":"application/json",
                    "Origin":origin or f"http://127.0.0.1:{srv.server_port}"})
                r = conn.getresponse()
                return r.status,r.read(),r.headers
            finally:
                conn.close()
        for url in ("/","/app.js","/style.css","/gallery.json","/docs/","/docs/kivrenza.png","/docs/site.js","/docs/site.css"):
            self.assertEqual(call("GET",url)[0],200)
        self.assertEqual(call("GET","/../kivrenza.py")[0],404)
        self.assertEqual(call("POST","/run","https://example.org")[0],403)
        status,data,headers = call("POST","/run",body={"source":GALLERY["examples"]["demo.kvz"]})
        self.assertEqual(status,200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(json.loads(data)["report"]["minimum"],2)
