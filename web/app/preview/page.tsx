import type { Metadata } from "next";
import styles from "./preview.module.css";

export const metadata: Metadata = {
  title: "Preview — Your Personal AI. Your Way.",
  description:
    "Preview landing: live voice chat, voice notes you preview before sending, reply help, memory and history that stay yours.",
  robots: { index: false, follow: false },
};

const features = [
  {
    index: "01",
    tag: "VOICE CHAT — LIVE",
    title: "Just talk. It talks back.",
    body: "No dictation button, no replay press. Speak freely and hear the answer out loud, the moment it is ready. Interrupt whenever you like — it listens again.",
    points: ["Continuous listening", "Auto-play voice replies", "Barge-in to interrupt"],
  },
  {
    index: "02",
    tag: "VOICE STUDIO",
    title: "Hear it first. Then send it.",
    body: "Write it, preview the voice note, and only when it sounds right choose where it goes. The format is made for that one app — never four files at once.",
    points: ["Preview before download", "One format, on demand", "Search or clone a voice"],
  },
  {
    index: "03",
    tag: "REPLY OVERLAY",
    title: "Copy. Paste. Reply like you.",
    body: "Drop in any message and get a fluent, human, paste-ready reply in your tone. No tags, no robot voice — just the words you would have sent.",
    points: ["Paste-ready replies", "Your tone, kept", "Floating overlay"],
  },
  {
    index: "04",
    tag: "MEMORY & HISTORY",
    title: "It remembers. You decide.",
    body: "Every conversation is saved to your history and stays there until you delete it. Each person sees only their own — and the owner keeps full admin control.",
    points: ["Permanent until you delete", "Private per user", "Owner admin authority"],
  },
];

const steps = [
  ["Pick your voice", "Choose a voice, search for one, or clone your own — then close the dropdown and start."],
  ["Talk or type", "Live voice chat, a voice note, or a pasted message. One place for all of it."],
  ["Preview, then send", "Listen first. Approve it. Send it in the exact format your app expects."],
];

function Logo({ className }: { className?: string }) {
  return (
    <a href="/" className={className} aria-label="Home">
      {/* Permanent logo image only — it already contains the name. */}
      <img src="/musk-ai-logo.webp" alt="Musk AI" width={640} height={320} decoding="async" fetchPriority="high" />
    </a>
  );
}

function PhoneMockup() {
  return (
    <div className={styles.phone} role="img" aria-label="Modern phone with Dynamic Island showing a live voice conversation, a voice-note preview and a paste-ready reply">
      <span className={styles.btnSilent} aria-hidden="true" />
      <span className={styles.btnVolUp} aria-hidden="true" />
      <span className={styles.btnVolDown} aria-hidden="true" />
      <span className={styles.btnPower} aria-hidden="true" />
      <div className={styles.phoneScreen}>
        <div className={styles.statusBar} aria-hidden="true">
          <span className={styles.statusTime}>9:41</span>
          <span className={styles.dynamicIsland}><i className={styles.islandLens} /><i className={styles.islandDot} /></span>
          <span className={styles.statusIcons}><i className={styles.signal}><b /><b /><b /><b /></i><i className={styles.wifi} /><i className={styles.battery}><b /></i></span>
        </div>
        <div className={styles.phoneHead}>
          <span className={styles.liveDot} aria-hidden="true" />
          <b>Live voice</b>
          <span className={styles.phoneVoice}>Aria ▾</span>
        </div>
        <div className={styles.bubbleUser}>Help me reply to this — warm, but short.</div>
        <div className={styles.bubbleAi}>
          Here is a version in your voice. Want it softer, or more direct?
        </div>
        <div className={styles.waveCard}>
          <span className={styles.playBtn} aria-hidden="true">▶</span>
          <span className={styles.wave} aria-hidden="true">
            {Array.from({ length: 18 }).map((_, i) => (
              <i key={i} style={{ height: `${8 + ((i * 7) % 22)}px` }} />
            ))}
          </span>
          <small>0:12</small>
        </div>
        <div className={styles.replyCard}>
          <small>PASTE-READY REPLY</small>
          <p>Appreciate you sending this over — let me look properly and come back to you tonight.</p>
          <span className={styles.copyPill}>Copy reply</span>
        </div>
        <div className={styles.phoneFoot}>
          <span>Ask anything…</span>
          <span className={styles.micBtn} aria-hidden="true">🎙</span>
        </div>
        <div className={styles.homeIndicator} aria-hidden="true" />
        <div className={styles.screenGlass} aria-hidden="true" />
      </div>
      <div className={styles.phoneReflection} aria-hidden="true" />
    </div>
  );
}

export default function PreviewLanding() {
  return (
    <main id="main-content" tabIndex={-1} className={styles.page}>
      <header className={styles.nav}>
        <Logo className={styles.logo} />
        <nav aria-label="Preview sections">
          <a href="#voice">Voice</a>
          <a href="#studio">Studio</a>
          <a href="#reply">Reply</a>
          <a href="#memory">Memory</a>
        </nav>
        <a className={styles.navCta} href="/sign-in">Sign in ↗</a>
      </header>

      <section className={styles.logoIntro} aria-label="Logo introduction">
        <div className={styles.logoIntroGlass}>
          {/* Logo = red orb only. It pops out first; the name follows beside it. */}
          <div className={styles.introLockup}>
            <img className={styles.introOrb} src="/musk-ai-orb.webp" alt="" width={547} height={485} decoding="async" fetchPriority="high" />
            <img className={styles.introName} src="/musk-ai-name.webp" alt="Musk AI" width={1305} height={255} decoding="async" />
          </div>
          <p>YOUR PERSONAL AI. YOUR WAY.</p>
          <a href="#preview-hero">Enter preview ↓</a>
        </div>
      </section>

      <section className={styles.hero} aria-labelledby="preview-hero">
        <div className={styles.heroOrb} aria-hidden="true" /><div className={styles.glassOrbA} aria-hidden="true" /><div className={styles.glassOrbB} aria-hidden="true" /><div className={styles.glassGrid} aria-hidden="true" />
        <div className={styles.heroCopy}>
          <p className={styles.eyebrow}><i aria-hidden="true" /> YOUR PERSONAL AI</p>
          <h1 id="preview-hero">
            TALK.<br />THINK.<br /><em>YOUR WAY.</em>
          </h1>
          <p className={styles.heroSub}>
            A personal AI that knows your voice, remembers what matters, and helps you
            reply, write and create — out loud or in text, exactly how you like it.
          </p>
          <div className={styles.heroActions}>
            <a className={styles.cta} href="/sign-in">Get started ↗</a>
            <a className={styles.ctaGhost} href="#voice">See how it works ↓</a>
          </div>
          <ul className={styles.heroChips} aria-label="Highlights">
            <li>Live voice chat</li>
            <li>Preview-first voice notes</li>
            <li>History that stays yours</li>
          </ul>
        </div>
        <div className={styles.heroVisual}>
          <PhoneMockup />
          <span className={`${styles.floatChip} ${styles.chipA}`}>🎙 Listening…</span>
          <span className={`${styles.floatChip} ${styles.chipB}`}>▶ Preview first</span>
          <span className={`${styles.floatChip} ${styles.chipC}`}>◷ History saved</span>
        </div>
      </section>

      <section className={styles.strip} aria-label="What it does">
        <span>VOICE CHAT</span><i aria-hidden="true">●</i>
        <span>VOICE STUDIO</span><i aria-hidden="true">●</i>
        <span>REPLY OVERLAY</span><i aria-hidden="true">●</i>
        <span>MEMORY</span><i aria-hidden="true">●</i>
        <span>HISTORY</span>
      </section>

      <section className={styles.intro} aria-labelledby="preview-intro">
        <p className={styles.eyebrow}><i aria-hidden="true" /> BUILT AROUND YOU</p>
        <h2 id="preview-intro">One AI for the way<br />you <em>actually</em> communicate.</h2>
        <p>
          Most assistants make you type, wait, and re-read. This one talks with you,
          sounds like you, and keeps every conversation ready to revisit.
        </p>
      </section>

      <section className={styles.review} aria-labelledby="preview-review">
        <p className={styles.eyebrow}><i aria-hidden="true" /> QUICK REVIEW — HOW TO USE</p>
        <h2 id="preview-review">Two models. <em>Zero guesswork.</em></h2>
        <div className={styles.reviewGrid}>
          <article className={styles.reviewCard}>
            <p className={styles.featureTag}>AI CHAT MODEL</p>
            <h3>Talk to it like a person.</h3>
            <ol className={styles.reviewSteps}>
              <li><b>Open AI.</b> Pick your voice from the dropdown — History sits right beside it.</li>
              <li><b>Talk or type.</b> Live voice listens continuously, or type and the keyboard is ready.</li>
              <li><b>Hear the answer.</b> Replies play out loud automatically. Interrupt anytime.</li>
              <li><b>Come back anytime.</b> Every conversation is saved until you delete it.</li>
            </ol>
          </article>
          <div className={styles.reviewVisual}>
            <PhoneMockup />
          </div>
          <article className={styles.reviewCard}>
            <p className={styles.featureTag}>VOICE NOTE MODEL</p>
            <h3>Preview first. Send second.</h3>
            <ol className={styles.reviewSteps}>
              <li><b>Open Studio → Voice.</b> Pick, search, or clone the voice you want.</li>
              <li><b>Write your words.</b> Add emotion tags for one steady, natural tone.</li>
              <li><b>Generate and listen.</b> The preview plays before anything is sent.</li>
              <li><b>Tap one app.</b> WhatsApp, Telegram, Signal or Discord — only that format is made.</li>
            </ol>
          </article>
        </div>
      </section>

      {features.map((f, i) => (
        <section
          key={f.index}
          id={["voice", "studio", "reply", "memory"][i]}
          className={`${styles.feature} ${i % 2 ? styles.featureFlip : ""}`}
          aria-labelledby={`feature-${f.index}`}
        >
          <div className={styles.featureCopy}>
            <p className={styles.featureTag}>{f.index} — {f.tag}</p>
            <h2 id={`feature-${f.index}`}>{f.title}</h2>
            <p>{f.body}</p>
            <ul>
              {f.points.map((p) => <li key={p}>{p}</li>)}
            </ul>
          </div>
          <div className={styles.featureVisual} aria-hidden="true">
            {i === 0 && (
              <div className={styles.miniCard}>
                <span className={styles.liveDot} /> <b>Listening</b>
                <div className={styles.bigWave}>
                  {Array.from({ length: 24 }).map((_, j) => (
                    <i key={j} style={{ height: `${14 + ((j * 11) % 54)}px` }} />
                  ))}
                </div>
                <p>“Say that again, slower.”</p>
              </div>
            )}
            {i === 1 && (
              <div className={styles.miniCard}>
                <b>Voice note preview</b>
                <div className={styles.waveCard}>
                  <span className={styles.playBtn}>▶</span>
                  <span className={styles.wave}>
                    {Array.from({ length: 16 }).map((_, j) => (
                      <i key={j} style={{ height: `${8 + ((j * 9) % 24)}px` }} />
                    ))}
                  </span>
                  <small>0:09</small>
                </div>
                <div className={styles.appRow}>
                  <span>WhatsApp</span><span>Telegram</span><span>Signal</span><span>Discord</span>
                </div>
                <p>Tap one app — only that format is made.</p>
              </div>
            )}
            {i === 2 && (
              <div className={styles.miniCard}>
                <small className={styles.miniLabel}>THEY SENT</small>
                <div className={styles.bubbleUser}>Can we move our call to tomorrow?</div>
                <small className={styles.miniLabel}>YOUR REPLY</small>
                <div className={styles.bubbleAi}>Tomorrow works for me — same time, or a little later?</div>
                <span className={styles.copyPill}>Copy reply</span>
              </div>
            )}
            {i === 3 && (
              <div className={styles.miniCard}>
                <b>◷ History</b>
                <div className={styles.historyRow}><span>Planning the launch</span><small>Today</small></div>
                <div className={styles.historyRow}><span>Voice note for the team</span><small>Yesterday</small></div>
                <div className={styles.historyRow}><span>Reply in my tone</span><small>Mon</small></div>
                <p>Saved until you delete it. Yours only.</p>
              </div>
            )}
          </div>
        </section>
      ))}

      <section className={styles.audiences} aria-labelledby="preview-audiences">
        <h2 id="preview-audiences" className={styles.srOnly}>For individuals and business</h2>
        <article className={styles.audienceCard}>
          <p className={styles.featureTag}>FOR INDIVIDUALS</p>
          <h3>Your second mind,<br />in your own voice.</h3>
          <p>
            Think out loud, draft the hard message, send the voice note that sounds
            like you on your best day — and pick every conversation back up where
            you left it.
          </p>
          <a className={styles.cta} href="/sign-in">Start free ↗</a>
        </article>
        <article className={`${styles.audienceCard} ${styles.audienceDark}`}>
          <p className={styles.featureTag}>FOR BUSINESS</p>
          <h3>Every reply,<br />on brand and on time.</h3>
          <p>
            Consistent voice notes and replies for your team, private history per
            person, and owner admin control over rules, memory and access.
          </p>
          <a className={styles.ctaLight} href="/sign-in">Talk to us ↗</a>
        </article>
      </section>

      <section className={styles.how} aria-labelledby="preview-how">
        <p className={styles.eyebrow}><i aria-hidden="true" /> HOW IT WORKS</p>
        <h2 id="preview-how">Three steps. <em>That&apos;s it.</em></h2>
        <ol className={styles.steps}>
          {steps.map(([title, body], i) => (
            <li key={title}>
              <b>{String(i + 1).padStart(2, "0")}</b>
              <h3>{title}</h3>
              <p>{body}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className={styles.finalCta} aria-labelledby="preview-final">
        <Logo className={styles.finalLogo} />
        <h2 id="preview-final">YOUR WAY<br /><em>STARTS HERE.</em></h2>
        <p>Talk to it. Hear yourself in it. Keep every word.</p>
        <a className={styles.ctaBig} href="/sign-in">Get started ↗</a>
      </section>

      <footer className={styles.footer}>
        <Logo className={styles.footerLogo} />
        <nav aria-label="Footer">
          <a href="#voice">Voice</a>
          <a href="#studio">Studio</a>
          <a href="#reply">Reply</a>
          <a href="#memory">Memory</a>
          <a href="/sign-in">Sign in</a>
        </nav>
        <small>© 2026 Personal AI · Preview</small>
      </footer>
    </main>
  );
}
