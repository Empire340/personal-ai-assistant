import type { MetadataRoute } from "next";

export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Musk AI", short_name: "Musk AI", start_url: "/dashboard", scope: "/", display: "standalone",
    background_color: "#ffffff", theme_color: "#e10600", icons: [{ src: "/musk-ai-logo.webp", sizes: "any", type: "image/webp" }],
    share_target: { action: "/dashboard", method: "GET", params: { title: "title", text: "text", url: "url" } },
  };
}
