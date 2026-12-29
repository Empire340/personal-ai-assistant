"use client";

import { useEffect, useRef, useState } from "react";

/** Homepage menu: Preview / Features / FAQ / Sign in in one dropdown
 *  sitting close to the Musk AI letter-heading logo. */
export default function HomeNavMenu({ items }: { items?: [string, string][] }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    function onPointer(event: PointerEvent) {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onPointer);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("pointerdown", onPointer);
    };
  }, [open]);

  return (
    <div className="home-nav-menu" ref={root}>
      <button
        type="button"
        className="home-nav-button"
        aria-haspopup="true"
        aria-expanded={open}
        aria-controls="home-nav-dropdown"
        onClick={() => setOpen((value) => !value)}
      >
        Menu <span aria-hidden="true" className="home-nav-chevron">▾</span>
      </button>
      {open && (
        <nav id="home-nav-dropdown" className="home-nav-dropdown" aria-label="Primary">
          {(items ?? [["#preview", "Preview"], ["#features", "Features"], ["#faq", "FAQ"], ["/sign-in", "Sign in ↗"]] as [string, string][]).map(([href, label]) => (
            <a key={href} href={href} onClick={() => setOpen(false)}>{label}</a>
          ))}
        </nav>
      )}
    </div>
  );
}
