"use client";

import { useMemo, useState } from "react";
import { api, savedToken } from "@/lib/api";

const emotionTags = ["happy", "excited", "calm", "sad", "angry", "whispering", "laughing", "serious", "surprised", "confident", "curious", "sighing"];
type VoiceResult = { audio_base64: string; formats: { mp3?: string; ogg?: string; m4a?: string } };
type ShareTarget = "WhatsApp" | "Telegram" | "Signal" | "Discord";
type ShareSpec = { format: "ogg" | "m4a"; filename: string; mime: string; title: string; url?: string };
const shareSpecs: Record<ShareTarget, ShareSpec> = {
  WhatsApp: { format: "ogg", filename: "voice-note.opus", mime: "audio/ogg", title: "Voice note for WhatsApp", url: "https://wa.me/" },
  Telegram: { format: "ogg", filename: "voice-note.ogg", mime: "audio/ogg", title: "Voice note for Telegram", url: "https://t.me/" },
  Signal: { format: "m4a", filename: "voice-note.m4a", mime: "audio/mp4", title: "Voice note for Signal" },
  Discord: { format: "ogg", filename: "voice-note.ogg", mime: "audio/ogg", title: "Voice note for Discord", url: "https://discord.com/channels/@me" },
};

function audioBlob(value: string, type: string) {
  const raw = value.startsWith("data:") && value.includes(",") ? value.slice(value.indexOf(",") + 1) : value;
  const bytes = Uint8Array.from(atob(raw), character => character.charCodeAt(0));
  return new Blob([bytes], { type });
}
function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob); const link = document.createElement("a");
  link.href = url; link.download = filename; link.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export default function VoiceStudioPage() {
  const [text, setText] = useState("Hello Musk I am Empire Personal AI");
  const [referenceId, setReferenceId] = useState("03397b4c4be74759b72533b663fbd001");
  const [result, setResult] = useState<VoiceResult | null>(null);
  const [busy, setBusy] = useState(false); const [error, setError] = useState(""); const [notice, setNotice] = useState("");
  const [webhook, setWebhook] = useState(""); const [fallbackTarget, setFallbackTarget] = useState<ShareTarget | null>(null);
  const count = useMemo(() => text.length, [text]);
  function addTag(tag: string) { setText(current => `${current}${current && !current.endsWith(" ") ? " " : ""}[${tag}]`); }
  function download(format: "mp3" | "ogg" | "m4a", filename: string) {
    const encoded = result?.formats?.[format] || (format === "mp3" ? result?.audio_base64 : undefined);
    if (!encoded) { setError(`The generated ${format.toUpperCase()} audio is not available.`); return; }
    const mime = format === "mp3" ? "audio/mpeg" : format === "m4a" ? "audio/mp4" : "audio/ogg";
    saveBlob(audioBlob(encoded, mime), filename);
  }
  async function generate() {
    const token = savedToken(); if (!token) { setError("Please sign in again to generate voice."); return; }
    setBusy(true); setError(""); setNotice(""); setFallbackTarget(null);
    try { setResult(await api<VoiceResult>("/voice", { method: "POST", body: JSON.stringify({ text, ...(referenceId.trim() ? { reference_id: referenceId.trim() } : {}) }) }, token)); }
    catch (caught) { setError(caught instanceof Error ? caught.message : "Voice generation failed."); }
    finally { setBusy(false); }
  }
  async function addEmotionTags() {
    const token = savedToken(); if (!token) { setError("Please sign in again to add emotion tags."); return; }
    setBusy(true); setError("");
    try { const tagged = await api<{ text: string }>("/voice/tags", { method: "POST", body: JSON.stringify({ text }) }, token); setText(tagged.text); setNotice("Emotion tags added."); }
    catch (caught) { setError(caught instanceof Error ? caught.message : "Could not add emotion tags."); }
    finally { setBusy(false); }
  }
  function removeTags() { setText(current => current.replace(/\s*\[[^\]]+\]/g, "").replace(/\s+/g, " ").trim()); setNotice("Emotion tags removed."); }
  async function shareTo(target: ShareTarget) {
    if (!result) return;
    setError(""); setNotice(""); setFallbackTarget(null);
    const spec = shareSpecs[target]; const encoded = result.formats[spec.format];
    if (!encoded) { setError(`${target} sharing needs the generated ${spec.format.toUpperCase()} file, which the service did not return.`); return; }
    const file = new File([audioBlob(encoded, spec.mime)], spec.filename, { type: spec.mime });
    try {
      if (!navigator.canShare || !navigator.share || !navigator.canShare({ files: [file] })) {
        saveBlob(file, spec.filename); setFallbackTarget(target);
        setNotice(`${spec.filename} downloaded. Follow the ${target} steps below to attach it yourself.`); return;
      }
      await navigator.share({ files: [file], title: spec.title });
      setNotice(`The ${target} share sheet closed. Check the selected chat to confirm delivery.`);
    } catch (caught) {
      if (caught instanceof DOMException && caught.name === "AbortError") { setNotice(`${target} sharing was cancelled. No message was sent.`); return; }
      setError(caught instanceof Error ? `Could not open the ${target} share sheet: ${caught.message}` : `Could not open the ${target} share sheet.`);
    }
  }
  async function sendDiscord() {
    if (!result) return; if (!webhook.trim()) { setError("Enter a Discord webhook URL first."); return; }
    const encoded = result.formats.ogg;
    if (!encoded) { setError("The generated OGG audio is not available for Discord webhook delivery."); return; }
    try {
      const blob = audioBlob(encoded, "audio/ogg"); const { waveform, durationSecs } = await makeWaveform(blob);
      const form = new FormData();
      form.append("payload_json", JSON.stringify({ content: text, flags: 8192, attachments: [{ id: 0, filename: "voice-note.ogg", description: "Voice note", duration_secs: durationSecs, waveform }] }));
      form.append("files[0]", blob, "voice-note.ogg");
      const response = await fetch(webhook.trim(), { method: "POST", body: form });
      if (!response.ok) throw new Error(`Discord returned ${response.status}.`);
      setNotice("Discord webhook accepted the voice note in the channel this webhook belongs to. This did not send a DM."); setError("");
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Could not send the Discord voice note."); }
  }
  return <><div className="page-heading"><div><div className="eyebrow">VOICE STUDIO</div><h1>Make it <em>sound like you.</em></h1><p>Shape a message, add emotion, and generate a voice note.</p></div><a className="studio-back-link" href="/dashboard/studio">← Studio</a></div>
    <section className="studio-form-panel"><label className="studio-field-label" htmlFor="voice-text">YOUR MESSAGE <span>{count} characters</span></label><textarea id="voice-text" className="studio-textarea" value={text} onChange={event => setText(event.target.value)} rows={5} placeholder="Write what you want to say…" />
      <div className="studio-field-row"><label className="studio-field-label" htmlFor="voice-reference">VOICE REFERENCE ID</label><input id="voice-reference" className="studio-input" value={referenceId} onChange={event => setReferenceId(event.target.value)} /></div>
      <div className="studio-actions"><button className="studio-action-button" onClick={addEmotionTags} disabled={busy}>Add Emotion Tags</button><button className="studio-action-button subtle" onClick={removeTags}>Remove tags</button></div>
      <div className="emotion-picker"><span className="studio-field-label">MANUAL EMOTION TAGS</span><div>{emotionTags.map(tag => <button key={tag} onClick={() => addTag(tag)}>{tag}</button>)}</div></div>
      <button className="button button-gold studio-generate" onClick={generate} disabled={busy || !text.trim()}>{busy ? "Working…" : "Generate voice"}<span>↗</span></button>
      {error && <p className="studio-error" role="alert">{error}</p>}{notice && <p className="studio-notice" role="status">{notice}</p>}
    </section>
    {result && <VoiceOutput result={result} download={download} text={text} webhook={webhook} setWebhook={setWebhook} sendDiscord={sendDiscord} shareTo={shareTo} fallbackTarget={fallbackTarget} setNotice={setNotice} />}
    </>;
}

function VoiceOutput({ result, download, text, webhook, setWebhook, sendDiscord, shareTo, fallbackTarget, setNotice }: { result: VoiceResult; download: (format: "mp3" | "ogg" | "m4a", filename: string) => void; text: string; webhook: string; setWebhook: (value: string) => void; sendDiscord: () => void; shareTo: (target: ShareTarget) => void; fallbackTarget: ShareTarget | null; setNotice: (value: string) => void }) {
  const audioUrl = useMemo(() => URL.createObjectURL(audioBlob(result.formats.mp3 || result.audio_base64, "audio/mpeg")), [result]);
  return <section className="studio-form-panel result-panel"><h2>Generated voice</h2><audio controls src={audioUrl} />
    <h3>Share a voice note</h3><p>Choose an app to open its system share sheet and pick a chat. Delivery is completed in that app.</p>
    <div className="share-app-grid">{(["WhatsApp", "Telegram", "Signal", "Discord"] as const).map(target => <button className="share-app-button" key={target} onClick={() => shareTo(target)}>{target}</button>)}</div>
    {fallbackTarget && <ShareFallback target={fallbackTarget} />}
    <div className="download-grid"><button onClick={() => download("mp3", "voice-note.mp3")}>Download MP3 <small>voice-note.mp3</small></button><button onClick={() => download("ogg", "voice-note.ogg")}>Download OGG <small>voice-note.ogg</small></button><button onClick={() => download("m4a", "voice-note.m4a")}>Download M4A <small>voice-note.m4a</small></button></div>
    <div className="discord-send"><h3>Discord webhook delivery</h3><p>Posts a voice message in the channel this webhook belongs to. The webhook URL determines the channel; this does not send a DM.</p><input className="studio-input" type="url" value={webhook} onChange={event => setWebhook(event.target.value)} placeholder="Discord webhook URL" aria-label="Discord webhook URL"/><button className="studio-action-button" onClick={sendDiscord}>Send to webhook channel</button></div>
    <div className="social-caption"><h3>Social caption</h3><p>Use the generated voice note with Instagram, Facebook, or X. These platforms do not accept an imported voice note directly.</p><button className="studio-action-button" onClick={() => { navigator.clipboard.writeText(text).then(() => setNotice("Caption copied."), () => setNotice("Caption could not be copied. Select and copy the message text instead.")); }}>Copy caption</button></div>
  </section>;
}
function ShareFallback({ target }: { target: ShareTarget }) {
  const spec = shareSpecs[target];
  return <div className="share-fallback"><h3>Send the downloaded file in {target}</h3><p>Open {target}, open the chat, then attach and send <b>{spec.filename}</b>. The web cannot post directly into that chat as a native voice note; depending on your platform, the file may appear as an audio attachment.</p><div className="share-fallback-links">{spec.url ? <a href={spec.url} target="_blank" rel="noreferrer">Open {target} ↗</a> : <span>Signal has no useful web link for opening a chat.</span>}</div></div>;
}
async function makeWaveform(blob: Blob): Promise<{ waveform: string; durationSecs: number }> {
  const context = new AudioContext();
  try {
    const data = await blob.arrayBuffer(); const decoded = await context.decodeAudioData(data);
    const channel = decoded.getChannelData(0); const samples = 64; const stride = Math.max(1, Math.floor(channel.length / samples));
    const bars = Array.from({ length: samples }, (_, index) => { let peak = 0; for (let sample = index * stride; sample < Math.min(channel.length, (index + 1) * stride); sample++) peak = Math.max(peak, Math.abs(channel[sample])); return Math.max(1, Math.round(peak * 255)); });
    return { waveform: btoa(String.fromCharCode(...bars)), durationSecs: decoded.duration };
  } finally { await context.close(); }
}
