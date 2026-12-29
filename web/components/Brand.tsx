export default function Brand({ compact = false }: { compact?: boolean }) {
  return <a className={`brand ${compact ? "brand-compact" : ""}`} href="/" aria-label="Musk AI home"><img className="brand-logo" src="/musk-ai-logo.webp" alt="Musk AI logo"/><span className="brand-name">Musk <b>AI</b></span></a>;
}
