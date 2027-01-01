"use client";

import { FormEvent, Suspense, useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Brand from "@/components/Brand";
import { api, ApiError, Session, clearSession, storeSession } from "@/lib/api";
import { parseGoogleCallback } from "@/lib/googleAuth";

type Mode = "in" | "up" | "forgot";

function SignInForm() {
  const [mode, setMode] = useState<Mode>("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const [showResend, setShowResend] = useState(false);
  const googleTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const router = useRouter();
  const params = useSearchParams();
  const prompt = params.get("prompt");
  useEffect(() => { if (prompt) localStorage.setItem("pa_prompt", prompt); }, [prompt]);

  // If Google navigation never leaves this page (blocked redirect or
  // back-button return), unlock the button instead of spinning forever.
  useEffect(() => {
    const unlock = () => {
      if (googleTimer.current) clearTimeout(googleTimer.current);
      setGoogleBusy(false);
    };
    window.addEventListener("pageshow", unlock);
    return () => {
      window.removeEventListener("pageshow", unlock);
      if (googleTimer.current) clearTimeout(googleTimer.current);
    };
  }, []);

  async function verifyAndEnter(session: Session) {
    // Prove the session against the API before entering the dashboard.
    const me = await api<{ id: string; email: string }>(
      "/me", { timeoutMs: 15_000 }, session.access_token);
    storeSession({
      ...session,
      user: { id: me.id || session.user?.id || "", email: me.email || session.user?.email || "" },
    });
    setNotice(me.email ? `Signed in as ${me.email}.` : "Signed in.");
    router.replace("/dashboard");
  }

  // Google / confirmation / recovery callback tokens arrive in the hash.
  useEffect(() => {
    const result = parseGoogleCallback(window.location.hash, window.location.search);
    if (result.kind === "none") return;
    window.history.replaceState(null, "", window.location.pathname);
    if (result.kind === "error") { setError(result.message); return; }
    if (result.callbackType === "recovery") {
      sessionStorage.setItem("pa_recovery_token", result.session.access_token);
      router.replace("/reset-password");
      return;
    }
    clearSession();
    verifyAndEnter(result.session).catch(() => {
      clearSession();
      setError("That sign-in could not be verified. Please sign in again.");
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [router]);

  async function continueWithGoogle() {
    setError(""); setNotice(""); setGoogleBusy(true);
    googleTimer.current = setTimeout(() => {
      setGoogleBusy(false);
      setError("Google did not open. Check your connection and tap Continue with Google again, or sign in with email below.");
    }, 15_000);
    try {
      clearSession();
      const { url } = await api<{ url: string }>(
        `/auth/google-url?origin=${encodeURIComponent(window.location.origin)}`,
        { timeoutMs: 12_000 });
      if (!url) throw new Error("Google sign-in is not available right now.");
      window.location.assign(url);
    } catch (e) {
      if (googleTimer.current) clearTimeout(googleTimer.current);
      setGoogleBusy(false);
      setError(e instanceof Error ? e.message : "Google sign-in did not start. Please try again.");
    }
  }

  async function emailAction(path: string) {
    const result = await api<{ detail?: string }>(path, {
      method: "POST",
      body: JSON.stringify({ email: email.trim(), origin: window.location.origin }),
      timeoutMs: 20_000,
    });
    setNotice(result.detail || "If an account exists for that email, we sent the email. Check your inbox and spam folder.");
  }

  async function submit(event: FormEvent) {
    event.preventDefault(); setError(""); setNotice(""); setBusy(true);
    try {
      if (mode === "forgot") {
        await emailAction("/auth/forgot-password");
        setMode("in");
        return;
      }
      clearSession();
      const result = await api<Session & { detail?: string }>(
        `/auth/sign-${mode === "in" ? "in" : "up"}`,
        { method: "POST", body: JSON.stringify({ email: email.trim(), password }), timeoutMs: 20_000 });
      if (!result.access_token) {
        setNotice(result.detail || "Your account is ready. Check your email to confirm, then sign in.");
        setShowResend(true);
        setMode("in");
        return;
      }
      await verifyAndEnter(result);
    } catch (e) {
      if (e instanceof ApiError && e.errorCode === "email_not_confirmed") setShowResend(true);
      setError(e instanceof Error ? e.message : "Something went wrong. Please try again.");
    } finally { setBusy(false); }
  }

  async function resend() {
    if (!email.trim()) { setError("Enter your email first, then tap Resend confirmation."); return; }
    setError(""); setNotice(""); setBusy(true);
    try { await emailAction("/auth/resend-confirmation"); }
    catch (e) { setError(e instanceof Error ? e.message : "Could not resend. Please try again."); }
    finally { setBusy(false); }
  }

  const heading = mode === "in" ? "Welcome back." : mode === "up" ? "Make it personal." : "Reset your password.";
  const sub = mode === "in"
    ? "Pick up right where your thinking left off."
    : mode === "up"
      ? "Create your personal AI account."
      : "Enter your email and we will send a link to set a new password. This also sets a password for a Google-created account.";

  return (
    <div className="auth-card">
      <div className="auth-kicker">YOUR SPACE, YOUR WAY</div>
      <h1>{heading}</h1>
      <p>{sub}</p>
      {mode !== "forgot" && (
        <>
          <button type="button" className="auth-google" onClick={continueWithGoogle} disabled={googleBusy || busy} aria-label="Continue with Google">
            <svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3l5.7-5.7C34.3 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.6-.4-3.9z" /><path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3l5.7-5.7C34.3 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" /><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z" /><path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C36.9 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z" /></svg>
            <span>{googleBusy ? "Opening Google…" : "Continue with Google"}</span>
          </button>
          <div className="auth-divider" aria-hidden="true"><span>or use email</span></div>
        </>
      )}
      <form onSubmit={submit}>
        <label>Email address
          <input type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" />
        </label>
        {mode !== "forgot" && (
          <label>Password
            <input type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} required minLength={mode === "up" ? 8 : 6} value={password} onChange={e => setPassword(e.target.value)} placeholder={mode === "up" ? "At least 8 characters" : "Your password"} />
          </label>
        )}
        {error && <div className="form-error" role="alert">{error}</div>}
        {notice && <div className="form-notice" role="status">{notice}</div>}
        <button className="button button-gold auth-submit" disabled={busy || googleBusy}>
          {busy ? "One moment…" : mode === "in" ? "Sign in" : mode === "up" ? "Create account" : "Send reset link"}<span>↗</span>
        </button>
      </form>
      <div className="auth-links">
        {mode === "in" && (
          <button type="button" onClick={() => { setMode("forgot"); setError(""); setNotice(""); }}>
            Forgot password?
          </button>
        )}
        {showResend && mode !== "forgot" && (
          <button type="button" onClick={resend} disabled={busy}>
            Resend confirmation
          </button>
        )}
        {mode === "forgot" && (
          <button type="button" onClick={() => { setMode("in"); setError(""); setNotice(""); }}>
            Back to sign in
          </button>
        )}
      </div>
      {mode !== "forgot" && (
        <div className="auth-switch">
          {mode === "in" ? "New to Personal AI?" : "Already have an account?"}
          <button onClick={() => { setMode(mode === "in" ? "up" : "in"); setError(""); setNotice(""); }}>
            {mode === "in" ? "Create an account" : "Sign in"}
          </button>
        </div>
      )}
      <div className="auth-security">
        ✦ &nbsp; Your personal space, secured by your account.{" "}
        <a href="/privacy">Privacy</a>
      </div>
    </div>
  );
}

export default function SignInPage() {
  return (
    <main className="auth-page">
      <header className="auth-nav"><Brand /><a href="/">← Back to home</a></header>
      <div className="auth-layout">
        <div className="auth-aside" style={{ padding: "34px 36px" }}>
          {/* No second logo here: the header Brand is the ONE Musk AI lockup on this page. */}
          <div className="eyebrow">A MORE PERSONAL KIND OF AI</div>
          <h2>Good thoughts<br />start <em>somewhere.</em></h2>
          <p>Bring the question you’ve been carrying. We’ll take it from there.</p>
          <div className="aside-note"><span>✦</span> Made to understand your way of thinking.</div>
        </div>
        <Suspense fallback={<div className="auth-card">Loading…</div>}><SignInForm /></Suspense>
      </div>
      <div className="auth-foot">PERSONAL AI <span>PRIVATE BY DESIGN</span></div>
    </main>
  );
}
