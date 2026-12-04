import os
import unittest
from unittest import mock

import server_core
from server_core import TOOLS, build_request, execute_tool


class KlingCatalogTests(unittest.TestCase):
    def test_tool_names_are_honest(self):
        names = {t["name"] for t in TOOLS}
        self.assertEqual(
            names,
            {"kling_text_to_video", "kling_keyframe_to_video", "kling_reference_to_video", "kling_get_result"},
        )
        self.assertFalse(any("5" in n for n in names))

    def test_default_routes_are_kling_4(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("KLING_MODEL", None)
            self.assertEqual(build_request("kling_text_to_video", {"prompt": "x"})[0], "kling-4.0-text-to-video")
            e, p = build_request(
                "kling_keyframe_to_video", {"prompt": "x", "image_url": "https://i.test/a.jpg", "last_image": "https://i.test/b.jpg"}
            )
            self.assertEqual(e, "kling-4.0-keyframe-to-video")
            self.assertEqual(p["last_image"], "https://i.test/b.jpg")
            e, _ = build_request("kling_reference_to_video", {"prompt": "x", "images_list": ["https://i.test/a.jpg"]})
            self.assertEqual(e, "kling-4.0-reference-to-video")

    def test_model_env_overrides_prefix(self):
        with mock.patch.dict(os.environ, {"KLING_MODEL": "kling-4.0-flash"}):
            self.assertEqual(build_request("kling_text_to_video", {"prompt": "x"})[0], "kling-4.0-flash-text-to-video")

    def test_validation(self):
        with self.assertRaises(ValueError):
            build_request("kling_text_to_video", {"prompt": "x", "duration": 2})
        with self.assertRaises(ValueError):
            build_request("kling_text_to_video", {"prompt": "x", "duration": 31})
        build_request("kling_text_to_video", {"prompt": "x", "duration": 30, "aspect_ratio": "21:9", "resolution": "4k"})
        with self.assertRaises(ValueError):
            build_request("kling_text_to_video", {"prompt": "x", "resolution": "2k"})
        with self.assertRaises(ValueError):
            build_request("kling_text_to_video", {"prompt": "x", "aspect_ratio": "auto"})
        with self.assertRaises(ValueError):
            build_request("kling_text_to_video", {"prompt": "  "})
        with self.assertRaises(ValueError):
            build_request("kling_text_to_video", {"prompt": "x", "bogus": 1})
        with self.assertRaises(ValueError):
            build_request("kling_keyframe_to_video", {"prompt": "x"})
        with self.assertRaises(ValueError):
            build_request("kling_get_result", {"request_id": "a"})

    def test_reference_rules(self):
        with self.assertRaises(ValueError):
            build_request("kling_reference_to_video", {"prompt": "x"})
        with self.assertRaises(ValueError):  # at most 10 images
            build_request("kling_reference_to_video", {"prompt": "x", "images_list": ["https://a.test/a.jpg"] * 11})
        build_request("kling_reference_to_video", {"prompt": "x", "videos_list": ["https://v.test/a.mp4"], "aspect_ratio": "auto"})


class FakeResponse:
    def __init__(self, body, ok=True, status=200):
        self._body, self.ok, self.status_code = body, ok, status

    def json(self):
        return self._body


class ClientTests(unittest.TestCase):
    def test_submit_and_poll_use_documented_urls(self):
        calls = []

        def fake(method, url, **kw):
            calls.append((method, url, kw["headers"]["x-api-key"]))
            if method == "POST":
                return FakeResponse({"request_id": "r1", "status": "queued"})
            return FakeResponse({"status": "completed", "video": "https://v.test/o.mp4"})

        with mock.patch("server_core.requests.request", side_effect=fake):
            out = execute_tool("kling_text_to_video", {"prompt": "x"}, "k")
            self.assertEqual(out, {"request_id": "r1", "status": "queued"})
            res = execute_tool("kling_get_result", {"request_id": "r1"}, "k")
            self.assertEqual(res["status"], "completed")
        self.assertEqual(calls[0][:2], ("POST", f"{server_core.API_BASE}/{server_core.endpoint_for('kling_text_to_video')}"))
        self.assertEqual(calls[1][:2], ("GET", f"{server_core.API_BASE}/predictions/r1/result"))
        self.assertTrue(server_core.API_BASE.startswith("https://api.muapi.ai/api/v1") or "MUAPI_BASE_URL" in os.environ)

    def test_missing_key(self):
        with self.assertRaises(ValueError):
            execute_tool("kling_text_to_video", {"prompt": "x"}, "")

    def test_http_error_is_sanitised(self):
        with mock.patch("server_core.requests.request", return_value=FakeResponse({"error": {"code": "NO_CREDITS"}}, ok=False, status=402)):
            with self.assertRaises(server_core.MuApiError) as cm:
                execute_tool("kling_text_to_video", {"prompt": "x"}, "k")
            self.assertEqual(cm.exception.code, "NO_CREDITS")


if __name__ == "__main__":
    unittest.main()
