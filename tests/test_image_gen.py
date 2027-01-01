"""Image-gen tests — fake transport, no network, no keys."""
import base64
import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from personal_ai import image_gen  # noqa: E402

PNG = b"\x89PNG-fake"


def photo_bytes(width=1200, height=900):
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(buf, "JPEG")
    return buf.getvalue()


def cf_ok(method, url, headers=None, body=None, timeout=60):
    assert "api.cloudflare.com" in url
    return 200, "application/json", json.dumps(
        {"result": {"image": base64.b64encode(PNG).decode()}}).encode()


def cf_fail_then_pollinations(method, url, headers=None, body=None,
                             timeout=60):
    if "cloudflare" in url:
        return 500, "application/json", b"{}"
    return 200, "image/jpeg", PNG


ENV = {"PA_IMAGE_ENABLED": "1", "CLOUDFLARE_ACCOUNT_ID": "acct",
       "CLOUDFLARE_API_TOKEN": "token"}


class ImageGenTests(unittest.TestCase):
    def setUp(self):
        image_gen._cache.clear()
        image_gen._flights.clear()
        image_gen._quota.__init__()

    def test_flag_off_refuses(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(image_gen.ImageError) as ctx:
                image_gen.generate_image("u1", "a red orb", http=cf_ok)
        self.assertEqual(ctx.exception.status, 503)

    def test_cloudflare_primary_and_cache(self):
        with mock.patch.dict(os.environ, ENV, clear=True):
            first = image_gen.generate_image("u1", "a red orb", http=cf_ok)
            second = image_gen.generate_image("u1", "a red orb", http=cf_ok)
        self.assertEqual(first["provider"], "cloudflare")
        self.assertEqual(base64.b64decode(first["image_base64"]), PNG)
        self.assertFalse(first["cached"])
        self.assertTrue(second["cached"])

    def test_schnell_payload_has_no_dimensions(self):
        seen = {}
        def capture(method, url, headers=None, body=None, timeout=60):
            seen.update(url=url, body=json.loads(body))
            return cf_ok(method, url, headers, body, timeout)
        with mock.patch.dict(os.environ, ENV, clear=True):
            image_gen.generate_image("u1", "a red orb", "portrait",
                                     http=capture)
        self.assertTrue(seen["url"].endswith(
            "/ai/run/@cf/black-forest-labs/flux-1-schnell"))
        self.assertEqual(seen["body"],
                         {"prompt": "a red orb", "steps": 4})

    def test_fallback_carries_safe_cloudflare_diagnostic(self):
        def fail_then_ok(method, url, headers=None, body=None, timeout=60):
            if "cloudflare" in url:
                return 400, "application/json", json.dumps(
                    {"success": False, "errors": [
                        {"code": 1001,
                         "message": "invalid width token=secret-value"}]}
                ).encode()
            return 200, "image/jpeg", PNG
        with mock.patch.dict(os.environ, ENV, clear=True):
            result = image_gen.generate_image("u1", "a red orb",
                                              http=fail_then_ok)
        self.assertEqual(result["provider"], "pollinations-slow-free")
        self.assertIn("Cloudflare HTTP 400, code 1001",
                      result["primary_diagnostic"])
        self.assertNotIn("secret-value", result["primary_diagnostic"])

    def test_pollinations_fallback(self):
        with mock.patch.dict(os.environ, ENV, clear=True):
            result = image_gen.generate_image(
                "u1", "a red orb", http=cf_fail_then_pollinations)
        self.assertEqual(result["provider"], "pollinations-slow-free")

    def test_owner_rules_block_and_prefix(self):
        env = {**ENV, "PA_IMAGE_OWNER_RULES_JSON": json.dumps(
            {"blocked_terms": ["forbidden"], "style_prefix": "luxury"})}
        seen = {}

        def capture(method, url, headers=None, body=None, timeout=60):
            seen["prompt"] = json.loads(body)["prompt"]
            return cf_ok(method, url, headers, body, timeout)

        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(image_gen.ImageError):
                image_gen.generate_image("u1", "a forbidden thing",
                                         http=capture)
            image_gen.generate_image("u1", "red orb", http=capture)
        self.assertEqual(seen["prompt"], "luxury red orb")

    def test_content_type_and_quota_refund_on_failure(self):
        def both_fail(method, url, headers=None, body=None, timeout=60):
            return 500, "application/json", b"{}"
        env = {**ENV, "PA_IMAGE_PER_USER_DAY": "1"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(image_gen.ImageError):
                image_gen.generate_image("u1", "boom", http=both_fail)
            # Refunded: the one daily slot is still available.
            ok = image_gen.generate_image("u1", "red orb", http=cf_ok)
        self.assertEqual(ok["content_type"], "image/png")

    def test_network_error_is_502_not_crash(self):
        import urllib.error
        with mock.patch.dict(os.environ, ENV, clear=True), \
             mock.patch("urllib.request.urlopen",
                        side_effect=urllib.error.URLError("down")):
            with self.assertRaises(image_gen.ImageError) as ctx:
                image_gen._http("GET", "https://example.invalid/x")
        self.assertEqual(ctx.exception.status, 502)

    def test_bad_quota_env_falls_back_to_defaults(self):
        env = {**ENV, "PA_IMAGE_PER_USER_DAY": "lots",
               "PA_IMAGE_OWNER_RULES_JSON": "not json"}
        with mock.patch.dict(os.environ, env, clear=True):
            rules = image_gen.OwnerRules.from_env()
        self.assertEqual((rules.per_user_day, rules.blocked_terms),
                         (5, []))  # owner rules empty by default

    def test_per_user_quota(self):
        env = {**ENV, "PA_IMAGE_PER_USER_DAY": "1"}
        with mock.patch.dict(os.environ, env, clear=True):
            image_gen.generate_image("u1", "one", http=cf_ok)
            with self.assertRaises(image_gen.ImageError) as ctx:
                image_gen.generate_image("u1", "two", http=cf_ok)
        self.assertEqual(ctx.exception.status, 429)

    def _mask(self, img):
        from PIL import Image, ImageDraw
        mask = Image.new("L", img.size, 0)
        ImageDraw.Draw(mask).rectangle(
            [img.width // 4, img.height // 4,
             3 * img.width // 4, 3 * img.height // 4], fill=255)
        return mask

    def test_background_cutout_primary_exact_subject(self):
        seen = {}
        def capture(method, url, headers=None, body=None, timeout=60):
            seen.update(url=url, body=json.loads(body))
            return 200, "application/json", json.dumps({"result": {
                "image": base64.b64encode(
                    photo_bytes(1024, 1024)).decode()}}).encode()
        with mock.patch.dict(os.environ, ENV, clear=True), \
             mock.patch.object(image_gen, "_cutout_mask",
                               side_effect=self._mask):
            result = image_gen.edit_image_background(
                "u1", "beachfront villa at sunset", photo_bytes(),
                http=capture)
        self.assertEqual(result["provider"], "cutout+cloudflare")
        self.assertIn("flux-1-schnell", seen["url"])  # bg only, no photo
        self.assertIn("Empty scenic background", seen["body"]["prompt"])
        self.assertNotIn("no people", seen["body"]["prompt"])
        import io
        from PIL import Image
        out = Image.open(io.BytesIO(
            base64.b64decode(result["image_base64"])))
        self.assertEqual(out.size, (1024, 768))
        # Center = original red subject pixels, preserved.
        r, g, b = out.convert("RGB").getpixel((512, 384))
        self.assertGreater(r, 150)
        self.assertLess(g, 90)

    def test_background_cloudflare_retry_simplified_prompt(self):
        prompts = []
        def http(method, url, headers=None, body=None, timeout=60):
            assert "cloudflare" in url  # never reaches Pollinations
            prompts.append(json.loads(body)["prompt"])
            if len(prompts) == 1:
                return 400, "application/json", json.dumps(
                    {"errors": [{"code": 3030,
                                 "message": "flagged"}]}).encode()
            return 200, "application/json", json.dumps({"result": {
                "image": base64.b64encode(
                    photo_bytes(1024, 1024)).decode()}}).encode()
        with mock.patch.dict(os.environ, ENV, clear=True), \
             mock.patch.object(image_gen, "_cutout_mask",
                               side_effect=self._mask):
            result = image_gen.edit_image_background(
                "u1", "luxury driveway at sunset", photo_bytes(),
                http=http)
        self.assertEqual(result["provider"], "cutout+cloudflare")
        self.assertEqual(len(prompts), 2)
        self.assertLess(len(prompts[1]), len(prompts[0]) + 80)
        self.assertIn("3030", result["primary_diagnostic"])
        self.assertIn("retry", result["primary_diagnostic"])

    def test_image_page_slow_free_note_only_for_pollinations(self):
        page = (Path(__file__).resolve().parent.parent / "web" /
                "app/dashboard/studio/image/page.tsx").read_text()
        # cutout+cloudflare must not be labelled slow free.
        self.assertIn('provider.includes("pollinations")', page)
        self.assertNotIn('provider !== "cloudflare"', page)
        self.assertIn("primary_diagnostic", page)

    def test_background_cutout_pollinations_fallback(self):
        def http(method, url, headers=None, body=None, timeout=60):
            if "cloudflare" in url:
                return 400, "application/json", json.dumps(
                    {"errors": [{"code": 3030,
                                 "message": "flagged"}]}).encode()
            return 200, "image/jpeg", photo_bytes(1024, 1024)
        with mock.patch.dict(os.environ, ENV, clear=True), \
             mock.patch.object(image_gen, "_cutout_mask",
                               side_effect=self._mask):
            result = image_gen.edit_image_background(
                "u1", "beach", photo_bytes(), http=http)
        self.assertEqual(result["provider"],
                         "cutout+pollinations-slow-free")
        self.assertIn("3030", result["primary_diagnostic"])

    def test_background_klein_last_fallback_multipart(self):
        seen = {}
        def capture(method, url, headers=None, body=None, timeout=60):
            seen.update(url=url, headers=headers, body=body)
            return cf_ok(method, url, headers, body, timeout)
        with mock.patch.dict(os.environ, ENV, clear=True), \
             mock.patch.object(
                 image_gen, "_cutout_mask",
                 side_effect=image_gen.ImageError(503, "no model")):
            result = image_gen.edit_image_background(
                "u1", "beachfront villa at sunset", photo_bytes(),
                http=capture)
        self.assertEqual(result["provider"], "cloudflare")
        self.assertIn("flux-2-klein-4b", seen["url"])
        self.assertIn("multipart/form-data", seen["headers"]["Content-Type"])
        self.assertIn(b'name="input_image_0"', seen["body"])
        self.assertIn(b"keep every person, vehicle", seen["body"])
        self.assertIn(b'name="width"\r\n\r\n1024', seen["body"])
        import io
        from PIL import Image
        start = seen["body"].index(b"\xff\xd8")
        end = seen["body"].rindex(b"\xff\xd9") + 2
        with Image.open(io.BytesIO(seen["body"][start:end])) as ref:
            self.assertLess(max(ref.size), 512)

    def test_background_edit_validation_and_refund(self):
        with mock.patch.dict(os.environ, ENV, clear=True):
            with self.assertRaises(image_gen.ImageError) as ctx:
                image_gen.edit_image_background(
                    "u1", "beach", b"not an image", http=cf_ok)
            self.assertEqual(ctx.exception.status, 422)
            with self.assertRaises(image_gen.ImageError) as ctx:
                image_gen.edit_image_background(
                    "u1", "beach", b"\xff\xd8\xff" + b"x" * (8 * 1024 * 1024),
                    http=cf_ok)
            self.assertEqual(ctx.exception.status, 413)
        env = {**ENV, "PA_IMAGE_PER_USER_DAY": "1"}
        def fail(method, url, headers=None, body=None, timeout=60):
            return 500, "application/json", b"{}"
        def bg_ok(method, url, headers=None, body=None, timeout=60):
            return 200, "application/json", json.dumps({"result": {
                "image": base64.b64encode(
                    photo_bytes(512, 512)).decode()}}).encode()
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(image_gen, "_cutout_mask",
                               side_effect=self._mask):
            with self.assertRaises(image_gen.ImageError):
                image_gen.edit_image_background(
                    "u1", "beach", photo_bytes(), http=fail)
            ok = image_gen.edit_image_background(
                "u1", "beach", photo_bytes(), http=bg_ok)
        self.assertEqual(ok["provider"], "cutout+cloudflare")

    def test_slow_cloudflare_races_pollinations_after_stagger(self):
        import time as _t
        calls = []
        def http(method, url, headers=None, body=None, timeout=60):
            if "cloudflare" in url:
                calls.append("cf"); _t.sleep(1.2)
                return cf_ok(method, url, headers, body, timeout)
            calls.append("pollinations")
            return 200, "image/jpeg", PNG
        env = {**ENV, "PA_IMAGE_FALLBACK_STAGGER_S": "0.2"}
        with mock.patch.dict(os.environ, env, clear=True):
            start = _t.time()
            result = image_gen.generate_image("u1", "slow orb",
                                              http=http)
            elapsed = _t.time() - start
        # Pollinations joined at 0.2s and won; no 1.2s CF wait.
        self.assertEqual(result["provider"], "pollinations-slow-free")
        self.assertLess(elapsed, 0.9)
        self.assertEqual(calls, ["cf", "pollinations"])

    def test_fast_cloudflare_never_starts_pollinations(self):
        calls = []
        def http(method, url, headers=None, body=None, timeout=60):
            calls.append(url)
            return cf_ok(method, url, headers, body, timeout)
        env = {**ENV, "PA_IMAGE_FALLBACK_STAGGER_S": "0.2"}
        with mock.patch.dict(os.environ, env, clear=True):
            result = image_gen.generate_image("u1", "fast orb",
                                              http=http)
        self.assertEqual(result["provider"], "cloudflare")
        self.assertEqual(len(calls), 1)

    def test_concurrent_identical_images_share_one_generation(self):
        import threading, time as _t
        calls = []
        def http(method, url, headers=None, body=None, timeout=60):
            calls.append(1); _t.sleep(0.3)
            return cf_ok(method, url, headers, body, timeout)
        results = []
        with mock.patch.dict(os.environ, ENV, clear=True):
            threads = [threading.Thread(
                target=lambda: results.append(
                    image_gen.generate_image("u1", "same orb",
                                             http=http)))
                for _ in range(3)]
            for t in threads: t.start()
            for t in threads: t.join()
        self.assertEqual(len(calls), 1)  # one provider call, one quota
        self.assertEqual(len(results), 3)
        self.assertEqual(
            sum(1 for r in results if r["cached"]), 2)

    def test_background_cutout_and_generation_run_in_parallel(self):
        import time as _t
        def slow_mask(img):
            _t.sleep(0.4); return self._mask(img)
        def http(method, url, headers=None, body=None, timeout=60):
            _t.sleep(0.4)
            return 200, "application/json", json.dumps({"result": {
                "image": base64.b64encode(
                    photo_bytes(1024, 1024)).decode()}}).encode()
        with mock.patch.dict(os.environ, ENV, clear=True), \
             mock.patch.object(image_gen, "_cutout_mask",
                               side_effect=slow_mask):
            start = _t.time()
            result = image_gen.edit_image_background(
                "u1", "beach", photo_bytes(), http=http)
            elapsed = _t.time() - start
        self.assertEqual(result["provider"], "cutout+cloudflare")
        self.assertLess(elapsed, 0.7)  # parallel, not 0.4 + 0.4


if __name__ == "__main__":
    unittest.main()
