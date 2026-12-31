"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Brand from "@/components/Brand";
import { api, Session, storeSession } from "@/lib/api";
import { parseGoogleCallback } from "@/lib/googleAuth";

function SignInForm() {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [googleBusy, setGoogleBusy] = useState(false);
  const router = useRouter();
  const params = useSearchParams();
  const prompt = params.get("prompt");
  useEffect(() => { if (prompt) localStorage.setItem("pa_prompt", prompt); }, [prompt]);
  // Google callback: Supabase returns tokens (or an error) in the hash.
  useEffect(() => {
    const result = parseGoogleCallback(window.location.hash, window.location.search);
    if (result.kind === "none") return;
    window.history.replaceState(null, "", window.location.pathname);
    if (result.kind === "error") { setError(result.message); return; }
    storeSession(result.session);
    router.replace("/dashboard");
  }, [router]);
  async function continueWithGoogle() {
    setError(""); setGoogleBusy(true);
    try {
      const { url } = await api<{ url: string }>(`/auth/google-url?origin=${encodeURIComponent(window.location.origin)}`);
      if (!url) throw new Error("Google sign-in is not available right now.");
      window.location.assign(url);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Google sign-in did not start. Please try again.");
      setGoogleBusy(false);
    }
  }
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(""); setBusy(true);
    try {
      const result = await api<Session & { detail?: string }>(`/auth/sign-${mode === "in" ? "in" : "up"}`, { method: "POST", body: JSON.stringify({ email: email.trim(), password }) });
      if (!result.access_token) { setError(result.detail || "Your account is ready. Check your email to confirm, then sign in."); setMode("in"); return; }
      storeSession(result);
      router.push("/dashboard");
    } catch (e) { setError(e instanceof Error ? e.message : "Something went wrong. Please try again."); }
    finally { setBusy(false); }
  }
  return <div className="auth-card"><div className="auth-kicker">YOUR SPACE, YOUR WAY</div><h1>{mode === "in" ? "Welcome back." : "Make it personal."}</h1><p>{mode === "in" ? "Pick up right where your thinking left off." : "Create your personal AI account."}</p><button type="button" className="auth-google" onClick={continueWithGoogle} disabled={googleBusy || busy} aria-label="Continue with Google"><svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.1H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3l5.7-5.7C34.3 6.1 29.3 4 24 4 13 4 4 13 4 24s9 20 20 20 20-9 20-20c0-1.3-.1-2.6-.4-3.9z"/><path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3l5.7-5.7C34.3 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-8l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.1H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C36.9 39.2 44 34 44 24c0-1.3-.1-2.6-.4-3.9z"/></svg><span>{googleBusy ? "Opening Google…" : "Continue with Google"}</span></button><div className="auth-divider" aria-hidden="true"><span>or use email</span></div><form onSubmit={submit}><label>Email address<input type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" /></label><label>Password<input type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} required minLength={6} value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 6 characters" /></label>{error && <div className="form-error" role="alert">{error}</div>}<button className="button button-gold auth-submit" disabled={busy}>{busy ? "One moment…" : mode === "in" ? "Sign in" : "Create account"}<span>↗</span></button></form><div className="auth-switch">{mode === "in" ? "New to Personal AI?" : "Already have an account?"} <button onClick={() => { setMode(mode === "in" ? "up" : "in"); setError(""); }}>{mode === "in" ? "Create an account" : "Sign in"}</button></div><div className="auth-security">✦ &nbsp; Your personal space, secured by your account.</div></div>;
}

export default function SignInPage() { return <main className="auth-page"><header className="auth-nav"><Brand /><a href="/">← Back to home</a></header><div className="auth-layout"><div className="auth-aside" style={{ padding: "34px 36px" }}>{/* No second logo here: the header Brand is the ONE Musk AI lockup on this page. */}<div className="eyebrow">A MORE PERSONAL KIND OF AI</div><h2>Good thoughts<br />start <em>somewhere.</em></h2><p>Bring the question you’ve been carrying. We’ll take it from there.</p><div className="aside-note"><span>✦</span> Made to understand your way of thinking.</div></div><Suspense fallback={<div className="auth-card">Loading…</div>}><SignInForm /></Suspense></div><div className="auth-foot">PERSONAL AI <span>PRIVATE BY DESIGN</span></div></main>; }
