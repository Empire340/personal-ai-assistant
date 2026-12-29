"use client";

/* Image Studio — plain white/gray, no card clutter (Musk direction).
 * POST /image is gated tool.image_generate server-side; until the host
 * has PA_IMAGE_ENABLED=1 + Cloudflare secrets the API returns an honest
 * 503, shown here as-is. Owner rules are empty/permissive by default. */
import { useState } from "react";
import { api, savedToken } from "@/lib/api";

const sizes = [
  { id: "square", label: "Square" },
  { id: "portrait", label: "Portrait" },
  { id: "landscape", label: "Landscape" },
] as const;

type ImageResult = {
  image_base64: string;
  content_type?: string;
  provider: string;
  size: string;
  cached: boolean;
};

export default function ImageStudioPage() {
  const [prompt, setPrompt] = useState("");
  const [size, setSize] = useState<(typeof sizes)[number]["id"]>("square");
  const [result, setResult] = useState<ImageResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function generate() {
    const token = savedToken();
    if (!token) { setError("Please sign in again to create an image."); return; }
    if (!prompt.trim()) { setError("Describe the image first."); return; }
    setBusy(true); setError("");
    try {
      const data = await api<ImageResult>("/image", {
        method: "POST",
        body: JSON.stringify({ prompt: prompt.trim(), size }),
      }, token);
      setResult(data);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Image generation failed. Try again.");
    } finally { setBusy(false); }
  }

  const contentType = result?.content_type || "image/png";
  const src = result ? `data:${contentType};base64,${result.image_base64}` : "";
  const ext = contentType === "image/jpeg" ? "jpg"
    : contentType === "image/webp" ? "webp" : "png";

  return <>
    <div className="page-heading">
      <div>
        <div className="eyebrow">STUDIO · IMAGE</div>
        <h1>Image Studio</h1>
        <p>Describe it in your own words. Your image appears here, ready to download.</p>
      </div>
      <a className="studio-back-link" href="/dashboard/studio">← Studio</a>
    </div>

    <section className="studio-form-panel">
      <label className="studio-field-label" htmlFor="image-prompt">DESCRIBE YOUR IMAGE</label>
      <textarea id="image-prompt" className="studio-textarea" value={prompt}
        onChange={e => setPrompt(e.target.value)} rows={4} maxLength={1000}
        placeholder="A red glass orb floating over a city at dawn…" />
      <div className="studio-field-row">
        <label className="studio-field-label" htmlFor="image-size">SHAPE</label>
        <select id="image-size" className="studio-input" value={size}
          onChange={e => setSize(e.target.value as typeof size)}>
          {sizes.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
      </div>
      <button type="button" className="studio-action-button studio-generate"
        onClick={generate} disabled={busy || !prompt.trim()}>
        {busy ? "Creating your image…" : "Create image"}
      </button>
      {error && <p className="studio-error" role="alert">{error}</p>}
      <p className="studio-notice">Free daily allowance shared across Musk AI — a few images per person per day. Repeat descriptions are instant and do not use your allowance.</p>
    </section>

    {result && <section className="studio-form-panel result-panel">
      <div className="reply-result-head">
        <h2>Your image</h2>
        <a className="studio-action-button" href={src}
          download={`musk-ai-image.${ext}`}>Download</a>
      </div>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={prompt} style={{ width: "100%", height: "auto" }} />
      {result.provider !== "cloudflare" &&
        <p className="studio-notice">Made in slow free mode.</p>}
      {result.cached &&
        <p className="studio-notice">Same description as before — shown instantly, no allowance used.</p>}
    </section>}
  </>;
}
