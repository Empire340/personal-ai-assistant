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

/** Premium blended image options in every theme: noticeable
 *  theme-aware panels with a bold Selected pill — no little arrows,
 *  no plain native select list, no rings. */
const backPill: React.CSSProperties = { display: "inline-flex", alignItems: "center", minHeight: 48, padding: "10px 18px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 999, background: "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-soft,#fff1ea))", color: "var(--theme-text,#2a1a16)", fontWeight: 800, fontSize: 15, textDecoration: "none", boxShadow: "0 8px 20px var(--theme-shadow,rgba(90,30,20,.12))" };
const optionPanel: React.CSSProperties = { padding: "14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 24, background: "linear-gradient(145deg,var(--theme-surface2,#fbf3f0),var(--theme-surface,#fffdfb) 55%,var(--theme-bg3,#f6eefc))", boxShadow: "0 14px 36px var(--theme-shadow,rgba(90,30,20,.14))", color: "var(--theme-text,#2a1a16)" };
const optionRow = (selected: boolean): React.CSSProperties => ({ width: "100%", minHeight: 60, display: "flex", alignItems: "center", gap: 12, padding: "12px 14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: selected ? "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-bg3,#f6eefc))" : "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", boxShadow: "0 8px 22px var(--theme-shadow,rgba(90,30,20,.10))", color: "var(--theme-text,#2a1a16)", cursor: "pointer", textAlign: "left", fontFamily: "inherit", fontSize: 16, fontWeight: selected ? 800 : 650 });
const selectedPill: React.CSSProperties = { marginLeft: "auto", flex: "0 0 auto", borderRadius: 999, padding: "7px 12px", background: "var(--theme-selected-bg,linear-gradient(135deg,var(--theme-accent,#e10600),var(--theme-accent2,#ff7a66)))", color: "var(--theme-selected-fg,var(--theme-on-accent,#fff))", fontSize: 12, fontWeight: 800 };
const shapeHint: Record<(typeof sizes)[number]["id"], string> = { square: "Equal width and height", portrait: "Taller than wide", landscape: "Wider than tall" };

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
  const [elapsed, setElapsed] = useState(0);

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
    setBusy(true); setError(""); setElapsed(0);
    const startedAt = Date.now();
    const elapsedTimer = window.setInterval(
      () => setElapsed(Math.round((Date.now() - startedAt) / 1000)),
      1000);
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
          timeoutMs: 120_000,
        }, token);
      }
      setResult(data);
    } catch (e) {
      if (mode === "background") setUpload(current => current ? { ...current, phase: "error" } : current);
      setError(e instanceof Error ? e.message : "Image generation failed. Try again.");
    } finally { window.clearInterval(elapsedTimer); setBusy(false); }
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
      <a className="studio-back-link" style={backPill} href="/dashboard/studio">Studio</a>
    </div>

    <section className="studio-form-panel">
      <div style={{ ...optionPanel, marginBottom: 16 }}>
        <div role="tablist" aria-label="Image mode" style={{ display: "grid", gap: 10 }}>
          <button type="button" role="tab" aria-selected={mode === "create"}
            onClick={() => setMode("create")} style={optionRow(mode === "create")}>
            <span>Create image</span>
            {mode === "create" && <span style={selectedPill}>Selected</span>}
          </button>
          <button type="button" role="tab" aria-selected={mode === "background"}
            onClick={() => setMode("background")} style={optionRow(mode === "background")}>
            <span>Change background</span>
            {mode === "background" && <span style={selectedPill}>Selected</span>}
          </button>
        </div>
      </div>
      {mode === "background" && <>
        <label className="studio-field-label" htmlFor="image-photo">YOUR PHOTO</label>
        <input id="image-photo" className="studio-input" type="file"
          style={{ minHeight: 56, padding: "12px 14px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 16, background: "linear-gradient(135deg,var(--theme-surface,#fffdfb),var(--theme-surface2,#fbf3f0))", color: "var(--theme-text,#2a1a16)", fontWeight: 700, boxSizing: "border-box" }}
          accept="image/jpeg,image/png,image/webp"
          onChange={e => choosePhoto(e.target.files?.[0])} />
        <p style={{ marginTop: 14, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-muted,#6f5a54)", fontSize: 14, fontWeight: 650, lineHeight: 1.55 }}>JPG, PNG, or WebP, up to 8 MB. The people, car, and everything in front stay the same — only the background changes.</p>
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
      {mode === "create" && <>
        <span className="studio-field-label" id="image-size-label" style={{ color: "var(--theme-muted,#6f5a54)" }}>SHAPE</span>
        <div style={{ ...optionPanel, marginTop: 8 }}>
          <div role="radiogroup" aria-labelledby="image-size-label" style={{ display: "grid", gap: 10 }}>
            {sizes.map(s => <button key={s.id} type="button" role="radio" aria-checked={size === s.id}
              style={optionRow(size === s.id)} onClick={() => setSize(s.id)}>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: "block", fontWeight: 800 }}>{s.label}</span>
                <small style={{ display: "block", marginTop: 2, color: "var(--theme-muted,#6f5a54)", fontSize: 13, fontWeight: 600 }}>{shapeHint[s.id]}</small>
              </span>
              {size === s.id && <span style={selectedPill}>Selected</span>}
            </button>)}
          </div>
        </div>
      </>}
      <button type="button" className="studio-action-button studio-generate"
        onClick={generate} disabled={busy || !prompt.trim() || (mode === "background" && !photo)}>
        {busy
          ? (mode === "background" ? `Changing background… ${upload?.percent ?? 0}% · ${elapsed}s` : `Creating your image… ${elapsed}s`)
          : (mode === "background" ? "Change background" : "Create image")}
      </button>
      {error && <p className="studio-error" role="alert">{error}</p>}
      <p style={{ marginTop: 14, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-muted,#6f5a54)", fontSize: 14, fontWeight: 650, lineHeight: 1.55 }}>Free daily allowance shared across Musk AI — a few images per person per day. Repeat descriptions are instant and do not use your allowance.</p>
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
        <p style={{ marginTop: 14, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-muted,#6f5a54)", fontSize: 14, fontWeight: 650, lineHeight: 1.55 }}>Made in slow free mode.</p>
        {result.primary_diagnostic &&
          <p style={{ marginTop: 14, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-muted,#6f5a54)", fontSize: 14, fontWeight: 650, lineHeight: 1.55 }}>{result.primary_diagnostic}</p>}
      </>}
      {result.cached &&
        <p style={{ marginTop: 14, padding: "13px 15px", border: "1px solid var(--theme-border,#f0ddd6)", borderRadius: 18, background: "linear-gradient(135deg,var(--theme-soft,#fff1ea),var(--theme-surface,#fffdfb))", color: "var(--theme-muted,#6f5a54)", fontSize: 14, fontWeight: 650, lineHeight: 1.55 }}>Same description as before — shown instantly, no allowance used.</p>}
    </section>}
  </>;
}
