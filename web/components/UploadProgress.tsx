"use client";

import type { UploadState } from "@/lib/uploadLogic";

/**
 * Glowing percentage bar for every file upload (voice clone sample,
 * background photo, Discord voice note, any audio/video/file).
 * Percent is real bytes-sent progress; at 100% the label switches to
 * the server-side step (processing) instead of faking more progress.
 */
export default function UploadProgress({ state }: { state: UploadState | null }) {
  if (!state) return null;
  const percent = Math.min(100, Math.max(0, Math.round(state.percent)));
  const done = state.phase === "done";
  const error = state.phase === "error";
  const fill = error
    ? "linear-gradient(90deg,#8f0400,#b3261e)"
    : done
      ? "linear-gradient(90deg,#1e7d32,#43a047)"
      : "linear-gradient(90deg,#e10600,#ff6a3d,#ffb03d)";
  const glow = error
    ? "0 0 14px rgba(179,38,30,.55)"
    : done
      ? "0 0 14px rgba(67,160,71,.55)"
      : "0 0 16px rgba(255,90,40,.75),0 0 4px rgba(225,6,0,.8)";
  const status = error ? "Upload failed"
    : done ? "Complete ✓"
      : state.phase === "processing" || state.phase === "extracting"
        ? state.label
        : `${state.label}…`;
  return (
    <div style={{ marginTop: 12 }} role="status" aria-live="polite">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 10, flexWrap: "nowrap" }}>
        <span style={{ fontSize: 14, fontWeight: 700, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: error ? "#b3261e" : "#191919" }}>
          {status}
          {state.fileName ? <span style={{ fontWeight: 600, color: "#666" }}> · {state.fileName}</span> : null}
        </span>
        <span aria-hidden="true" style={{ fontSize: 18, fontWeight: 800, color: error ? "#b3261e" : done ? "#1e7d32" : "#e10600" }}>
          {percent}%
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={state.label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        aria-valuetext={`${percent}%${state.phase === "processing" ? ", uploaded, processing" : ""}`}
        style={{
          marginTop: 6, height: 14, borderRadius: 999, overflow: "hidden",
          background: "#f3e9e7", border: `1px solid ${error ? "rgba(179,38,30,.5)" : "rgba(225,6,0,.35)"}`,
          boxShadow: "inset 0 1px 3px rgba(0,0,0,.12)",
        }}
      >
        <div style={{
          height: "100%", width: `${percent}%`, borderRadius: 999,
          background: fill, boxShadow: glow,
          transition: "width .18s ease-out",
        }} />
      </div>
    </div>
  );
}
