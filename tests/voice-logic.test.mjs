import assert from "node:assert";
import { isEcho, normalizeSpeech, presetFallbackNote, shouldBargeIn, silenceDelayMs } from "../web/lib/voiceLogic.ts";
// echo: mic hearing the AI reply must not send or barge in
assert.equal(isEcho("hello musk", "Hello, Musk! How are you?", true), true);
assert.equal(shouldBargeIn("hello musk", "Hello, Musk! How are you?", true), false);
// real user speech over the reply barges in
assert.equal(shouldBargeIn("wait stop that", "Hello, Musk! How are you?", true), true);
assert.equal(shouldBargeIn("wait stop that", "Hello", false), false);
// pause-to-send timing
assert.equal(silenceDelayMs(true, false), 1400);
assert.equal(silenceDelayMs(false, true), 2600);
assert.equal(silenceDelayMs(false, false), null);
assert.equal(normalizeSpeech("Hello,  MUSK!"), "hello musk");
assert.match(presetFallbackNote("Marcus"), /Marcus.*default voice \(Aria\)/);
console.log("voice-logic: all assertions passed");
