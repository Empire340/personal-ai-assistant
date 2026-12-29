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

export default function Landing() {
  return (
    <main id="main-content" tabIndex={-1} className="landing home-neat">
      <a className="skip-link" href="#main-content">Skip to content</a>

      {/* Letter-heading first: transparent orb pops, name merges beside it. No card. */}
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
        <h1 id="hero-heading">YOUR PERSONAL AI.<br /><em>YOUR WAY.</em></h1>
        <p className="home-sub">Talk. Think. Reply. Send — in your own voice.</p>
        <form className="home-prompt" action="/sign-in" method="get">
          <label className="sr-only" htmlFor="landing-prompt">Ask anything</label>
          <input id="landing-prompt" name="prompt" placeholder="Ask anything…" />
          <button type="submit" aria-label="Continue to sign in">↗</button>
        </form>
        <p className="home-try">
          Try: <a href="/sign-in?prompt=Help%20me%20think%20through%20a%20decision">think through a decision</a> ·{" "}
          <a href="/sign-in?prompt=Write%20this%20in%20my%20voice">write in my voice</a> ·{" "}
          <a href="/sign-in?prompt=Help%20me%20reply%20thoughtfully">reply thoughtfully</a>
        </p>
      </section>

      {/* Sign-in / sign-up: the one form card, below the letter-heading. */}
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

      {/* Preview inserted: Dynamic Island phone + quick review, no cards. */}
      <section id="preview" className="home-section wrap" aria-labelledby="preview-heading">
        <p className="eyebrow">PREVIEW — HOW TO USE</p>
        <h2 id="preview-heading">See it. <em>Use it.</em></h2>
        <div className="home-preview-grid">
          <div className="home-phone" role="img" aria-label="Phone with Dynamic Island showing live voice, a voice-note preview and a paste-ready reply">
            <div className="home-phone-screen">
              <div className="home-phone-status"><span>9:41</span><span className="home-island" /><span>▰▰▰</span></div>
              <p className="home-phone-live"><i /> Live voice · Aria ▾</p>
              <p className="home-bubble home-bubble-user">Help me reply — warm, but short.</p>
              <p className="home-bubble">Here is a version in your voice. Softer, or more direct?</p>
              <p className="home-wave">▶ ▂▅▃▇▅▂▆▃▅▂ <small>0:12 preview</small></p>
              <p className="home-phone-foot">Ask anything… <span>🎙</span></p>
            </div>
          </div>
          <div className="home-review">
            <h3>AI chat model</h3>
            <ol>
              <li>Open <b>AI</b> — voice dropdown, History beside it.</li>
              <li>Talk or type; replies play out loud. Interrupt anytime.</li>
              <li>Every conversation saved until you delete it.</li>
            </ol>
            <h3>Voice note model</h3>
            <ol>
              <li>Open <b>Studio → Voice</b>; pick, search or clone a voice.</li>
              <li>Write, generate, <b>listen to the preview first</b>.</li>
              <li>Tap one app — only that format is made.</li>
            </ol>
            <a className="home-text-link" href="/preview">Open full preview ↗</a>
          </div>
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
        <a className="home-lockup home-lockup-small" href="/" aria-label="Musk AI — home">
          <img className="home-orb" src="/musk-ai-orb.webp" alt="" width={547} height={485} loading="lazy" decoding="async" />
          <img className="home-name" src="/musk-ai-name.webp" alt="Musk AI" width={1305} height={255} loading="lazy" decoding="async" />
        </a>
        <nav aria-label="Footer"><a href="#preview">Preview</a><a href="#features">Features</a><a href="#faq">FAQ</a><a href="/sign-in">Sign in</a></nav>
        <small>© 2026 Musk AI</small>
      </footer>
    </main>
  );
}
