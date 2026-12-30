import type { Metadata, Viewport } from "next";
import "./globals.css";
// Georgia everywhere (headings + body): a system serif, so no webfont
// download, no layout shift, and it renders identically on phone/desktop.

const siteName = "Musk AI";
const title = "Musk AI — Your Personal AI. Your Way.";
const description =
  "Musk AI is your personal AI assistant: it learns how you think, remembers what matters, understands how you communicate, and helps you reply, write and create voice notes in your own voice.";
const logo = { url: "/musk-ai-logo.webp", width: 2240, height: 1120, alt: "Musk AI logo" };

export const metadata: Metadata = {
  metadataBase: new URL(process.env.NEXT_PUBLIC_SITE_URL || "https://p01--personal-ai-web--bgrhktj56fl4.code.run"),
  title: { default: title, template: "%s · Musk AI" },
  description,
  applicationName: siteName,
  authors: [{ name: "Musk" }],
  creator: "Musk",
  publisher: siteName,
  category: "technology",
  keywords: [
    "Musk AI",
    "personal AI assistant",
    "AI assistant",
    "AI memory",
    "voice chat AI",
    "voice notes",
    "reply assistant",
    "personal AI",
  ],
  alternates: { canonical: "/" },
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [{ url: "/musk-ai-icon.webp", type: "image/webp" }],
    shortcut: ["/musk-ai-icon.webp"],
    apple: [{ url: "/musk-ai-icon.webp", type: "image/webp" }],
  },
  appleWebApp: { capable: true, title: siteName, statusBarStyle: "default" },
  formatDetection: { telephone: false },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-image-preview": "large",
      "max-snippet": -1,
      "max-video-preview": -1,
    },
  },
  openGraph: {
    type: "website",
    locale: "en_US",
    url: "/",
    siteName,
    title,
    description,
    images: [logo],
  },
  twitter: {
    card: "summary_large_image",
    title,
    description,
    images: [logo],
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  colorScheme: "light dark",
  themeColor: "#e10600",
};

// Skip-link styling lives here so the link works on every route without
// depending on globals.css. It stays off-screen until keyboard focus.
const skipLinkCss = `
.skip-link{position:fixed;top:12px;left:12px;z-index:100;padding:10px 16px;border-radius:999px;background:#e10600;color:#fff;font:700 14px Georgia,"Times New Roman",serif;text-decoration:none;transform:translateY(-300%);transition:transform .15s ease}
.skip-link:focus-visible{transform:translateY(0);outline:3px solid #191919;outline-offset:2px}
#main-content:focus{outline:none}
`;

const themeBoot = `(function(){try{var e=(localStorage.getItem("pa_email")||"guest").trim().toLowerCase();var t=localStorage.getItem("pa_theme:"+e);if(["premium","black","orange","champagne","sapphire"].indexOf(t)<0)t="premium";document.documentElement.dataset.theme=t;document.documentElement.style.colorScheme=(t==="black"||t==="sapphire")?"dark":"light";}catch(_){document.documentElement.dataset.theme="premium";}})();`;
export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-theme="premium" suppressHydrationWarning>
      <body>
        <script dangerouslySetInnerHTML={{ __html: themeBoot }} />
        <style>{skipLinkCss}</style>
        <a className="skip-link" href="#main-content">
          Skip to main content
        </a>
        {children}
      </body>
    </html>
  );
}
