import DropdownSection from "@/components/DropdownSection";
import styles from "@/components/DropdownSection.module.css";

const tools = [
  { icon: "🎙", title: "Voice Studio", text: "Find a voice that sounds like you, and bring your words to life.", state: "AVAILABLE", href: "/dashboard/studio/voice" },
  { icon: "💬", title: "Reply Studio", text: "Get a thoughtful first draft for the message you need to send.", state: "AVAILABLE", href: "/dashboard/studio/reply" },
  { icon: "▧", title: "Image Studio", text: "Create an image, or upload a photo and change its background.", state: "AVAILABLE", href: "/dashboard/studio/image" },
];

export default function StudioPage() {

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">🎙 YOUR STUDIO</div>
          <h1>Your ideas,<br /><em>in good company.</em></h1>
          <p>Tap a tool to open it.</p>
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
          <a className={styles.openLink} href={tool.href}>Open {tool.title}</a>
        </DropdownSection>
      ))}
    </>
  );
}
