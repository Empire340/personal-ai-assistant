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

/* The holding hand's own thumb (Musk correction 2026-12-30): photoreal
   frames of the SAME right hand — rest (base asset), thumb bent tapping
   mid-screen, thumb flexed tapping low/send. No illustrated finger, no
   second hand. Frames crossfade in sync with the controls being pressed;
   clip-path traces the thumb silhouette (no white wedge). Chat variant
   layers the thumb behind the screen so composer mic/send stay readable
   at the tap moment. */
function FingerTap({ variant }: { variant: "voice" | "chat" }) {
  return (
    <>
      <img className={`${pv.thumbFrame} ${pv.thumbMid} ${variant === "voice" ? pv.thumbMidVoice : pv.thumbMidHidden}`} src="/hand-iphone-thumb-mid.webp" alt="" width={900} height={2000} decoding="async" aria-hidden="true" />
      <img className={`${pv.thumbFrame} ${pv.thumbLow} ${variant === "voice" ? pv.thumbLowVoice : pv.thumbLowChat}`} src="/hand-iphone-thumb-low.webp" alt="" width={900} height={2000} decoding="async" aria-hidden="true" />
      <span className={`${pv.ripple} ${variant === "voice" ? pv.rippleVoice : pv.rippleChat}`} aria-hidden="true" />
    </>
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

      {/* Chat FIRST (Musk order 2026-12-30): T-Wise answering, live. */}
      <section id="chat" className={`home-section home-preview-section wrap ${pv.section} ${pv.reveal}`} aria-labelledby="chat-heading">
        <div className={pv.head}>
          <div>
            <p className="eyebrow">ASK ANYTHING</p>
            <h2 id="chat-heading">Chat with <em>T-Wise.</em></h2>
          </div>
          <span className={pv.live}><i />ANSWERING</span>
        </div>
        <div className={pv.grid}>
          <div className={pv.phoneWrap}>
            <div className={pv.phone} role="img" aria-label="A hand holding a real iPhone showing a chat with T-Wise answering questions">
              <img className={pv.phoneImg} src="/hand-iphone-voice-preview.webp" alt="" width={900} height={2000} decoding="async" />
              <div className={pv.screen} aria-hidden="true">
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
                <p className={pv.composer}><span className={pv.plus}>＋</span><span className={pv.ask}>Ask T-Wise…</span><span className={pv.mic}>🎙</span><span className={pv.send}>↑</span></p>
              </div>
              <FingerTap variant="chat" />
              <span className={pv.glare} aria-hidden="true" />
            </div>
            <div className={`${pv.dots} ${pv.dotsChat}`} aria-hidden="true"><span /><span /><span /></div>
          </div>
          <div className={`${pv.side} ${pv.sideCopy}`}>
            <h3>An AI that answers like a person, not a search box.</h3>
            <p>T-Wise is the brain inside Musk AI. Ask it to plan, write, explain or decide — it answers in a natural, human way, fast, and remembers the conversation so you never start from zero.</p>
            <ul className={pv.checks}>
              <li>Ask anything, by typing or talking</li>
              <li>Answers stream in as they are written</li>
              <li>Your history is kept — only yours</li>
            </ul>
            <a className={pv.textLink} href="/sign-in">Start chatting ↗</a>
          </div>
        </div>
      </section>

      {/* Voice-note preview SECOND, different design: phone right, steps left. */}
      <section id="watch" className={`home-section home-preview-section wrap ${pv.section} ${pv.voiceSecond}`} aria-labelledby="watch-heading">
        <div className={pv.head}>
          <div>
            <p className="eyebrow">WATCH IT WORK</p>
            <h2 id="watch-heading">Voice note, <em>made live.</em></h2>
          </div>
          <span className={pv.live}><i />PLAYING</span>
        </div>
        <div className={`${pv.grid} ${pv.gridFlip}`}>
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
              </div>
              <FingerTap variant="voice" />
              <span className={pv.glare} aria-hidden="true" />
            </div>
            <div className={pv.dots} aria-hidden="true"><span /><span /><span /><span /></div>
          </div>
          <div className={`${pv.side} ${pv.sideCopy}`}>
            <h3>Voice notes in a voice you choose.</h3>
            <p>Write the message, pick the voice, add feeling with tags — Musk AI generates one steady, natural voice note. Listen first, then send it as a real voice message where your people already are.</p>
            <ul className={pv.checks}>
              <li>One steady, realistic tone from start to finish</li>
              <li>Pause, laugh, sigh — every tag matches the wording</li>
              <li>Send to WhatsApp, Telegram, Signal or Discord</li>
            </ul>
            <a className={pv.textLink} href="/sign-in">Try Voice Studio ↗</a>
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

      <section id="features" className={`home-section wrap ${pv.infoSection}`} aria-labelledby="features-heading">
        <p className="eyebrow">WHAT MUSK AI DOES</p>
        <h2 id="features-heading">One personal AI, <em>made for you.</em></h2>
        <p className={pv.infoLead}>Musk AI is not another chatbot tab. It is your own assistant — it chats, speaks in voices you choose, helps you reply, and remembers what matters to you.</p>
        <div className={pv.infoList}>
          <article className={pv.infoRow}><span>01</span><h3>Chat with T-Wise</h3><p>Talk or type and get fast, streaming answers — plans, writing, explanations and decisions, in a plain conversation that keeps your history.</p></article>
          <article className={pv.infoRow}><span>02</span><h3>Voice Studio</h3><p>Turn writing into a natural voice note in a voice you pick or clone, with feeling tags that stay steady and realistic, ready to send as a voice message.</p></article>
          <article className={pv.infoRow}><span>03</span><h3>Reply help</h3><p>Paste a message you received and get a fluent, human reply in your tone — ready to copy and send, without sounding like a robot wrote it.</p></article>
          <article className={pv.infoRow}><span>04</span><h3>Memory</h3><p>T-Wise remembers what you teach it — your preferences, your people, your way of talking — so every conversation starts where the last one ended.</p></article>
          <article className={pv.infoRow}><span>05</span><h3>Image Studio</h3><p>Create images and change photo backgrounds from a simple description, then download them clean, with no watermark.</p></article>
        </div>
        <div className={pv.howGrid} aria-label="How Musk AI works">
          <div><b>1 · Ask or write</b><p>Type a question, paste a message, or write the words for a voice note.</p></div>
          <div><b>2 · T-Wise does the work</b><p>It answers, drafts the reply, or generates the voice — in seconds.</p></div>
          <div><b>3 · Send or save</b><p>Copy the reply, send the voice message, or keep it in your history.</p></div>
        </div>
        <p className={pv.infoNote}><b>Yours, private.</b> Your conversations and history belong to you, your theme and voice are your choice, and Musk AI works your way — talk, think, your way.</p>
      </section>

      <section id="faq" className="home-section wrap" aria-labelledby="faq-heading">
        <h2 id="faq-heading">Questions.</h2>
        <div className={`home-faq ${pv.faqPlain}`}>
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
