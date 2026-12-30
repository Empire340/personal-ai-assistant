import { API_URL, ApiError, clearSession, freshToken, refreshSession } from "@/lib/api";

export type { UploadProgress, UploadState } from "./uploadLogic";
import { uploadPercent, type UploadProgress } from "./uploadLogic";

function detailMessage(data: unknown, status: number, fallback: string): string {
  const detail = (data as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string" && detail) return `${detail} (HTTP ${status})`;
  if (Array.isArray(detail)) {
    const first = detail.find(item => item && typeof item === "object" && "msg" in item) as { msg?: unknown } | undefined;
    if (typeof first?.msg === "string") return `${first.msg} (HTTP ${status})`;
  }
  return `${fallback} (${status}).`;
}

type XhrOptions = {
  headers?: Record<string, string>;
  timeoutMs?: number;
  onProgress?: (progress: UploadProgress) => void;
  /** Message used when the server gives no detail. */
  failureLabel?: string;
};

/** POST with real upload-progress events. Resolves parsed JSON ({} when
 *  the body is empty/non-JSON, e.g. Discord's 204). */
export function xhrPostJson<T>(url: string, body: FormData | string, options: XhrOptions = {}): Promise<T> {
  const { headers = {}, timeoutMs = 150_000, onProgress, failureLabel = "Upload failed" } = options;
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url, true);
    xhr.timeout = timeoutMs;
    for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value);
    let lastPercent = 0;
    const report = (loaded: number, total: number, phase: UploadProgress["phase"]) => {
      const percent = phase === "processing" ? 100 : Math.max(lastPercent, uploadPercent(loaded, total));
      lastPercent = percent;
      onProgress?.({ percent, loaded, total, phase });
    };
    xhr.upload.onprogress = event => {
      if (event.lengthComputable) report(event.loaded, event.total, "uploading");
    };
    xhr.upload.onload = () => report(lastPercent, 100, "processing");
    xhr.onerror = () => reject(new ApiError(
      "Could not reach the service to upload. Check your connection and try again.", "network"));
    xhr.ontimeout = () => reject(new ApiError(
      "The upload took too long. Check your connection and try again.", "timeout"));
    xhr.onabort = () => reject(new ApiError("Upload cancelled.", "aborted"));
    xhr.onload = () => {
      let data: unknown = {};
      try { data = xhr.responseText ? JSON.parse(xhr.responseText) : {}; } catch { data = {}; }
      if (xhr.status >= 200 && xhr.status < 300) {
        report(100, 100, "processing");
        resolve(data as T);
      } else {
        reject(new ApiError(detailMessage(data, xhr.status, failureLabel), "http", xhr.status));
      }
    };
    report(0, 0, "uploading");
    xhr.send(body);
  });
}

/** Authenticated upload to our API with progress + the same token
 *  refresh/retry-once behaviour as api(). FormData keeps its own
 *  multipart boundary; string bodies are sent as JSON. */
export async function apiUpload<T>(
  path: string,
  body: FormData | string,
  token: string,
  options: XhrOptions = {},
): Promise<T> {
  const attempt = (useToken: string) => xhrPostJson<T>(`${API_URL}${path}`, body, {
    ...options,
    headers: {
      ...(typeof body === "string" ? { "Content-Type": "application/json" } : {}),
      Authorization: `Bearer ${useToken}`,
      ...options.headers,
    },
  });
  const useToken = (await freshToken(token)) || token;
  try {
    return await attempt(useToken);
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      const renewed = await refreshSession();
      if (renewed) {
        options.onProgress?.({ percent: 0, loaded: 0, total: 0, phase: "uploading" });
        return attempt(renewed);
      }
      clearSession();
      if (typeof window !== "undefined" && !location.pathname.startsWith("/sign-in")) {
        location.assign("/sign-in");
      }
    }
    throw error;
  }
}
