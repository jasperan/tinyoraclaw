"""Regression: the proxy must reject browser cross-origin POSTs (no preflight for text/plain)."""
import http.client
import json
import sys
import threading
import types
import unittest

_calls = []


class _Resp:
    def model_dump(self):
        return {"ok": True}


class _Completions:
    def create(self, **kw):
        _calls.append(kw)
        return _Resp()


class _Client:
    class chat:  # noqa: N801
        completions = _Completions()


stub = types.ModuleType("oci_client")
stub.create_oci_client = lambda *a, **k: _Client()
sys.modules.setdefault("oci_client", stub)

import proxy  # noqa: E402


class OriginTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        proxy.OCIProxyHandler.client = _Client()
        cls.srv = proxy.ThreadedHTTPServer(("127.0.0.1", 0), proxy.OCIProxyHandler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def _post(self, headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port)
        c.request("POST", "/v1/chat/completions", body=json.dumps({"model": "m", "messages": []}), headers=headers)
        return c.getresponse().status

    def test_cross_origin_text_plain_rejected(self):
        _calls.clear()
        self.assertEqual(self._post({"Content-Type": "text/plain", "Origin": "http://attacker.example"}), 403)
        self.assertEqual(_calls, [])

    def test_no_origin_allowed(self):
        _calls.clear()
        self.assertEqual(self._post({"Content-Type": "application/json"}), 200)
        self.assertEqual(len(_calls), 1)


if __name__ == "__main__":
    unittest.main()
