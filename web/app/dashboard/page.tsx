import home from "./home.module.css";

/* Precision Black dashboard (approved mockup 2026-12-31, applied
   exactly 2027-01-01): red orb + Musk AI sits top-left in the shell,
   then one big "Start something" and ONE dark glass list — AI with
   indented History, Studio with its three indented tools. Every row
   is a full working link with bold Open on the right, no little
   arrows, full labels never truncated. Settings lives only in the
   bottom navigation. */
const rows: { href: string; title: string; indent?: boolean; main?: boolean }[] = [
  { href: "/dashboard/ai", title: "AI", main: true },
  { href: "/dashboard/ai?history=1", title: "History", indent: true },
  { href: "/dashboard/studio", title: "Studio", main: true },
  { href: "/dashboard/studio/voice", title: "Voice Studio", indent: true },
  { href: "/dashboard/studio/reply", title: "Smart Reply", indent: true },
  { href: "/dashboard/studio/image", title: "Image Studio", indent: true },
];

export default function HomePage() {
  return (
    <div className={home.home}>
      <h1 className={home.title}>Start something</h1>
      <nav className={home.list} aria-label="Start something">
        {rows.map((row) => (
          <a
            key={row.title}
            href={row.href}
            className={`${home.row}${row.indent ? ` ${home.indent}` : ""}${row.main ? ` ${home.main}` : ""}`}
          >
            <span className={home.label}>{row.title}</span>
            <span className={home.open}>Open</span>
          </a>
        ))}
      </nav>
    </div>
  );
}
