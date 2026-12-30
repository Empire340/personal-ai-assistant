"use client";

import { useEffect, useState } from "react";
import DropdownSection from "@/components/DropdownSection";
import styles from "@/components/DropdownSection.module.css";
import home from "./home.module.css";
import { api, Message, savedToken } from "@/lib/api";

const startLinks = [
  { href: "/dashboard/ai", icon: "🤖", title: "AI", text: "Ask anything. Think it through." },
  { href: "/dashboard/studio/voice", icon: "🎙", title: "Voice Studio", text: "Make it sound like you." },
  { href: "/dashboard/studio/reply", icon: "💬", title: "Reply Studio", text: "Find the right words." },
  { href: "/dashboard/studio/image", icon: "🖼️", title: "Image Studio", text: "Create an image or change a background." },
  { href: "/dashboard/settings", icon: "⚙️", title: "Settings", text: "Shape your AI, including voices." },
];

export default function HomePage() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    const token = savedToken();
    if (!token) return;
    api<{ messages: Message[] }>("/conversations", {}, token)
      .then((result) => setMessages(result.messages || []))
      .catch((error) => setProblem(error.message));
  }, []);

  const latest = messages.slice(-5).reverse();

  return (
    <div className={home.home}>
      <div className={home.hero}>
        <div className={home.eyebrow}>YOUR PERSONAL SPACE</div>
        <h1>A little room<br />to <em>think.</em></h1>
        <p>Welcome back. What would you like to work through today?</p>
        <div className={home.quick}>
          <a href="/dashboard/ai">🤖 Chat with T-Wise</a>
          <a href="/dashboard/studio/voice">🎙 Voice Studio</a>
          <a href="/dashboard/studio/image">🖼️ Image Studio</a>
        </div>
      </div>

      <DropdownSection icon="🤖" title="Start something" subtitle="AI, Studio and Settings" defaultOpen>
        <div className={styles.linkList}>
          {startLinks.map((link) => (
            <a className={styles.linkRow} href={link.href} key={link.href}>
              <span className={styles.linkIcon} aria-hidden="true">{link.icon}</span>
              <span className={styles.linkText}><b>{link.title}</b><small>{link.text}</small></span>
              <span className={styles.openPill}>Open</span>
            </a>
          ))}
        </div>
      </DropdownSection>

      <DropdownSection
        icon="🕘"
        title="Recent conversations"
        subtitle="Pick up the thread"
        badge={latest.length ? `${latest.length} RECENT` : undefined}
      >
        {problem ? (
          <p className={styles.note}>Couldn’t load conversations. {problem}</p>
        ) : latest.length ? (
          <div className={styles.linkList}>
            {latest.map((message, index) => (
              <a className={styles.linkRow} href="/dashboard/ai?history=1" key={`${message.created_at || index}-${index}`}>
                <span className={styles.linkIcon} aria-hidden="true">{message.role === "assistant" ? "🤖" : "💬"}</span>
                <span className={styles.linkText}>
                  <b>{message.role === "assistant" ? "Personal AI" : "You"}</b>
                  <small>{message.content}</small>
                </span>
                <span className={styles.openPill}>Open</span>
              </a>
            ))}
          </div>
        ) : (
          <>
            <p>Your conversations will find a home here. Start with whatever’s on your mind.</p>
            <a className={styles.openLink} href="/dashboard/ai">Start a conversation</a>
          </>
        )}
      </DropdownSection>

      <DropdownSection icon="✨" title="A thought to start with" subtitle="One question for today">
        <blockquote className={styles.quote}>“What would it look like if this felt a little more like me?”</blockquote>
        <a className={styles.openLink} href="/dashboard/ai">Explore with your AI</a>
      </DropdownSection>
    </div>
  );
}