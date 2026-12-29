"use client";

import { FormEvent, Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Brand from "@/components/Brand";
import { api, Session } from "@/lib/api";

function SignInForm() {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const router = useRouter();
  const params = useSearchParams();
  const prompt = params.get("prompt");
  useEffect(() => { if (prompt) localStorage.setItem("pa_prompt", prompt); }, [prompt]);
  async function submit(event: FormEvent) {
    event.preventDefault(); setError(""); setBusy(true);
    try {
      const result = await api<Session & { detail?: string }>(`/auth/sign-${mode === "in" ? "in" : "up"}`, { method: "POST", body: JSON.stringify({ email: email.trim(), password }) });
      if (!result.access_token) { setError(result.detail || "Your account is ready. Check your email to confirm, then sign in."); setMode("in"); return; }
      localStorage.setItem("pa_token", result.access_token); localStorage.setItem("pa_email", result.user.email);
      router.push("/dashboard");
    } catch (e) { setError(e instanceof Error ? e.message : "Something went wrong. Please try again."); }
    finally { setBusy(false); }
  }
  return <div className="auth-card"><div className="auth-kicker">YOUR SPACE, YOUR WAY</div><h1>{mode === "in" ? "Welcome back." : "Make it personal."}</h1><p>{mode === "in" ? "Pick up right where your thinking left off." : "Create your personal AI account."}</p><form onSubmit={submit}><label>Email address<input type="email" autoComplete="email" required value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" /></label><label>Password<input type="password" autoComplete={mode === "in" ? "current-password" : "new-password"} required minLength={6} value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 6 characters" /></label>{error && <div className="form-error" role="alert">{error}</div>}<button className="button button-gold auth-submit" disabled={busy}>{busy ? "One moment…" : mode === "in" ? "Sign in" : "Create account"}<span>↗</span></button></form><div className="auth-switch">{mode === "in" ? "New to Personal AI?" : "Already have an account?"} <button onClick={() => { setMode(mode === "in" ? "up" : "in"); setError(""); }}>{mode === "in" ? "Create an account" : "Sign in"}</button></div><div className="auth-security">✦ &nbsp; Your personal space, secured by your account.</div></div>;
}

export default function SignInPage() { return <main className="auth-page"><header className="auth-nav"><Brand /><a href="/">← Back to home</a></header><div className="auth-layout"><div className="auth-aside"><div className="auth-orb"><img src="/musk-ai-logo.webp" alt=""/><i/></div><div className="eyebrow">A MORE PERSONAL KIND OF AI</div><h2>Good thoughts<br />start <em>somewhere.</em></h2><p>Bring the question you’ve been carrying. We’ll take it from there.</p><div className="aside-note"><span>✦</span> Made to understand your way of thinking.</div></div><Suspense fallback={<div className="auth-card">Loading…</div>}><SignInForm /></Suspense></div><div className="auth-foot">PERSONAL AI <span>PRIVATE BY DESIGN</span></div></main>; }
