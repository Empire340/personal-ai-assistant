"use client";

import { useEffect, useState } from "react";
import { VOICE_OPTIONS, loadVoiceReferenceIds, voiceStatusNote } from "@/lib/voices";

export default function VoicePicker({ value, onChange }: { value: string; onChange: (voiceId: string) => void }) {
  const [refs, setRefs] = useState<Record<string, string>>({});
  useEffect(() => { setRefs(loadVoiceReferenceIds()); }, [value]);
  return <div className="voice-picker">
    <span className="voice-picker-label">VOICE</span>
    <div className="voice-picker-options" role="radiogroup" aria-label="Voice Chat voice">
      {VOICE_OPTIONS.map(voice => {
        const ready = voice.isDefault || Boolean(refs[voice.id]);
        return <button key={voice.id} type="button" role="radio" aria-checked={value === voice.id}
          className={`voice-option ${value === voice.id ? "selected" : ""}`} onClick={() => onChange(voice.id)}>
          <b>{voice.name}</b><small>{voice.gender} · {voice.description}</small>
          <i>{voice.isDefault ? "Default voice" : refs[voice.id] ? "Reference ID saved" : "Add reference ID in Settings"}</i>
          {!ready && <span className="voice-option-dot" aria-hidden="true"/>}
        </button>;
      })}
    </div>
    <p className="voice-picker-note">{voiceStatusNote(value)}</p>
  </div>;
}
