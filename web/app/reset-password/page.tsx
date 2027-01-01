"use client";

import { FormEvent, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Brand from "@/components/Brand";
import { api, clearSession } from "@/lib/api";
import { parseGoogleCallback } from "@/lib/googleAuth";

export default function ResetPasswordPage() {
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();

  useEffect(() => {
    // Recovery link lands here with tokens in the hash; scrub them
    // from the URL immediately and keep the token only in memory /
    // sessionStorage for this tab.
    const result = parseGoogleCallback(window.location.hash, window.location.search);
    if (result.kind !== "none") {
      window.history.replaceState(null, "", window.location.pathname);
    }
    if (result.kind === "error") { setError(result.message); return; }
    if (result.kind === "session") {
      sessionStorage.setItem("pa_recovery_token", result.session.access_token);
      setToken(result.session.access_token);
      return;
    }
    setToken(sessionStorage.getItem("pa_recovery_token") || "");
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault(); setError(""); setNotice("");
    if (password.length < 8) {
      setError("Use at least 8 characters with a mix of letters and numbers.");
      return;
    }
    if (password !== confirm) { setError("The two passwords do not match."); return; }
    if (!token) {
      setError("This password-reset link has expired or was already used. Request a new one from Forgot password.");
      return;
    }
    setBusy(true);
    try {
      const result = await api<{ detail?: string }>("/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ access_token: token, password }),
        timeoutMs: 20_000,
      });
      sessionStorage.removeItem("pa_recovery_token");
      clearSession();
      setNotice(result.detail || "Password updated. Sign in with your new password.");
      setTimeout(() => router.replace("/sign-in"), 1200);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not update the password. Please try again.");
    } finally { setBusy(false); }
  }

  return (
    <main className="auth-page">
      <header className="auth-nav"><Brand /><a href="/sign-in">← Back to sign in</a></header>
      <div className="auth-layout">
        <div className="auth-aside" style={{ padding: "34px 36px" }}>
          <div className="eyebrow">ACCOUNT RECOVERY</div>
          <h2>Set a new<br /><em>password.</em></h2>
          <p>Choose a password you have not used here before.</p>
          <div className="aside-note"><span>✦</span> This also sets a password for a Google-created account.</div>
        </div>
        <div className="auth-card">
          <div className="auth-kicker">RESET PASSWORD</div>
          <h1>New password.</h1>
          <p>At least 8 characters, with letters and numbers.</p>
          <form onSubmit={submit}>
            <label>New password
              <input type="password" autoComplete="new-password" required minLength={8} value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 8 characters" />
            </label>
            <label>Confirm new password
              <input type="password" autoComplete="new-password" required minLength={8} value={confirm} onChange={e => setConfirm(e.target.value)} placeholder="Repeat the new password" />
            </label>
            {error && <div className="form-error" role="alert">{error}</div>}
            {notice && <div className="form-notice" role="status">{notice}</div>}
            <button className="button button-gold auth-submit" disabled={busy}>
              {busy ? "One moment…" : "Update password"}<span>↗</span>
            </button>
          </form>
          <div className="auth-links">
            <a href="/sign-in">Forgot password? Request a new link</a>
          </div>
          <div className="auth-security">✦ &nbsp; Your personal space, secured by your account. <a href="/privacy">Privacy</a></div>
        </div>
      </div>
      <div className="auth-foot">PERSONAL AI <span>PRIVATE BY DESIGN</span></div>
    </main>
  );
}
