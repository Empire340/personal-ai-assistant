import Brand from "@/components/Brand";

const faqs = [
  ["What is Personal AI?", "A personal space to ask questions, think through ideas, and work with tools for voice and replies."],
  ["What can I do in Studio?", "Voice Studio can generate a voice note from your text and Reply Studio can draft a response in a tone you choose."],
  ["How does memory work?", "Available memories are shown in Settings. Your dashboard also lets you review the conversations connected to your account."],
  ["Can I change how it communicates?", "Personality and communication controls are marked Coming soon in Settings."],
];

const heroPrompts = ["Help me think through a decision", "Write this in my voice", "What should I focus on today?"];
const startPrompts = ["Help me think through a big decision", "Write this in my voice", "What should I focus on today?", "Help me reply thoughtfully"];

export default function Landing() {
  return (
    <main id="main-content" tabIndex={-1} className="landing">
      <a className="skip-link" href="#main-content">Skip to content</a>

      <header className="site-nav wrap">
        <Brand />
        <nav aria-label="Primary">
          <a href="#features">Features</a>
          <a href="#how">How it works</a>
          <a href="#studio">Studio</a>
          <a href="#voice">Voice</a>
          <a href="#overlay">Overlay</a>
          <a href="#faq">FAQ</a>
        </nav>
        <a className="nav-cta" href="/sign-in">Sign in <span aria-hidden="true">↗</span></a>
      </header>

      <section className="hero hero-centered wrap" aria-labelledby="hero-heading">
        <div className="eyebrow"><i aria-hidden="true" /> PERSONAL AI</div>
        <h1 id="hero-heading">YOUR PERSONAL AI.<br /><em>YOUR WAY.</em></h1>
        <p className="hero-sub">A place to think things through, find the words, and keep useful context close.</p>

        <form className="landing-prompt" action="/sign-in" method="get">
          <label className="sr-only" htmlFor="landing-prompt">Ask anything</label>
          <textarea id="landing-prompt" name="prompt" placeholder="Ask anything…" rows={2} />
          <div>
            <span>Start with a thought, a question, or something you’re working on.</span>
            <button type="submit" className="send-button" aria-label="Continue to sign in with your prompt">
              <span aria-hidden="true">↗</span>
            </button>
          </div>
        </form>

        <div className="prompt-examples" role="group" aria-label="Example prompts">
          <span aria-hidden="true">TRY:</span>
          {heroPrompts.map((x) => (
            <a key={x} href={`/sign-in?prompt=${encodeURIComponent(x)}`}>{x} <span aria-hidden="true">↗</span></a>
          ))}
        </div>

        <div className="hero-actions">
          <a className="button button-gold" href="/sign-in">Get started <span aria-hidden="true">↗</span></a>
          <a className="button button-ghost" href="#features">Explore Personal AI <span aria-hidden="true">↓</span></a>
        </div>
      </section>

      <section id="features" className="feature-section section-pad" aria-labelledby="features-heading">
        <div className="wrap">
          <div className="section-head">
            <div>
              <div className="eyebrow">BUILT AROUND YOU</div>
              <h2 id="features-heading">Intelligence with <em>intuition.</em></h2>
            </div>
            <p>Three parts of a personal AI experience, brought together in one place.</p>
          </div>
          <div className="feature-grid">
            <article className="feature-card">
              <div className="mini-visual neural" aria-hidden="true">
                <img src="/musk-ai-logo.webp" alt="" width={260} height={130} loading="lazy" decoding="async" />
                <i /><i /><i />
              </div>
              <div className="card-index">01 — INTELLIGENCE</div>
              <h3>Think things through.</h3>
              <p>Ask questions, explore ideas, and work through a problem one step at a time in AI Assistant.</p>
              <a href="/sign-in">Open AI Assistant <span aria-hidden="true">↗</span></a>
            </article>
            <article className="feature-card">
              <div className="mini-visual personality" aria-hidden="true"><div>Y<span>✦</span></div></div>
              <div className="card-index">02 — PERSONALITY</div>
              <h3>Make it feel like you.</h3>
              <p>Personalize how your AI communicates. Personality and communication controls are coming soon.</p>
              <a href="/sign-in">Visit Settings <span aria-hidden="true">↗</span></a>
            </article>
            <article className="feature-card">
              <div className="mini-visual memory" aria-hidden="true"><span>MEMORY</span><b>useful context</b><i>↗</i></div>
              <div className="card-index">03 — MEMORY</div>
              <h3>Keep context close.</h3>
              <p>Review available memories in Settings and return to your recent conversations from the dashboard.</p>
              <a href="/sign-in">Explore your space <span aria-hidden="true">↗</span></a>
            </article>
          </div>
        </div>
      </section>

      <section id="how" className="how-section section-pad" aria-labelledby="how-heading">
        <div className="wrap">
          <div className="center-head">
            <div className="eyebrow">HOW IT WORKS</div>
            <h2 id="how-heading">Start with what’s <em>on your mind.</em></h2>
          </div>
          <div className="steps">
            <div><b aria-hidden="true">01</b><h3>Ask anything</h3><p>Bring a question, idea, or task to AI Assistant and start a conversation.</p></div>
            <div><b aria-hidden="true">02</b><h3>Choose a useful tool</h3><p>Use Voice Studio to turn text into a voice note or Reply Studio to draft a response.</p></div>
            <div><b aria-hidden="true">03</b><h3>Return when you’re ready</h3><p>Your dashboard links to recent conversations and the memories available to your account.</p></div>
          </div>
        </div>
      </section>

      <section id="studio" className="capabilities-section section-pad" aria-labelledby="studio-heading">
        <div className="wrap capability-layout">
          <div>
            <div className="eyebrow">YOUR STUDIO</div>
            <h2 id="studio-heading">Words, voice, and <em>what’s next.</em></h2>
            <p>Use the tools available today, and see what’s marked Coming soon.</p>
          </div>
          <div className="capability-list">
            <a href="/sign-in" aria-label="Voice Studio — available. Sign in to open.">
              <span aria-hidden="true">◌</span>
              <div><b>Voice Studio</b><small>Generate voice audio from text and add emotion tags.</small></div>
              <i>AVAILABLE</i>
            </a>
            <a href="/sign-in" aria-label="Reply Studio — available. Sign in to open.">
              <span aria-hidden="true">↗</span>
              <div><b>Reply Studio</b><small>Draft a reply and choose a tone that fits.</small></div>
              <i>AVAILABLE</i>
            </a>
            <div className="capability-disabled" aria-label="Writing, Image, Video, Research and Planning tools — coming soon">
              <span aria-hidden="true">Aa</span>
              <div><b>Writing · Image · Video · Research · Planning</b><small>More Studio tools</small></div>
              <i>COMING SOON</i>
            </div>
          </div>
        </div>
      </section>

      <section id="voice" className="feature-section section-pad" aria-labelledby="voice-heading">
        <div className="wrap">
          <div className="section-head">
            <div>
              <div className="eyebrow">VOICE, YOUR WAY</div>
              <h2 id="voice-heading">Talk. Listen. <em>Send.</em></h2>
            </div>
            <p>Voice Chat for conversation, Voice Studio for voice notes you preview before sending.</p>
          </div>
          <div className="feature-grid">
            <article className="feature-card">
              <div className="card-index">VOICE CHAT</div>
              <h3>Speak with your AI.</h3>
              <p>Turn Voice Chat on inside AI chat, pick Aria, Nova, Marcus or Leo, and hear replies spoken back.</p>
              <a href="/sign-in">Try Voice Chat <span aria-hidden="true">↗</span></a>
            </article>
            <article className="feature-card">
              <div className="card-index">VOICE STUDIO</div>
              <h3>Preview before you send.</h3>
              <p>Generate a voice note, listen to it first, then share to WhatsApp, Telegram, Signal or Discord as a voice note.</p>
              <a href="/sign-in">Open Voice Studio <span aria-hidden="true">↗</span></a>
            </article>
            <article className="feature-card">
              <div className="card-index">REPLY STUDIO</div>
              <h3>Replies that sound human.</h3>
              <p>Paste a message and get a natural, paste-ready reply — no tags, no bot phrasing.</p>
              <a href="/sign-in">Draft a reply <span aria-hidden="true">↗</span></a>
            </article>
          </div>
        </div>
      </section>

      <section id="overlay" className="how-section section-pad" aria-labelledby="overlay-heading">
        <div className="wrap">
          <div className="center-head">
            <div className="eyebrow">OVERLAY</div>
            <h2 id="overlay-heading">Copy. Paste. <em>Reply.</em></h2>
          </div>
          <div className="steps">
            <div><b aria-hidden="true">01</b><h3>Copy a message</h3><p>From any social app, copy the message you need to answer.</p></div>
            <div><b aria-hidden="true">02</b><h3>Paste into Overlay</h3><p>Open the floating Overlay in your dashboard and paste it in.</p></div>
            <div><b aria-hidden="true">03</b><h3>Copy your reply</h3><p>Get a fluent, human response and paste it back where it belongs.</p></div>
          </div>
          <div className="hero-actions overlay-actions">
            <a className="button button-gold" href="/sign-in">Get started <span aria-hidden="true">↗</span></a>
            <a className="button button-ghost" href="#faq">Questions <span aria-hidden="true">↓</span></a>
          </div>
        </div>
      </section>

      <section className="prompt-section section-pad" aria-labelledby="begin-heading">
        <div className="wrap prompt-layout">
          <div>
            <div className="eyebrow">A GOOD PLACE TO BEGIN</div>
            <h2 id="begin-heading">What’s on<br />your <em>mind?</em></h2>
            <p>Start with a half-formed thought, a tricky reply, or a plan you want to make real.</p>
          </div>
          <div className="prompt-list">
            {startPrompts.map((p, i) => (
              <a key={p} href={`/sign-in?prompt=${encodeURIComponent(p)}`}>
                <span aria-hidden="true">0{i + 1}</span>{p}<b aria-hidden="true">↗</b>
              </a>
            ))}
          </div>
        </div>
      </section>

      <section id="faq" className="faq-section section-pad" aria-labelledby="faq-heading">
        <div className="wrap faq-layout">
          <div>
            <div className="eyebrow">GOOD TO KNOW</div>
            <h2 id="faq-heading">Frequently<br />asked <em>questions.</em></h2>
            <p>Sign in to explore your personal workspace.</p>
            <a className="button button-gold" href="/sign-in">Get started <span aria-hidden="true">↗</span></a>
          </div>
          <div className="faq-list">
            {faqs.map(([q, a]) => (
              <details key={q}>
                <summary>{q}<span aria-hidden="true">＋</span></summary>
                <p>{a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      <footer className="site-footer">
        <div className="wrap footer-top">
          <Brand />
          <a href="/sign-in" className="button button-gold">Make it personal <span aria-hidden="true">↗</span></a>
        </div>
        <div className="wrap footer-bottom">
          <span>© 2026 · PERSONAL AI</span>
          <nav aria-label="Footer">
            <a href="#features">Features</a>
            <a href="#studio">Studio</a>
            <a href="#voice">Voice</a>
            <a href="#overlay">Overlay</a>
            <a href="#faq">FAQ</a>
            <a href="/sign-in">Sign in</a>
          </nav>
        </div>
      </footer>
    </main>
  );
}
