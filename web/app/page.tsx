const rows = [
  ["01", "AI Chat", "Talk or type. Live voice listens, answers out loud, and history stays yours until you delete it."],
  ["02", "Voice Studio", "Write it, preview the voice note first, then send only the format your app needs."],
  ["03", "Reply Overlay", "Paste any message and get a fluent, human, paste-ready reply in your tone."],
  ["04", "Memory", "Useful context kept close, private per user, with owner admin control."],
];
const faqs = [
  ["What is Musk AI?", "Your personal AI for chat, voice notes, replies and memory."],
  ["How do voice notes work?", "Preview first. When it sounds right, tap WhatsApp, Telegram, Signal or Discord."],
  ["Is my history private?", "Yes. Each user sees only their own history, saved until they delete it."],
];
const demoSteps = [
  ["Write it", "Type the message in your own words."],
  ["Generate voice", "Pick a voice — Musk AI creates the voice note."],
  ["Preview first", "Listen before anything is sent."],
  ["Send your way", "Tap WhatsApp, Telegram, Signal or Discord."],
];

export default function Landing() {
  return (
    <main id="main-content" tabIndex={-1} className="landing home-neat">
      <a className="skip-link" href="#main-content">Skip to content</a>

      {/* The ONE letter-heading: transparent orb pops, name merges beside it. No card, no second logo. */}
      <header className="home-letterhead wrap">
        <a className="home-lockup" href="/" aria-label="Musk AI — home">
          <img className="home-orb" src="/musk-ai-orb.webp" alt="" width={547} height={485} decoding="async" fetchPriority="high" />
          <img className="home-name" src="/musk-ai-name.webp" alt="Musk AI" width={1305} height={255} decoding="async" fetchPriority="high" />
        </a>
        <nav aria-label="Primary">
          <a href="#preview">Preview</a><a href="#features">Features</a><a href="#faq">FAQ</a>
          <a className="home-signin-link" href="/sign-in">Sign in ↗</a>
        </nav>
      </header>

      <section className="home-hero wrap" aria-labelledby="hero-heading">
        <p className="eyebrow">YOUR PERSONAL AI</p>
        <h1 id="hero-heading">TALK. THINK.<br /><em>YOUR WAY.</em></h1>
        <p className="home-sub">Talk. Think. Reply. Send — in your own voice.</p>
        <form className="home-prompt" action="/sign-in" method="get">
          <label className="sr-only" htmlFor="landing-prompt">Ask anything</label>
          <input id="landing-prompt" name="prompt" placeholder="Ask anything…" />
          <button type="submit" aria-label="Continue to sign in">↗</button>
        </form>
      </section>

      {/* Big playing preview ON the landing page: iPhone 17-style titanium
          glass phone, Dynamic Island, animated demo loop inside the screen. */}
      <section id="preview" className="home-section home-preview-section wrap" aria-labelledby="preview-heading">
        <p className="eyebrow">PREVIEW — WATCH IT WORK</p>
        <h2 id="preview-heading">See the voice note <em>made live.</em></h2>
        <div className="home-preview-grid">
          <div className="home-phone-wrap">
            <div className="home-phone" role="img" aria-label="iPhone 17 style phone playing a demo: writing a message, generating a voice note, previewing it, then sending it">
              <span className="home-phone-btn home-phone-btn-a" aria-hidden="true" />
              <span className="home-phone-btn home-phone-btn-b" aria-hidden="true" />
              <span className="home-phone-btn home-phone-btn-c" aria-hidden="true" />
              <div className="home-phone-screen">
                <div className="home-phone-status">
                  <span>9:41</span>
                  <span className="home-island" aria-hidden="true"><i /></span>
                  <span className="home-phone-icons" aria-hidden="true">▰▰▰ ▭</span>
                </div>
                <p className="home-phone-live"><i /> Voice Studio · Aria ▾</p>

                <div className="home-demo" aria-hidden="true">
                  <div className="home-scene home-scene-1">
                    <p className="home-demo-label">1 · Write it</p>
                    <p className="home-bubble home-bubble-user home-typing">Hey — running 10 minutes late, start without me<span className="home-caret" /></p>
                    <p className="home-demo-hint">Your words, exactly as you typed them.</p>
                  </div>
                  <div className="home-scene home-scene-2">
                    <p className="home-demo-label">2 · Generating voice…</p>
                    <div className="home-wave-bars">
                      {Array.from({ length: 24 }).map((_, i) => <span key={i} style={{ animationDelay: `${(i % 8) * 0.09}s` }} />)}
                    </div>
                    <div className="home-progress"><span /></div>
                    <p className="home-demo-hint">One steady, natural tone.</p>
                  </div>
                  <div className="home-scene home-scene-3">
                    <p className="home-demo-label">3 · Preview first</p>
                    <p className="home-play-row"><span className="home-play">▶</span>
                      <span className="home-wave-bars home-wave-small">
                        {Array.from({ length: 16 }).map((_, i) => <span key={i} style={{ animationDelay: `${(i % 6) * 0.11}s` }} />)}
                      </span>
                      <small>0:12</small>
                    </p>
                    <p className="home-demo-hint">Listen. Love it? Then send.</p>
                  </div>
                  <div className="home-scene home-scene-4">
                    <p className="home-demo-label">4 · Send your way</p>
                    <p className="home-send-row"><span>WhatsApp</span><span>Telegram</span><span>Signal</span><span>Discord</span></p>
                    <p className="home-sent"><b>✓</b> Voice note sent</p>
                  </div>
                </div>

                <p className="home-phone-foot">Ask anything… <span>🎙</span></p>
                <span className="home-home-bar" aria-hidden="true" />
              </div>
            </div>
            <span className="home-phone-shadow" aria-hidden="true" />
          </div>

          <div className="home-review">
            <ol className="home-demo-steps">
              {demoSteps.map(([t, b], i) => (
                <li key={t} style={{ animationDelay: `${i * 3.5}s` }}><b>{t}</b><span>{b}</span></li>
              ))}
            </ol>
            <h3>AI chat model</h3>
            <ol>
              <li>Open <b>AI</b> — voice dropdown, History beside it.</li>
              <li>Talk or type; replies play out loud. Interrupt anytime.</li>
              <li>Every conversation saved until you delete it.</li>
            </ol>
            <a className="home-text-link" href="/preview">Open full preview ↗</a>
          </div>
        </div>
      </section>

      {/* Sign-in / sign-up: the one form card, below the preview. No logo here. */}
      <section className="wrap" aria-labelledby="join-heading">
        <div className="home-auth-card">
          <h2 id="join-heading">Welcome back.</h2>
          <p>Sign in, or create your account in seconds.</p>
          <form action="/sign-in" method="get">
            <label>Email address<input type="email" name="email" autoComplete="email" placeholder="you@example.com" /></label>
            <button className="button button-gold" type="submit">Continue ↗</button>
          </form>
          <p className="home-auth-switch">New here? <a href="/sign-in">Create an account</a></p>
        </div>
      </section>

      <section id="features" className="home-section wrap" aria-labelledby="features-heading">
        <p className="eyebrow">BUILT AROUND YOU</p>
        <h2 id="features-heading">Everything, <em>neatly.</em></h2>
        <div className="home-rows">
          {rows.map(([n, t, b]) => (
            <article key={n}><span>{n}</span><h3>{t}</h3><p>{b}</p><a href="/sign-in" aria-label={`Open ${t}`}>↗</a></article>
          ))}
        </div>
      </section>

      <section id="faq" className="home-section wrap" aria-labelledby="faq-heading">
        <p className="eyebrow">GOOD TO KNOW</p>
        <h2 id="faq-heading">Questions.</h2>
        <div className="home-faq">
          {faqs.map(([q, a]) => <details key={q}><summary>{q}<span aria-hidden="true">＋</span></summary><p>{a}</p></details>)}
        </div>
        <a className="button button-gold" href="/sign-in">Get started ↗</a>
      </section>

      <footer className="home-footer wrap">
        <nav aria-label="Footer"><a href="#preview">Preview</a><a href="#features">Features</a><a href="#faq">FAQ</a><a href="/sign-in">Sign in</a></nav>
        <small>© 2026 Musk AI</small>
      </footer>
    </main>
  );
}
