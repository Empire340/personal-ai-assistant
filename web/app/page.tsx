import HomeNavMenu from "@/components/HomeNavMenu";
import pv from "./home-preview.module.css";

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
const chatQA = [
  ["Plan my morning.", "Gym 7. Work 9. Call Mum 12."],
  ["Write a kind no.", "Thanks — I can't this time."],
  ["Remind me Friday.", "Done. Friday, 9am. ✓"],
];
const chatSteps = [
  ["Ask", "Type or talk."],
  ["T-Wise answers", "Fast, streaming."],
  ["History", "Kept. Only yours."],
];
const demoSteps = [
  ["Write", "Type it."],
  ["Voice + tags", "Pick voice. Add feeling."],
  ["Generate", "One natural tone."],
  ["Listen / send", "WhatsApp, Telegram, Discord."],
];

/* Realistic tapping finger: skin-gradient SVG index finger with nail,
   knuckle creases and soft shadow. It glides in from the lower right,
   presses each control in sync with the scenes, with a gentle ripple. */
function FingerTap({ variant }: { variant: "voice" | "chat" }) {
  const id = `skin-${variant}`;
  return (
    <span className={`${pv.fingerWrap} ${variant === "voice" ? pv.fingerVoice : pv.fingerChat}`} aria-hidden="true">
      <span className={pv.ripple} />
      <svg className={pv.finger} viewBox="0 0 72 168" fill="none">
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#c98a5f" />
            <stop offset=".28" stopColor="#eebd97" />
            <stop offset=".55" stopColor="#f6cfab" />
            <stop offset=".82" stopColor="#e3a878" />
            <stop offset="1" stopColor="#c07f52" />
          </linearGradient>
        </defs>
        <path d="M36 3c10 0 17 8 18 20l3 44c1 13 6 24 11 36 6 15 4 34-5 48-8 12-20 17-30 15-11-2-19-11-21-24-2-15 1-30 3-45l4-52C20 22 25 3 36 3Z" fill={`url(#${id})`} />
        <path d="M20 44c-1 18-3 36-5 54-1 12 1 24 6 34" stroke="#b97a4e" strokeWidth="3" strokeLinecap="round" opacity=".45" />
        <path d="M54 42c2 16 4 30 9 44" stroke="#a96f45" strokeWidth="3" strokeLinecap="round" opacity=".35" />
        <ellipse cx="37" cy="20" rx="10.5" ry="14" fill="#f7ddd2" opacity=".95" />
        <ellipse cx="37" cy="15" rx="7" ry="8.5" fill="#fff1e8" opacity=".9" />
        <path d="M25 66c8 4 16 4 24 0M24 104c9 5 18 5 27 0" stroke="#b97a4e" strokeWidth="2.6" strokeLinecap="round" opacity=".5" />
        <path d="M27 58c7 3 14 3 21 0M26 96c8 4 16 4 24 0" stroke="#f8d7b8" strokeWidth="2.2" strokeLinecap="round" opacity=".65" />
      </svg>
    </span>
  );
}

export default function Landing() {
  return (
    <main id="main-content" tabIndex={-1} className="landing home-neat">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <span className="home-aurora home-aurora-a" aria-hidden="true" />
      <span className="home-aurora home-aurora-b" aria-hidden="true" />
      <span className="home-aurora home-aurora-c" aria-hidden="true" />

      {/* Intro on open: orb, then M U S K, then AI assemble center;
          the assembled lockup sweeps up to the nav position, then the
          phone tutorial appears. Decorative; real header takes over. */}
      <div className={pv.intro} aria-hidden="true">
        <div className={pv.introLockup}>
          <img className={pv.introOrb} src="/musk-ai-orb.webp" alt="" width={547} height={485} decoding="async" fetchPriority="high" />
          <span className={pv.introWord}>
            <span>M</span><span>U</span><span>S</span><span>K</span>
            <span className={pv.introAi}><span>A</span><span>I</span></span>
          </span>
        </div>
      </div>


      {/* The ONE letter-heading: transparent orb pops, name merges beside it. No card, no second logo. */}
      <header className={`home-letterhead wrap ${pv.introHeader}`}>
        <div className="home-letterhead-row">
          <a className="home-lockup" href="/" aria-label="Musk AI — home">
            <img className="home-orb" src="/musk-ai-orb.webp" alt="" width={547} height={485} decoding="async" fetchPriority="high" />
            <img className="home-name" src="/musk-ai-name.webp" alt="Musk AI" width={1305} height={255} decoding="async" fetchPriority="high" />
          </a>
          <HomeNavMenu />
        </div>
      </header>

      {/* Voice tutorial first: big photoreal hand-held iPhone, playing. */}
      <section id="watch" className={`home-section home-preview-section wrap ${pv.section} ${pv.reveal}`} aria-labelledby="watch-heading">
        <div className={pv.head}>
          <div>
            <p className="eyebrow">WATCH IT WORK</p>
            <h2 id="watch-heading">Voice note, <em>made live.</em></h2>
          </div>
          <span className={pv.live}><i />PLAYING</span>
        </div>
        <div className={pv.grid}>
          <div className={pv.phoneWrap}>
            <div className={pv.phone} role="img" aria-label="A hand holding a real iPhone showing a Musk AI voice tutorial: write, choose voice and tags, generate, then listen and send">
              <img className={pv.phoneImg} src="/hand-iphone-voice-preview.webp" alt="" width={900} height={2000} decoding="async" fetchPriority="high" />
              <div className={pv.screen} aria-hidden="true">
                <div className={pv.status}><span>9:41</span><span>▰▰▰ ▭</span></div>
                <p className={pv.appTitle}><i />🎙 Voice Studio</p>
                <div className={pv.progress}><span /></div>
                <div className={pv.scenes}>
                  <div className={pv.scene}>
                    <p className={pv.label}>1 · Write</p>
                    <p className={pv.bubble}>Running 10 minutes late — start without me<span className={pv.caret} /></p>
                    <p className={pv.sceneFoot}>Generate →</p>
                  </div>
                  <div className={pv.scene}>
                    <p className={pv.label}>2 · Voice / tags</p>
                    <p className={pv.voiceChoice}><b>Elon Musk</b><small>Select voice</small></p>
                    <p className={pv.tags}><span>[soft]</span><span>[smiling]</span><span>[chuckling]</span></p>
                    <p className={pv.sceneFoot}>One steady tone</p>
                  </div>
                  <div className={pv.scene}>
                    <p className={pv.label}>3 · Generate</p>
                    <div className={pv.wave}>
                      {Array.from({ length: 18 }).map((_, i) => <span key={i} style={{ animationDelay: `${(i % 8) * 0.09}s` }} />)}
                    </div>
                    <div className={pv.genBar}><span /></div>
                    <p className={pv.genButton}>Generate voice</p>
                    <p className={pv.sceneFoot}>Making your voice…</p>
                  </div>
                  <div className={pv.scene}>
                    <p className={pv.label}>4 · Listen / send</p>
                    <p className={pv.playRow}><span className={pv.play}>▶</span>
                      <span className={`${pv.wave} ${pv.waveSmall}`}>
                        {Array.from({ length: 12 }).map((_, i) => <span key={i} style={{ animationDelay: `${(i % 6) * 0.11}s` }} />)}
                      </span>
                      <small>0:12</small>
                    </p>
                    <p className={pv.sendRow}><span>WhatsApp</span><span>Telegram</span><span>Discord</span></p>
                    <p className={pv.sent}><b>✓</b>Sent</p>
                    <p className={pv.sceneFoot}>Listen first, then send</p>
                  </div>
                </div>
                <FingerTap variant="voice" />
              </div>
              <span className={pv.glare} aria-hidden="true" />
            </div>
            <div className={pv.dots} aria-hidden="true"><span /><span /><span /><span /></div>
          </div>
          <div className={pv.side}>
            <ol className={pv.steps}>
              {demoSteps.map(([t, b]) => (
                <li key={t}><b>{t}</b><span>{b}</span></li>
              ))}
            </ol>
            <a className={pv.textLink} href="/sign-in">Try Voice Studio ↗</a>
          </div>
        </div>
      </section>

      {/* Chat next: T-Wise answering questions, live. */}
      <section id="chat" className={`home-section home-preview-section wrap ${pv.section}`} aria-labelledby="chat-heading">
        <div className={pv.head}>
          <div>
            <p className="eyebrow">ASK ANYTHING</p>
            <h2 id="chat-heading">Chat with <em>T-Wise.</em></h2>
          </div>
          <span className={pv.live}><i />ANSWERING</span>
        </div>
        <div className={`${pv.grid} ${pv.gridFlip}`}>
          <div className={pv.phoneWrap}>
            <div className={pv.phone} role="img" aria-label="A hand holding a real iPhone showing a chat with T-Wise answering questions">
              <img className={`${pv.phoneImg} ${pv.phoneImgFlip}`} src="/hand-iphone-voice-preview.webp" alt="" width={900} height={2000} decoding="async" />
              <div className={`${pv.screen} ${pv.screenFlip}`} aria-hidden="true">
                <div className={pv.status}><span>9:41</span><span>▰▰▰ ▭</span></div>
                <p className={pv.chatTop}><span>✎ New chat</span><b>🤖 T-Wise</b><span>History</span></p>
                <div className={`${pv.progress} ${pv.progressChat}`}><span /></div>
                <div className={pv.scenes}>
                  {chatQA.map(([q, a]) => (
                    <div className={pv.qa} key={q}>
                      <p className={pv.question}>{q}</p>
                      <p className={pv.thinking}><span /><span /><span /></p>
                      <p className={pv.answer}><b>T-Wise</b><br />{a}<span className={pv.caret} /></p>
                    </div>
                  ))}
                </div>
                <p className={pv.composer}><span className={pv.plus}>＋</span><span className={pv.ask}>Ask T-Wise…</span><span>🎙</span><span className={pv.send}>↑</span></p>
                <FingerTap variant="chat" />
              </div>
              <span className={pv.glare} aria-hidden="true" />
            </div>
            <div className={`${pv.dots} ${pv.dotsChat}`} aria-hidden="true"><span /><span /><span /></div>
          </div>
          <div className={pv.side}>
            <ol className={`${pv.steps} ${pv.stepsChat}`}>
              {chatSteps.map(([t, b]) => (
                <li key={t}><b>{t}</b><span>{b}</span></li>
              ))}
            </ol>
            <a className={pv.textLink} href="/sign-in">Start chatting ↗</a>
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
