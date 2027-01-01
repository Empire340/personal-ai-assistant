import home from "../home.module.css";

/* Studio (Precision Black mockup list): one dark glass list, bold
   Open right, no emoji icons, no little arrows. */
const tools = [
  { title: "Voice Studio", href: "/dashboard/studio/voice" },
  { title: "Smart Reply", href: "/dashboard/studio/reply" },
  { title: "Image Studio", href: "/dashboard/studio/image" },
];

export default function StudioPage() {
  return (
    <div className={home.home}>
      <h1 className={home.title}>Studio</h1>
      <nav className={home.list} aria-label="Studio tools">
        {tools.map((tool) => (
          <a key={tool.title} href={tool.href} className={home.row}>
            <span className={home.label}>{tool.title}</span>
            <span className={home.open}>Open</span>
          </a>
        ))}
      </nav>
    </div>
  );
}
