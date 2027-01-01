import type { Metadata } from "next";
import Brand from "@/components/Brand";

export const metadata: Metadata = {
  title: "Privacy Policy",
  description: "How Musk AI handles your account, chats, memories and voice data.",
  alternates: { canonical: "/privacy" },
};

export default function PrivacyPage() {
  return (
    <main className="auth-page">
      <header className="auth-nav"><Brand /><a href="/">← Back to home</a></header>
      <div className="privacy-layout">
        <div className="auth-kicker">MUSK AI</div>
        <h1 className="privacy-title">Privacy Policy</h1>
        <p className="privacy-updated">Last updated: January 1, 2027</p>

        <h2>What Musk AI is</h2>
        <p>
          Musk AI is a personal AI assistant. It lets you chat with the
          T-Wise model, save memories and preferences, generate voice
          notes and images, and draft replies. This page explains what
          information the app handles and why.
        </p>

        <h2>Information we handle</h2>
        <ul>
          <li><strong>Account information:</strong> your email address and, if you sign in with Google, the name, email address and profile identifier Google shares with us so we can create and secure your account.</li>
          <li><strong>Your content:</strong> chats, saved memories, settings, rules you teach the assistant, and text you submit to Smart Reply, Voice Studio or Image Studio.</li>
          <li><strong>Voice data:</strong> audio or video samples you upload to clone a voice, recordings you dictate, and voice notes you generate. Voice samples are used to create the voice you requested.</li>
          <li><strong>Technical data:</strong> basic logs needed to run and secure the service, such as request times and error information.</li>
        </ul>

        <h2>How we use it</h2>
        <ul>
          <li>To sign you in and keep your account separate from other users.</li>
          <li>To answer your messages, remember what you ask Musk AI to remember, and apply your settings.</li>
          <li>To generate the voice notes, images and replies you request.</li>
          <li>To keep the service working, prevent abuse, and fix problems.</li>
        </ul>
        <p>We do not sell your personal information.</p>

        <h2>Service providers</h2>
        <p>
          Musk AI runs on infrastructure and AI providers that process
          data only to provide the service, including Supabase
          (accounts and stored data), Google (sign-in and AI models),
          Cloudflare (hosting and AI models), Fish Audio (voice
          generation and cloning), and other AI model providers used
          to answer your messages. Content you send to the assistant
          may be processed by the model provider that generates the
          reply.
        </p>

        <h2>Your choices</h2>
        <ul>
          <li>You can delete conversations and memories inside the app.</li>
          <li>You can sign out at any time; each browser keeps its own session.</li>
          <li>You can ask for your account and its data to be deleted by contacting us.</li>
        </ul>

        <h2>Security</h2>
        <p>
          Accounts are protected by Supabase authentication. Passwords
          are handled by the authentication provider and are never
          stored in plain text by Musk AI. Access to your data is
          restricted to your signed-in account.
        </p>

        <h2>Children</h2>
        <p>Musk AI is not directed at children under 13.</p>

        <h2>Changes</h2>
        <p>
          If this policy changes, the updated version will be posted on
          this page with a new date.
        </p>

        <h2>Contact</h2>
        <p>
          Questions about privacy: <a href="mailto:muskbillboard@gmail.com">muskbillboard@gmail.com</a>
        </p>
      </div>
      <div className="auth-foot">PERSONAL AI <span>PRIVATE BY DESIGN</span></div>
    </main>
  );
}
