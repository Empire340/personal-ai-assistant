export default function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <a className={`brand brand-lockup ${compact ? "brand-compact" : ""}`} href="/" aria-label="Musk AI — home">
      {/* Transparent orb + transparent name: one lockup, no rectangle box. */}
      <img className="brand-orb" src="/musk-ai-orb.webp" alt="" width={547} height={485} decoding="async" fetchPriority="high" />
      <img className="brand-name-img" src="/musk-ai-name.webp" alt="Musk AI" width={1305} height={255} decoding="async" fetchPriority="high" />
    </a>
  );
}
