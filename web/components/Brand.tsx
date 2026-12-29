export default function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <a className={`brand ${compact ? "brand-compact" : ""}`} href="/" aria-label="Musk AI — home">
      <img className="brand-logo" src="/musk-ai-logo.webp" alt="Musk AI" width={compact ? 180 : 260} height={compact ? 90 : 130} decoding="async" fetchPriority="high" style={{ width: compact ? 180 : 260, height: "auto", maxWidth: "70vw" }} />
    </a>
  );
}
