"use client";

import { useEffect, useRef, useState } from "react";

/** Homepage menu: Preview / Features / FAQ / Sign in in one dropdown
 *  sitting close to the Musk AI letter-heading logo. */
export default function HomeNavMenu() {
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
          <a href="#preview" onClick={() => setOpen(false)}>Preview</a>
          <a href="#features" onClick={() => setOpen(false)}>Features</a>
          <a href="#faq" onClick={() => setOpen(false)}>FAQ</a>
          <a className="home-signin-link" href="/sign-in" onClick={() => setOpen(false)}>Sign in ↗</a>
        </nav>
      )}
    </div>
  );
}
