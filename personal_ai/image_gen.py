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
# PA_IMAGE_EDIT_MODEL=@cf/black-forest-labs/flux-2-klein-4b (editing)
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


def _http(method, url, headers=None, body=None, timeout=60):
    """Injectable in tests. Returns (status, content_type, bytes)."""
    req = urllib.request.Request(url, method=method, data=body,
                                 headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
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
        "Content-Type": "application/json"}, payload)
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



def _prepare_reference(image: bytes) -> tuple[bytes, tuple[int, int]]:
    """Validate + shrink an upload to Cloudflare's <512x512 reference
    limit. Returns (jpeg_bytes, output_size preserving aspect, max 1024)."""
    if not image:
        raise ImageError(422, "Choose a photo first.")
    if len(image) > MAX_UPLOAD_BYTES:
        raise ImageError(413, "That photo is too large (8 MB max).")
    kinds = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"))
    if not (image.startswith(kinds[0][0]) or image.startswith(kinds[1][0])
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
    scale = min(1024 / img.width, 1024 / img.height)
    out = (max(256, round(img.width * scale / 16) * 16),
           max(256, round(img.height * scale / 16) * 16))
    img.thumbnail((511, 511))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=90)
    return buf.getvalue(), out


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
        b"".join(parts), timeout=120)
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


def edit_image_background(user_id: str, background: str, image: bytes,
                          http=_http) -> dict:
    """Change only the background of an uploaded photo.

    FLUX.2 Klein 4B reference editing on the same free Workers AI
    allowance. No text-to-image fallback: Pollinations cannot edit an
    upload, so failure is reported honestly. Uploads are not cached.
    """
    if os.environ.get("PA_IMAGE_ENABLED", "") != "1":
        raise ImageError(503, "Image Studio is coming soon.")
    rules = OwnerRules.from_env()
    wanted = rules.check(background)
    reference, size = _prepare_reference(image)
    prompt = ("Edit image 0: keep every person, vehicle, object, face, "
              "clothing, pose, and foreground subject exactly the same, "
              "in the same position and scale. Change only the "
              f"background to: {wanted}. Photorealistic, natural light "
              "matching the subjects, seamless edges, no new people, "
              "no text, no watermark.")
    _quota.take(user_id, rules)
    try:
        edited = _cloudflare_edit(prompt, reference, size, http)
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
            "content_type": content_type, "provider": "cloudflare",
            "model": _env("PA_IMAGE_EDIT_MODEL") or EDIT_MODEL,
            "size": f"{size[0]}x{size[1]}", "cached": False,
            "primary_diagnostic": ""}


def generate_image(user_id: str, prompt: str, size: str = "square",
                   http=_http) -> dict:
    """Owner rules (empty/permissive default) -> cache -> quota ->
    Cloudflare -> Pollinations fallback. Cached repeats skip quota.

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
    _quota.take(user_id, rules)
    primary_diagnostic = ""
    try:
        try:
            image, provider = _cloudflare(final_prompt, SIZES[size],
                                          http), "cloudflare"
        except ImageError as exc:
            if exc.status == 503:
                raise  # not configured: don't silently fall back in prod
            primary_diagnostic = exc.detail
            print(f"image primary fallback: {primary_diagnostic}",
                  file=sys.stderr)
            try:
                image, provider = _pollinations(final_prompt, SIZES[size],
                                                http), "pollinations-slow-free"
            except ImageError as fallback_exc:
                raise ImageError(fallback_exc.status,
                                 f"{fallback_exc.detail} Primary: "
                                 f"{primary_diagnostic}") from fallback_exc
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
