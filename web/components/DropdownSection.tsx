"use client";

import { ReactNode, useEffect, useId, useState } from "react";
import styles from "./DropdownSection.module.css";

type DropdownSectionProps = {
  id?: string;
  icon: string;
  title: string;
  subtitle?: string;
  badge?: string;
  defaultOpen?: boolean;
  children: ReactNode;
};

/**
 * Plain dashboard section: a full-width dropdown button, never a card.
 * Tap to expand/collapse. A matching URL hash (Settings bar links such
 * as /dashboard/settings#voices) opens the section automatically.
 */
export default function DropdownSection({
  id,
  icon,
  title,
  subtitle,
  badge,
  defaultOpen = false,
  children,
}: DropdownSectionProps) {
  const [open, setOpen] = useState(defaultOpen);
  const reactId = useId().replace(/[^a-zA-Z0-9_-]/g, "");
  const panelId = `${id || reactId}-panel`;
  const buttonId = `${id || reactId}-button`;

  useEffect(() => {
    if (!id) return;
    const openFromHash = () => {
      if (window.location.hash === `#${id}`) setOpen(true);
    };
    openFromHash();
    window.addEventListener("hashchange", openFromHash);
    return () => window.removeEventListener("hashchange", openFromHash);
  }, [id]);

  return (
    <section id={id} className={styles.section}>
      <button
        id={buttonId}
        type="button"
        className={styles.button}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
      >
        <span className={styles.icon} aria-hidden="true">{icon}</span>
        <span className={styles.text}>
          <span className={styles.title}>{title}</span>
          {subtitle && <span className={styles.subtitle}>{subtitle}</span>}
        </span>
        {badge ? <span className={styles.badge}>{badge}</span> : <span aria-hidden="true" />}
        <span className={`${styles.chevron} ${open ? styles.chevronOpen : ""}`} aria-hidden="true">⌄</span>
      </button>
      {open && (
        <div id={panelId} role="region" aria-labelledby={buttonId} className={styles.content}>
          {children}
        </div>
      )}
    </section>
  );
}
