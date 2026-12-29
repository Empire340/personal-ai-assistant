"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

// Conversations is no longer a menu option. Past conversations live
// under the History button beside the voice dropdown in AI chat.
export default function ConversationsPage() {
  const router = useRouter();
  useEffect(() => { router.replace("/dashboard/ai?history=1"); }, [router]);
  return <div className="inline-empty" role="status">Opening your History…</div>;
}
