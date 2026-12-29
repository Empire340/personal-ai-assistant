"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

// Voice Chat is no longer a separate menu category: it lives inside AI
// chat (voice dropdown + on/off + History beside it). Old links land there
// with voice turned on.
export default function VoiceChatPage() {
  const router = useRouter();
  useEffect(() => { router.replace("/dashboard/ai?voice=1"); }, [router]);
  return <div className="inline-empty" role="status">Opening AI chat with voice on…</div>;
}
