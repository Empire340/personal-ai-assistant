export default function Brand({ compact = false }: { compact?: boolean }) {
  return <a className={`brand ${compact ? "brand-compact" : ""}`} href="/" aria-label="Personal AI home"><span className="brand-mark">✳</span><span>PERSONAL <b>AI</b><small>BY TYWISE</small></span></a>;
}
