"use client";

/* Image Studio — plain white/gray, no card clutter (Musk direction).
 * POST /image is gated tool.image_generate server-side; until the host
 * has PA_IMAGE_ENABLED=1 + Cloudflare secrets the API returns an honest
 * 503, shown here as-is. Owner rules are empty/permissive by default. */
import { useState } from "react";
import { api, savedToken } from "@/lib/api";
import UploadProgress from "@/components/UploadProgress";
import { apiUpload } from "@/lib/upload";
import { uploadPercent, type UploadState } from "@/lib/uploadLogic";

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
  primary_diagnostic?: string;
};

export default function ImageStudioPage() {
  const [mode, setMode] = useState<"create" | "background">("create");
  const [photo, setPhoto] = useState<{ name: string; dataUrl: string } | null>(null);
  const [prompt, setPrompt] = useState("");
  const [size, setSize] = useState<(typeof sizes)[number]["id"]>("square");
  const [result, setResult] = useState<ImageResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [upload, setUpload] = useState<UploadState | null>(null);

  function choosePhoto(file: File | undefined) {
    setError("");
    if (!file) { setPhoto(null); setUpload(null); return; }
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type)) {
      setError("Choose a JPG, PNG, or WebP photo."); return;
    }
    if (file.size > 8 * 1024 * 1024) {
      setError("That photo is too large (8 MB max)."); return;
    }
    const reader = new FileReader();
    setUpload({ label: "Loading photo", percent: 0, phase: "uploading", fileName: file.name });
    reader.onprogress = event => {
      if (event.lengthComputable) setUpload({
        label: "Loading photo", percent: uploadPercent(event.loaded, event.total),
        phase: "uploading", fileName: file.name });
    };
    reader.onload = () => {
      setPhoto({ name: file.name, dataUrl: String(reader.result) });
      setUpload({ label: "Photo loaded", percent: 100, phase: "done", fileName: file.name });
    };
    reader.onerror = () => {
      setUpload(current => current ? { ...current, phase: "error" } : current);
      setError("That photo could not be read.");
    };
    reader.readAsDataURL(file);
  }

  async function generate() {
    const token = savedToken();
    if (!token) { setError("Please sign in again to create an image."); return; }
    if (!prompt.trim()) {
      setError(mode === "background"
        ? "Describe the new background first." : "Describe the image first.");
      return;
    }
    if (mode === "background" && !photo) {
      setError("Choose your photo first."); return;
    }
    setBusy(true); setError("");
    try {
      let data: ImageResult;
      if (mode === "background") {
        setUpload({ label: "Uploading photo", percent: 0, phase: "uploading", fileName: photo!.name });
        data = await apiUpload<ImageResult>("/image/background", JSON.stringify({
          prompt: prompt.trim(),
          image_base64: photo!.dataUrl.split(",", 2)[1] || "",
        }), token, {
          timeoutMs: 180_000,
          failureLabel: "Background change failed",
          onProgress: progress => setUpload({
            label: progress.phase === "processing" ? "Uploaded — changing the background" : "Uploading photo",
            percent: progress.percent, phase: progress.phase, fileName: photo!.name }),
        });
        setUpload({ label: "Photo uploaded", percent: 100, phase: "done", fileName: photo!.name });
      } else {
        data = await api<ImageResult>("/image", {
          method: "POST",
          body: JSON.stringify({ prompt: prompt.trim(), size }),
        }, token);
      }
      setResult(data);
    } catch (e) {
      if (mode === "background") setUpload(current => current ? { ...current, phase: "error" } : current);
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
        <p>Create a new image, or upload your photo and change only its background.</p>
      </div>
      <a className="studio-back-link" href="/dashboard/studio">← Studio</a>
    </div>

    <section className="studio-form-panel">
      <div className="studio-field-row" role="tablist" aria-label="Image mode">
        <button type="button" role="tab" aria-selected={mode === "create"}
          className="studio-action-button" onClick={() => setMode("create")}
          style={mode === "create" ? { fontWeight: 700 } : undefined}>
          Create image
        </button>
        <button type="button" role="tab" aria-selected={mode === "background"}
          className="studio-action-button" onClick={() => setMode("background")}
          style={mode === "background" ? { fontWeight: 700 } : undefined}>
          Change background
        </button>
      </div>
      {mode === "background" && <>
        <label className="studio-field-label" htmlFor="image-photo">YOUR PHOTO</label>
        <input id="image-photo" className="studio-input" type="file"
          accept="image/jpeg,image/png,image/webp"
          onChange={e => choosePhoto(e.target.files?.[0])} />
        <p className="studio-notice">JPG, PNG, or WebP, up to 8 MB. The people, car, and everything in front stay the same — only the background changes.</p>
        {photo && <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={photo.dataUrl} alt={photo.name}
            style={{ width: "100%", height: "auto" }} />
        </>}
      </>}
      {mode === "background" && <UploadProgress state={upload} />}
      <label className="studio-field-label" htmlFor="image-prompt">
        {mode === "background" ? "NEW BACKGROUND" : "DESCRIBE YOUR IMAGE"}
      </label>
      <textarea id="image-prompt" className="studio-textarea" value={prompt}
        onChange={e => setPrompt(e.target.value)} rows={4} maxLength={1000}
        placeholder={mode === "background"
          ? "A luxury beachfront villa at sunset, palm trees, ocean behind…"
          : "A red glass orb floating over a city at dawn…"} />
      {mode === "create" && <div className="studio-field-row">
        <label className="studio-field-label" htmlFor="image-size">SHAPE</label>
        <select id="image-size" className="studio-input" value={size}
          onChange={e => setSize(e.target.value as typeof size)}>
          {sizes.map(s => <option key={s.id} value={s.id}>{s.label}</option>)}
        </select>
      </div>}
      <button type="button" className="studio-action-button studio-generate"
        onClick={generate} disabled={busy || !prompt.trim() || (mode === "background" && !photo)}>
        {busy
          ? (mode === "background" ? `Changing background… ${upload?.percent ?? 0}%` : "Creating your image…")
          : (mode === "background" ? "Change background" : "Create image")}
      </button>
      {error && <p className="studio-error" role="alert">{error}</p>}
      <p className="studio-notice">Free daily allowance shared across Musk AI — a few images per person per day. Repeat descriptions are instant and do not use your allowance.</p>
    </section>

    {result && <section className="studio-form-panel result-panel">
      <div className="reply-result-head">
        <h2>Your image</h2>
        <a className="studio-action-button" href={src}
          download={`musk-ai-${mode === "background" ? "background" : "image"}.${ext}`}>Download</a>
      </div>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img src={src} alt={prompt} style={{ width: "100%", height: "auto" }} />
      {result.provider.includes("pollinations") && <>
        <p className="studio-notice">Made in slow free mode.</p>
        {result.primary_diagnostic &&
          <p className="studio-notice">{result.primary_diagnostic}</p>}
      </>}
      {result.cached &&
        <p className="studio-notice">Same description as before — shown instantly, no allowance used.</p>}
    </section>}
  </>;
}
