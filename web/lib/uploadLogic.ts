/** Upload progress types + percentage math (pure, unit-tested). */

export type UploadProgress = {
  percent: number;
  loaded: number;
  total: number;
  phase: "uploading" | "processing";
};

export type UploadState = {
  label: string;
  percent: number;
  phase: "extracting" | "uploading" | "processing" | "done" | "error";
  fileName?: string;
};

/** Real percentage from bytes sent, clamped 0-100. Unknown totals
 *  (lengthComputable false) report 0 until the upload completes. */
export function uploadPercent(loaded: number, total: number): number {
  if (!Number.isFinite(loaded) || !Number.isFinite(total) || total <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((loaded / total) * 100)));
}
