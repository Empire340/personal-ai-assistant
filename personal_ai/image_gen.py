"""Image generation for Musk AI — wired as POST /image (api/core.py).

Plan: IMAGE_GENERATOR_PLAN.md (repo root).

Providers, in order:
  1. Cloudflare Workers AI (primary, free tier ~96-173 images/day shared
     across all users at 1024x1024, resets 00:00 UTC). Needs a Cloudflare
     account id + API token, server-side only.
  2. Pollinations Classic (fallback, no key, ~1 image / 45s per IP,
     weaker model — "slow free mode").

Owner rules layer: Musk's own rules sit BEFORE the provider. They are
empty/permissive by default and fully owner-configurable (env or admin
config later). Nothing here adds restrictions Musk did not set; the
provider's own filter underneath cannot be removed from our side —
running a model locally on a GPU is the only way to have owner rules
only (see plan).

Feature flag: PA_IMAGE_ENABLED must be "1" or generate_image() refuses
(503, honest "coming soon" until the host secrets are set + enabled).
"""
from __future__ import annotations

import base64
import io
import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

# --- Config (env names only; values live in host secret store) -----------
# PA_IMAGE_ENABLED=1                  master switch, default off
# CLOUDFLARE_ACCOUNT_ID=              Workers AI account
# CLOUDFLARE_API_TOKEN=               server-side only, never shipped to web
# PA_IMAGE_MODEL=@cf/black-forest-labs/flux-1-schnell   (volume, ~173/day)
#                or @cf/black-forest-labs/flux-2-klein-4b (quality, ~96/day)
# PA_IMAGE_PER_USER_DAY=5             owner quota per user per UTC day
# PA_IMAGE_GLOBAL_DAY=90              owner cap under the free allowance
# PA_IMAGE_EDIT_MODEL=@cf/black-forest-labs/flux-2-klein-4b (last fallback)
# PA_CUTOUT_MODEL_PATH=/app/models/u2netp.onnx  local background cutout
# PA_IMAGE_OWNER_RULES_JSON={}        e.g. {"blocked_terms":[...],
#                                          "style_prefix":"...", "max_prompt_chars":500}

DEFAULT_MODEL = "@cf/black-forest-labs/flux-1-schnell"
SIZES = {"square": (1024, 1024), "portrait": (832, 1216),
         "landscape": (1216, 832)}
EDIT_MODEL = "@cf/black-forest-labs/flux-2-klein-4b"
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_UPLOAD_PIXELS = 40_000_000


class ImageError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


@dataclass
class OwnerRules:
    """Musk's rules. Defaults add no restriction beyond quota/size."""
    blocked_terms: list = field(default_factory=list)
    style_prefix: str = ""          # prepended to every prompt, owner's words
    max_prompt_chars: int = 1000
    per_user_day: int = 5
    global_day: int = 90

    @classmethod
    def from_env(cls) -> "OwnerRules":
        def _int(name, default):
            try:
                return max(0, int(os.environ.get(name, str(default))))
            except ValueError:
                return default
        rules = cls(per_user_day=_int("PA_IMAGE_PER_USER_DAY", 5),
                    global_day=_int("PA_IMAGE_GLOBAL_DAY", 90))
        raw = os.environ.get("PA_IMAGE_OWNER_RULES_JSON", "").strip()
        if raw:
            try:
                data = json.loads(raw)
                rules.blocked_terms = [str(t).lower() for t in
                                       data.get("blocked_terms", [])]
                rules.style_prefix = str(data.get("style_prefix", ""))
                rules.max_prompt_chars = int(
                    data.get("max_prompt_chars", rules.max_prompt_chars))
            except (ValueError, TypeError):
                pass  # bad owner JSON must not take image gen down
        return rules

    def check(self, prompt: str) -> str:
        """Return the final prompt, or raise ImageError(422)."""
        prompt = " ".join(prompt.split())
        if not prompt:
            raise ImageError(422, "Describe the image first.")
        if len(prompt) > self.max_prompt_chars:
            raise ImageError(422, "That description is too long "
                                  f"({self.max_prompt_chars} characters max).")
        lowered = prompt.lower()
        for term in self.blocked_terms:
            if term and term in lowered:
                raise ImageError(422, "That request is blocked by the "
                                      "owner's image rules.")
        return f"{self.style_prefix} {prompt}".strip() \
            if self.style_prefix else prompt


class _Quota:
    """In-memory UTC-day counters. Resets on redeploy — acceptable for a
    free-tier guard; move to the store if image gen becomes a paid tier."""
    def __init__(self):
        self.day, self.per_user, self.total = "", {}, 0
        self.lock = threading.Lock()

    def _roll(self):
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if today != self.day:
            self.day, self.per_user, self.total = today, {}, 0

    def take(self, user_id: str, rules: OwnerRules):
        with self.lock:
            self._roll()
            if self.total >= rules.global_day:
                raise ImageError(429, "Today's free image allowance is "
                                      "used up. It resets at midnight UTC.")
            if self.per_user.get(user_id, 0) >= rules.per_user_day:
                raise ImageError(429, "You've reached today's image "
                                      f"limit ({rules.per_user_day}).")
            self.per_user[user_id] = self.per_user.get(user_id, 0) + 1
            self.total += 1

    def refund(self, user_id: str):
        """Provider failure must not burn the user's daily allowance."""
        with self.lock:
            self._roll()
            if self.per_user.get(user_id, 0) > 0:
                self.per_user[user_id] -= 1
            if self.total > 0:
                self.total -= 1


_quota = _Quota()
_cache: dict = {}  # sha(prompt|size) -> result; repeats are free
_CACHE_MAX = 64    # bounded: base64 images are large, FIFO evict
_cache_lock = threading.Lock()
_flights: dict = {}  # sha -> lock; identical concurrent requests share
                     # one provider call + one quota slot


def _http(method, url, headers=None, body=None, timeout=60):
    """Injectable in tests. Returns (status, content_type, bytes).

    Uses the pooled keep-alive transport (providers.open_request) so
    repeat Cloudflare calls skip a fresh TCP+TLS handshake.
    """
    from .providers import open_request
    req = urllib.request.Request(url, method=method, data=body,
                                 headers=headers or {})
    try:
        with open_request(req, timeout=timeout) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), \
                resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", ""), exc.read()
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ImageError(502, "The image provider could not be reached. "
                              "Try again.")


def _env(*names: str) -> str:
    for name in names:
        value = os.environ.get(name, "").strip().strip("\"'")
        if value:
            return value
    return ""


def _safe_provider_detail(status: int, data: bytes) -> str:
    """Cloudflare status/code/message only — never token/account/prompt."""
    detail = f"Cloudflare HTTP {status}"
    try:
        parsed = json.loads(data)
        errors = parsed.get("errors") or []
        if errors and isinstance(errors[0], dict):
            code = errors[0].get("code")
            message = str(errors[0].get("message", "")).strip()
            # Provider messages can echo request fields; keep a short,
            # single-line diagnostic and strip credential-looking values.
            message = re.sub(r"(?i)(bearer\s+|token[=:]\s*)\S+", r"\1[redacted]",
                             " ".join(message.split()))[:180]
            if code is not None:
                detail += f", code {code}"
            if message:
                detail += f": {message}"
    except (ValueError, TypeError, AttributeError):
        pass
    return detail


def _cloudflare(prompt: str, size: tuple, http=_http) -> bytes:
    account = _env("CLOUDFLARE_ACCOUNT_ID", "CF_ACCOUNT_ID")
    token = _env("CLOUDFLARE_API_TOKEN", "CF_API_TOKEN",
                 "WORKERS_AI_TOKEN")
    if not account or not token:
        raise ImageError(503, "Image generation is not configured yet "
                              "(missing Cloudflare account ID or API token).")
    model = _env("PA_IMAGE_MODEL") or DEFAULT_MODEL
    if not model.startswith("@"):
        model = "@cf/" + model.lstrip("/")
    url = (f"https://api.cloudflare.com/client/v4/accounts/{account}"
           f"/ai/run/{model}")
    # Current official FLUX.1 Schnell schema accepts prompt/steps (seed in
    # examples), not width/height. Sending dimensions made the primary
    # reject the request and silently fall back. FLUX.2 accepts dimensions.
    if model.endswith("flux-1-schnell"):
        body = {"prompt": prompt, "steps": 4}
    else:
        body = {"prompt": prompt, "width": size[0], "height": size[1]}
    payload = json.dumps(body).encode()
    status, ctype, data = http("POST", url, {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"}, payload, timeout=35)
    if status != 200:
        raise ImageError(502, "Cloudflare Workers AI could not make that "
                              f"image ({_safe_provider_detail(status, data)}).")
    if "application/json" in ctype or data.lstrip().startswith(b"{"):
        try:
            parsed = json.loads(data)
            if parsed.get("success") is False:
                raise ImageError(502, "Cloudflare Workers AI could not make "
                                      f"that image ({_safe_provider_detail(status, data)}).")
            result = parsed.get("result") or {}
            encoded = result.get("image") if isinstance(result, dict) else None
            if not encoded:
                raise KeyError("image")
            return base64.b64decode(encoded)
        except ImageError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ImageError(502, "Cloudflare Workers AI returned an "
                                  "unexpected response "
                                  f"({_safe_provider_detail(status, data)}).")
    return data  # binary image models


def _pollinations(prompt: str, size: tuple, http=_http) -> bytes:
    # Classic no-key endpoint; verify current host/params before launch
    # (free terms changed before — see plan). 1 image / 45s per IP.
    quoted = urllib.parse.quote(prompt)
    url = (f"https://image.pollinations.ai/prompt/{quoted}"
           f"?width={size[0]}&height={size[1]}&model=sana&nologo=true")
    status, ctype, data = http("GET", url, timeout=90)
    if status != 200 or not data:
        raise ImageError(502, "Slow free mode could not make that image. "
                              "Try again in a minute.")
    return data



def _load_upload(image: bytes):
    """Validate an upload; return PIL RGB image capped at 1024px."""
    if not image:
        raise ImageError(422, "Choose a photo first.")
    if len(image) > MAX_UPLOAD_BYTES:
        raise ImageError(413, "That photo is too large (8 MB max).")
    if not (image.startswith(b"\x89PNG\r\n\x1a\n")
            or image.startswith(b"\xff\xd8\xff")
            or (image[:4] == b"RIFF" and image[8:12] == b"WEBP")):
        raise ImageError(422, "Upload a JPG, PNG, or WebP photo.")
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise ImageError(503, "Photo editing is not configured yet "
                              "(image library missing on the host).")
    try:
        with Image.open(io.BytesIO(image)) as opened:
            if opened.width * opened.height > MAX_UPLOAD_PIXELS:
                raise ImageError(413, "That photo is too large "
                                      "(40 megapixels max).")
            if min(opened.width, opened.height) < 64:
                raise ImageError(422, "That photo is too small.")
            img = ImageOps.exif_transpose(opened).convert("RGB")
    except ImageError:
        raise
    except Exception:
        raise ImageError(422, "That file could not be read as a photo.")
    img.thumbnail((1024, 1024))
    return img


def _prepare_reference(image: bytes) -> tuple[bytes, tuple[int, int]]:
    """JPEG reference under Cloudflare's <512x512 limit (Klein fallback)."""
    img = _load_upload(image)
    scale = min(1024 / img.width, 1024 / img.height)
    out = (max(256, round(img.width * scale / 16) * 16),
           max(256, round(img.height * scale / 16) * 16))
    img.thumbnail((511, 511))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue(), out


_cutout_session = None
_cutout_lock = threading.Lock()


def _cutout_mask(img):
    """Local u2netp (4.7MB, Apache-2.0) salient-subject mask.

    The uploaded photo never leaves the server on this route, so a
    provider content flag (Cloudflare code 3030 on the Tesla photo)
    cannot block it, and subject pixels are preserved exactly.
    Full u2net/silueta peak near/over the 512MB free host; u2netp
    measured ~346MB RSS including Python/NumPy/ONNX Runtime.
    """
    global _cutout_session
    try:
        import numpy as np
        import onnxruntime as ort
        from PIL import Image, ImageFilter
    except ImportError:
        raise ImageError(503, "Background cutout is not configured "
                              "yet (onnxruntime missing on the host).")
    with _cutout_lock:
        if _cutout_session is None:
            candidates = [_env("PA_CUTOUT_MODEL_PATH"),
                          "/app/models/u2netp.onnx",
                          os.path.join(os.path.dirname(__file__),
                                       "models", "u2netp.onnx")]
            path = next((c for c in candidates if c and os.path.exists(c)),
                        "")
            if not path:
                raise ImageError(503, "Background cutout is not "
                                      "configured yet (u2netp model "
                                      "missing on the host).")
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = 1
            opts.inter_op_num_threads = 1
            opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            opts.enable_mem_pattern = False
            _cutout_session = ort.InferenceSession(
                path, opts, providers=["CPUExecutionProvider"])
        small = img.resize((320, 320))
        arr = np.asarray(small).astype(np.float32) / 255.0
        arr = (arr - np.array([.485, .456, .406], dtype=np.float32)) / \
            np.array([.229, .224, .225], dtype=np.float32)
        arr = arr.transpose(2, 0, 1)[None].astype(np.float32)
        name = _cutout_session.get_inputs()[0].name
        out = _cutout_session.run(None, {name: arr})[0][0, 0]
    lo, hi = float(out.min()), float(out.max())
    if hi - lo < 1e-6:
        raise ImageError(502, "Could not find the subject in that photo.")
    out = (out - lo) / (hi - lo)
    mask = Image.fromarray((out * 255).astype("uint8")).resize(
        img.size, Image.LANCZOS)
    # Sharpen alpha + 1px erode to drop background fringe.
    mask = mask.point(lambda v: max(0, min(255, (v - 20) * 255 // 215)))
    mask = mask.filter(ImageFilter.MinFilter(3))
    frac = sum(1 for v in mask.resize((160, 160)).getdata()
               if v > 128) / 25600
    if frac < 0.02 or frac > 0.92:
        raise ImageError(502, "Could not separate the subject from "
                              "that background. Try another photo.")
    return mask


def _composite(img, mask, background: bytes) -> bytes:
    """Exact subject pixels over a generated background + soft shadow."""
    from PIL import Image, ImageFilter, ImageOps
    try:
        bg = ImageOps.exif_transpose(
            Image.open(io.BytesIO(background))).convert("RGB")
    except Exception:
        raise ImageError(502, "The generated background could not be "
                              "read. Try again.")
    # Center-crop fill to the photo's aspect.
    scale = max(img.width / bg.width, img.height / bg.height)
    bg = bg.resize((max(img.width, round(bg.width * scale)),
                    max(img.height, round(bg.height * scale))),
                   Image.LANCZOS)
    left, top = (bg.width - img.width) // 2, (bg.height - img.height) // 2
    bg = bg.crop((left, top, left + img.width, top + img.height))
    shadow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    alpha = mask.filter(ImageFilter.GaussianBlur(12)).point(
        lambda v: v * 90 // 255)
    shadow.putalpha(alpha)
    canvas = bg.convert("RGBA")
    canvas.alpha_composite(shadow, (0, max(4, img.height // 90)))
    canvas.paste(img, (0, 0), mask)
    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, format="JPEG", quality=92)
    return buf.getvalue()


def _cloudflare_edit(prompt: str, reference: bytes, size: tuple,
                     http=_http) -> bytes:
    account = _env("CLOUDFLARE_ACCOUNT_ID", "CF_ACCOUNT_ID")
    token = _env("CLOUDFLARE_API_TOKEN", "CF_API_TOKEN",
                 "WORKERS_AI_TOKEN")
    if not account or not token:
        raise ImageError(503, "Image editing is not configured yet "
                              "(missing Cloudflare account ID or API token).")
    model = _env("PA_IMAGE_EDIT_MODEL") or EDIT_MODEL
    if not model.startswith("@"):
        model = "@cf/" + model.lstrip("/")
    url = (f"https://api.cloudflare.com/client/v4/accounts/{account}"
           f"/ai/run/{model}")
    # FLUX.2 Klein takes multipart form data; reference = input_image_0.
    boundary = "----musk-ai-" + hashlib.sha256(reference).hexdigest()[:24]
    parts = []
    for name, value in (("prompt", prompt), ("width", str(size[0])),
                        ("height", str(size[1]))):
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                     f'name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f"--{boundary}\r\nContent-Disposition: form-data; "
                 'name="input_image_0"; filename="photo.jpg"\r\n'
                 "Content-Type: image/jpeg\r\n\r\n".encode()
                 + reference + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    status, ctype, data = http("POST", url, {
        "Authorization": f"Bearer {token}",
        "Content-Type": f"multipart/form-data; boundary={boundary}"},
        b"".join(parts), timeout=60)
    if status != 200:
        raise ImageError(502, "Cloudflare Workers AI could not edit that "
                              f"photo ({_safe_provider_detail(status, data)}).")
    if "application/json" in ctype or data.lstrip().startswith(b"{"):
        try:
            parsed = json.loads(data)
            if parsed.get("success") is False:
                raise ImageError(502, "Cloudflare Workers AI could not edit "
                                      f"that photo ({_safe_provider_detail(status, data)}).")
            result = parsed.get("result") or {}
            encoded = result.get("image") if isinstance(result, dict) else None
            if not encoded:
                raise KeyError("image")
            return base64.b64decode(encoded)
        except ImageError:
            raise
        except (ValueError, KeyError, TypeError, AttributeError):
            raise ImageError(502, "Cloudflare Workers AI returned an "
                                  "unexpected response "
                                  f"({_safe_provider_detail(status, data)}).")
    return data



def _fallback_stagger() -> float:
    """Seconds Cloudflare gets alone before Pollinations joins.

    Sequential fallback meant a slow Cloudflare (up to its 35s
    timeout) THEN a slow Pollinations (up to 90s). Racing after a
    stagger caps the wait at roughly stagger + the faster provider.
    The loser is ignored; Pollinations is free and Cloudflare only
    bills neurons for a completed generation, and the owner's daily
    quota is still taken once.
    """
    try:
        value = float(os.environ.get("PA_IMAGE_FALLBACK_STAGGER_S")
                      or 18)
    except ValueError:
        value = 18.0
    return min(max(value, 0.0), 60.0)


def _generate_with_fallback(prompt: str, size: tuple, http=_http):
    """(image, provider, diagnostic): Cloudflare first, Pollinations
    joins after the stagger; first success wins."""
    from concurrent.futures import (ThreadPoolExecutor, wait,
                                    FIRST_COMPLETED)
    stagger = _fallback_stagger()
    pool = ThreadPoolExecutor(max_workers=2)
    try:
        primary = pool.submit(_cloudflare, prompt, size, http)
        done, _ = wait([primary], timeout=stagger)
        if primary in done:
            try:
                return primary.result(), "cloudflare", ""
            except ImageError as exc:
                if exc.status == 503:
                    raise  # not configured: no silent fallback in prod
                diagnostic = exc.detail
                print(f"image primary fallback: {diagnostic}",
                      file=sys.stderr)
                try:
                    return (_pollinations(prompt, size, http),
                            "pollinations-slow-free", diagnostic)
                except ImageError as fallback_exc:
                    raise ImageError(
                        fallback_exc.status,
                        f"{fallback_exc.detail} Primary: {diagnostic}"
                    ) from fallback_exc
        fallback = pool.submit(_pollinations, prompt, size, http)
        pending = {primary, fallback}
        errors = {}
        while pending:
            done, pending = wait(pending,
                                 return_when=FIRST_COMPLETED)
            for future in done:
                name = ("cloudflare" if future is primary
                        else "pollinations-slow-free")
                try:
                    image = future.result()
                except ImageError as exc:
                    if future is primary and exc.status == 503:
                        raise
                    errors[name] = exc
                    continue
                if image:
                    diagnostic = ""
                    if name != "cloudflare":
                        diagnostic = ("Cloudflare was slow; slow free "
                                      "mode finished first.")
                        print(f"image fallback race: {diagnostic}",
                              file=sys.stderr)
                    return image, name, diagnostic
                errors[name] = ImageError(502, "empty image")
        primary_exc = errors.get("cloudflare")
        fallback_exc = errors.get("pollinations-slow-free")
        if fallback_exc is not None and primary_exc is not None:
            raise ImageError(
                fallback_exc.status,
                f"{fallback_exc.detail} Primary: {primary_exc.detail}")
        raise (fallback_exc or primary_exc
               or ImageError(502, "The image provider returned no "
                                  "image. Try again."))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _generated_background(wanted: str, size: tuple, http=_http):
    """(bg_bytes, provider, model, diagnostic) for a cutout composite.

    Positive wording only: long negation lists ("no people, no
    vehicles...") can trip Cloudflare's prompt filter (code 3030
    false positives) and FLUX often renders the negated objects
    anyway. Keep the prompt short too.
    """
    bg_prompt = (f"Empty scenic background: {wanted[:600]}. "
                 "Photorealistic wide establishing view, clear "
                 "ground in the lower third, natural daylight, "
                 "clean uncluttered scene.")
    model = "u2netp+" + (_env("PA_IMAGE_MODEL") or DEFAULT_MODEL)
    try:
        return (_cloudflare(bg_prompt, size, http),
                "cutout+cloudflare", model, "")
    except ImageError as exc:
        if exc.status == 503:
            raise
        diagnostic = exc.detail
        print(f"image background cloudflare retry: {diagnostic}",
              file=sys.stderr)
        # One retry with a shorter, plainer prompt before the
        # slow-free fallback — a flagged/overlong prompt is the
        # likely cause when plain create-image works.
        retry_prompt = (f"{wanted[:300]}, empty scenic "
                        "background, photorealistic, natural "
                        "daylight, clear ground")
        try:
            bg = _cloudflare(retry_prompt, size, http)
            diagnostic = (f"Cloudflare first attempt failed "
                          f"({diagnostic}); simplified retry "
                          f"succeeded.")
            print(f"image background retry ok: {diagnostic}",
                  file=sys.stderr)
            return bg, "cutout+cloudflare", model, diagnostic
        except ImageError as retry_exc:
            if retry_exc.status == 503:
                raise
            diagnostic = f"{diagnostic} | retry: {retry_exc.detail}"
            print(f"image background fallback: {diagnostic}",
                  file=sys.stderr)
            return (_pollinations(bg_prompt, size, http),
                    "cutout+pollinations-slow-free",
                    "u2netp+pollinations-sana", diagnostic)


def edit_image_background(user_id: str, background: str, image: bytes,
                          http=_http) -> dict:
    """Change only the background of an uploaded photo.

    Route order (all free):
      1. Local u2netp cutout (exact subject pixels, photo stays on
         server) + Cloudflare FLUX.1 Schnell generated background.
         Cutout and background generation run in parallel — they are
         independent, and sequential meant paying both latencies.
      2. Same cutout + Pollinations slow-free background.
      3. FLUX.2 Klein reference edit — last resort only; it can be
         content-flagged (code 3030) and may alter the subject.
    Cloudflare's own background-removal models (Bria RMBG) are paid
    per image, so they are not used. Uploads are not cached.
    """
    if os.environ.get("PA_IMAGE_ENABLED", "") != "1":
        raise ImageError(503, "Image Studio is coming soon.")
    rules = OwnerRules.from_env()
    wanted = rules.check(background)
    img = _load_upload(image)
    _quota.take(user_id, rules)
    diagnostic = ""
    try:
        from concurrent.futures import ThreadPoolExecutor
        pool = ThreadPoolExecutor(max_workers=2)
        try:
            mask_future = pool.submit(_cutout_mask, img)
            bg_future = pool.submit(_generated_background, wanted,
                                    img.size, http)
            try:
                mask = mask_future.result()
            except ImageError as cutout_exc:
                bg_future.cancel()  # ignored if already running
                diagnostic = f"Cutout: {cutout_exc.detail}"
                print(f"image cutout fallback: {diagnostic}",
                      file=sys.stderr)
                reference, size = _prepare_reference(image)
                prompt = ("Edit image 0: keep every person, vehicle, "
                          "object, face, clothing, pose, and "
                          "foreground subject exactly the same, in "
                          "the same position and scale. Change only "
                          f"the background to: {wanted}. "
                          "Photorealistic, natural light matching "
                          "the subjects, seamless edges, no new "
                          "people, no text, no watermark.")
                edited = _cloudflare_edit(prompt, reference, size, http)
                provider = "cloudflare"
                model = _env("PA_IMAGE_EDIT_MODEL") or EDIT_MODEL
            else:
                bg, provider, model, diagnostic = bg_future.result()
                edited = _composite(img, mask, bg)
                size = img.size
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    except BaseException:
        _quota.refund(user_id)
        raise
    if not edited:
        _quota.refund(user_id)
        raise ImageError(502, "The image provider returned no image. "
                              "Try again.")
    content_type = ("image/png" if edited[:8] == b"\x89PNG\r\n\x1a\n"
                    else "image/jpeg" if edited[:2] == b"\xff\xd8"
                    else "image/webp" if edited[:4] == b"RIFF"
                    else "image/png")
    return {"image_base64": base64.b64encode(edited).decode(),
            "content_type": content_type, "provider": provider,
            "model": model, "size": f"{size[0]}x{size[1]}",
            "cached": False, "primary_diagnostic": diagnostic}


def generate_image(user_id: str, prompt: str, size: str = "square",
                   http=_http) -> dict:
    """Owner rules (empty/permissive default) -> cache -> quota ->
    Cloudflare (Pollinations joins after a stagger). Cached repeats
    skip quota; concurrent identical requests share one generation.

    Returns {image_base64, content_type, provider, size, cached}.
    Called by core.image() inside the tool.image_generate permission
    gate; ImageError(status, detail) maps straight to the API error.
    """
    if os.environ.get("PA_IMAGE_ENABLED", "") != "1":
        raise ImageError(503, "Image Studio is coming soon.")
    if size not in SIZES:
        raise ImageError(422, "Choose square, portrait, or landscape.")
    rules = OwnerRules.from_env()
    final_prompt = rules.check(prompt)
    key = hashlib.sha256(f"{final_prompt}|{size}".encode()).hexdigest()
    with _cache_lock:
        if key in _cache:
            return {**_cache[key], "cached": True}
        flight = _flights.setdefault(key, threading.Lock())
    with flight:
        with _cache_lock:
            if key in _cache:
                return {**_cache[key], "cached": True}
        return _generate_image_once(user_id, final_prompt, size, http,
                                    key, rules)


def _generate_image_once(user_id, final_prompt, size, http, key, rules):
    _quota.take(user_id, rules)
    try:
        image, provider, primary_diagnostic = _generate_with_fallback(
            final_prompt, SIZES[size], http)
    except BaseException:
        _quota.refund(user_id)
        raise
    if not image:
        _quota.refund(user_id)
        raise ImageError(502, "The image provider returned no image. "
                              "Try again.")
    content_type = ("image/png" if image[:8] == b"\x89PNG\r\n\x1a\n"
                    else "image/jpeg" if image[:2] == b"\xff\xd8"
                    else "image/webp" if image[:4] == b"RIFF"
                    else "image/png")
    result = {"image_base64": base64.b64encode(image).decode(),
              "content_type": content_type, "provider": provider,
              "size": size, "cached": False,
              "primary_diagnostic": primary_diagnostic}
    with _cache_lock:
        _cache[key] = result
        while len(_cache) > _CACHE_MAX:
            _cache.pop(next(iter(_cache)))
    return result
