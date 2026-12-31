export const dynamic = 'force-static';

import type { MetadataRoute } from "next";

const icon = { src: "/musk-ai-icon.webp", sizes: "1120x1120", type: "image/webp" };

export default function manifest(): MetadataRoute.Manifest {
  return {
    id: "/",
    name: "Musk AI — Your Personal AI",
    short_name: "Musk AI",
    description:
      "Your personal AI assistant: it learns how you think, remembers what matters, and helps you reply, write and create voice notes in your own voice.",
    lang: "en",
    dir: "ltr",
    start_url: "/dashboard",
    scope: "/",
    display: "standalone",
    display_override: ["standalone", "minimal-ui"],
    background_color: "#ffffff",
    theme_color: "#e10600",
    categories: ["productivity", "utilities"],
    prefer_related_applications: false,
    icons: [{ ...icon, purpose: "any" }],
    shortcuts: [
      {
        name: "AI Assistant",
        short_name: "AI",
        description: "Chat with your personal AI",
        url: "/dashboard/ai",
        icons: [icon],
      },
      {
        name: "Voice Chat",
        short_name: "Voice",
        description: "Talk to your AI — speak or type a message",
        url: "/dashboard/voice-chat",
        icons: [icon],
      },
      {
        name: "Voice Studio",
        short_name: "Studio",
        description: "Create and send voice notes",
        url: "/dashboard/studio/voice",
        icons: [icon],
      },
      {
        name: "History",
        short_name: "History",
        description: "Visit your past conversations",
        url: "/dashboard/ai?history=1",
        icons: [icon],
      },
    ],
    share_target: { action: "/dashboard", method: "GET", params: { title: "title", text: "text", url: "url" } },
  };
}
