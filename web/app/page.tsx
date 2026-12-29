import HomeNavMenu from "@/components/HomeNavMenu";

const rows = [
  ["01", "AI Chat", "Talk or type. History stays yours."],
  ["02", "Voice Studio", "Write. Listen. Send."],
  ["03", "Reply Overlay", "Paste. Get a ready reply."],
  ["04", "Memory", "Private context, kept close."],
];
const faqs = [
  ["What is Musk AI?", "Chat, voice, replies, memory."],
  ["How do voice notes work?", "Write, listen, send."],
  ["Is my history private?", "Yes — only yours, until deleted."],
];
const demoSteps = [
  ["Write", "Type it."],
  ["Voice + tags", "Pick voice. Add feeling."],
  ["Generate", "One natural tone."],
  ["Listen / send", "WhatsApp, Telegram, Discord."],
];

export default function Landing() {
  return (
    <main id="main-content" tabIndex={-1} className="landing home-neat">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <span className="home-aurora home-aurora-a" aria-hidden="true" />
      <span className="home-aurora home-aurora-b" aria-hidden="true" />
      <span className="home-aurora home-aurora-c" aria-hidden="true" />


      {/* The ONE letter-heading: transparent orb pops, name merges beside it. No card, no second logo. */}
      <header className="home-letterhead wrap">
        <div className="home-letterhead-row">
          <a className="home-lockup" href="/" aria-label="Musk AI — home">
            <img className="home-orb" src="/musk-ai-orb.webp" alt="" width={547} height={485} decoding="async" fetchPriority="high" />
            <img className="home-name" src="/musk-ai-name.webp" alt="Musk AI" width={1305} height={255} decoding="async" fetchPriority="high" />
          </a>
          <HomeNavMenu />
        </div>
      </header>

      {/* Real hand-held iPhone, first on the landing page: animated voice
          tutorial playing inside the screen. */}
      <section id="watch" className="home-section home-preview-section wrap" aria-labelledby="watch-heading">
        <p className="eyebrow">WATCH IT WORK</p>
        <h2 id="watch-heading">Voice note, <em>made live.</em></h2>
        <div className="home-preview-grid">
          <div className="home-phone-wrap">
            <span className="home-orbit home-orbit-a" aria-hidden="true" />
            <span className="home-orbit home-orbit-b" aria-hidden="true" />
            <span className="home-glass-chip home-chip-a" aria-hidden="true">🎙 Ready</span>
            <span className="home-glass-chip home-chip-b" aria-hidden="true">✓ Listen first</span>
            <div className="home-real-phone" role="img" aria-label="A hand holding an iPhone showing a quick Musk AI voice tutorial: write, choose voice and tags, generate, then listen and send">
              <img className="home-real-phone-img" src="/hand-iphone-voice-preview.webp" alt="" width={900} height={1600} decoding="async" fetchPriority="high" />
              <div className="home-real-screen" aria-hidden="true">
                <div className="home-real-status"><span>9:41</span><span>▰▰▰ ▭</span></div>
                <p className="home-phone-live"><i /> 🎙 Voice Studio</p>
                <div className="home-demo home-real-demo">
                  <div className="home-scene home-scene-1">
                    <p className="home-demo-label">1 · Write</p>
                    <p className="home-bubble home-bubble-user home-typing">Running 10 minutes late — start without me<span className="home-caret" /></p>
                  </div>
                  <div className="home-scene home-scene-2">
                    <p className="home-demo-label">2 · Voice / tags</p>
                    <p className="home-voice-choice"><span>Aria</span><small>Settings → Voices</small></p>
                    <p className="home-tag-row"><span>[soft]</span><span>[smiling]</span><span>[chuckling]</span></p>
                  </div>
                  <div className="home-scene home-scene-3">
                    <p className="home-demo-label">3 · Generate</p>
                    <div className="home-wave-bars">
                      {Array.from({ length: 18 }).map((_, i) => <span key={i} style={{ animationDelay: `${(i % 8) * 0.09}s` }} />)}
                    </div>
                    <div className="home-progress"><span /></div>
                  </div>
                  <div className="home-scene home-scene-4">
                    <p className="home-demo-label">4 · Listen / send</p>
                    <p className="home-play-row"><span className="home-play">▶</span>
                      <span className="home-wave-bars home-wave-small">
                        {Array.from({ length: 12 }).map((_, i) => <span key={i} style={{ animationDelay: `${(i % 6) * 0.11}s` }} />)}
                      </span>
                      <small>0:12</small>
                    </p>
                    <p className="home-send-row"><span>WhatsApp</span><span>Telegram</span><span>Discord</span></p>
                    <p className="home-sent"><b>✓</b> Sent</p>
                  </div>
                </div>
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
            <a className="home-text-link" href="/preview">How it works ↗</a>
          </div>
        </div>
      </section>

      <section className="home-hero wrap" aria-labelledby="hero-heading">
        <p className="eyebrow">YOUR PERSONAL AI</p>
        <h1 id="hero-heading">TALK. THINK.<br /><em>YOUR WAY.</em></h1>
        <p className="home-sub">Your voice. Your way.</p>
        <form className="home-prompt" action="/sign-in" method="get">
          <label className="sr-only" htmlFor="landing-prompt">Ask anything</label>
          <input id="landing-prompt" name="prompt" placeholder="Ask anything…" />
          <button type="submit" aria-label="Continue to sign in">↗</button>
        </form>
      </section>

      {/* Sign-in / sign-up: the one form card. No logo here. */}
      <section className="wrap" aria-labelledby="join-heading">
        <div className="home-auth-card">
          <h2 id="join-heading">Welcome.</h2>
          <p>Sign in, or join.</p>
          <form action="/sign-in" method="get">
            <label>Email<input type="email" name="email" autoComplete="email" placeholder="you@example.com" /></label>
            <button className="button button-gold" type="submit">Continue ↗</button>
          </form>
          <p className="home-auth-switch">New? <a href="/sign-in">Create account</a></p>
        </div>
      </section>

      <section id="features" className="home-section wrap" aria-labelledby="features-heading">
        <h2 id="features-heading">Made <em>for you.</em></h2>
        <div className="home-rows">
          {rows.map(([n, t, b]) => (
            <article key={n}><span>{n}</span><h3>{t}</h3><p>{b}</p><a href="/sign-in" aria-label={`Open ${t}`}>↗</a></article>
          ))}
        </div>
      </section>

      <section id="faq" className="home-section wrap" aria-labelledby="faq-heading">
        <h2 id="faq-heading">Questions.</h2>
        <div className="home-faq">
          {faqs.map(([q, a]) => <details key={q}><summary>{q}<span aria-hidden="true">＋</span></summary><p>{a}</p></details>)}
        </div>
        <a className="button button-gold" href="/sign-in">Get started ↗</a>
      </section>

      <footer className="home-footer wrap">
        <nav aria-label="Footer"><a href="#watch">Watch</a><a href="#features">Features</a><a href="#faq">FAQ</a><a href="/sign-in">Sign in</a></nav>
        <small>© 2026 Musk AI</small>
      </footer>
    </main>
  );
}
