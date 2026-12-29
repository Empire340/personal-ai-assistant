import DropdownSection from "@/components/DropdownSection";
import styles from "@/components/DropdownSection.module.css";

const tools = [
  { icon: "🎙", title: "Voice Studio", text: "Find a voice that sounds like you, and bring your words to life.", state: "AVAILABLE", href: "/dashboard/studio/voice" },
  { icon: "↗", title: "Reply Studio", text: "Get a thoughtful first draft for the message you need to send.", state: "AVAILABLE", href: "/dashboard/studio/reply" },
  { icon: "▧", title: "Image Studio", text: "Create an image, or upload a photo and change its background.", state: "AVAILABLE", href: "/dashboard/studio/image" },
  { icon: "Aa", title: "Writing Studio", text: "Shape a thought into words that feel clear and considered.", state: "COMING SOON" },
  { icon: "▷", title: "Video Studio", text: "Bring stories and concepts into motion.", state: "COMING SOON" },
  { icon: "⌕", title: "Research Studio", text: "Make space for deeper questions and clearer takeaways.", state: "COMING SOON" },
  { icon: "☷", title: "Planning Studio", text: "Turn what’s on your mind into a path forward.", state: "COMING SOON" },
];

export default function StudioPage() {
  const available = tools.filter((tool) => tool.href).length;
  const comingSoon = tools.length - available;

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">🎙 YOUR STUDIO</div>
          <h1>Your ideas,<br /><em>in good company.</em></h1>
          <p>Tap a tool to open its dropdown. {available} available · {comingSoon} coming soon.</p>
        </div>
      </div>

      {tools.map((tool, index) => (
        <DropdownSection
          key={tool.title}
          icon={tool.icon}
          title={tool.title}
          subtitle={tool.text}
          badge={tool.state}
          defaultOpen={index === 0}
        >
          {tool.href ? (
            <a className={styles.openLink} href={tool.href}>
              Open {tool.title} <span aria-hidden="true">↗</span>
            </a>
          ) : (
            <p className={styles.note}>Coming soon — a little more room is being made.</p>
          )}
        </DropdownSection>
      ))}
    </>
  );
}
