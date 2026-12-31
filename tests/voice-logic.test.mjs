import assert from "node:assert";
import { isEcho, normalizeSpeech, presetFallbackNote, shouldBargeIn, silenceDelayMs, isSpeechLevel, shouldFinishUtterance, preferredRecorderMime, extractSentences } from "../web/lib/voiceLogic.ts";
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
assert.match(presetFallbackNote("Marcus"), /Marcus.*Elon Musk/);
assert.equal(isSpeechLevel(.03,.005),true);
assert.equal(isSpeechLevel(.01,.005),false);
assert.equal(shouldFinishUtterance({speechMs:800,silenceMs:1200,segmentMs:2000}),true);
assert.equal(shouldFinishUtterance({speechMs:100,silenceMs:2000,segmentMs:2100}),false);
assert.equal(preferredRecorderMime(m=>m==="audio/mp4"),"audio/mp4");
// sentence TTS extraction: complete sentences stream out early,
// decimals never split, final flushes the tail exactly once
let out = extractSentences("Factory A is 25.81 percent. Factory B is");
assert.deepEqual(out.sentences, ["Factory A is 25.81 percent."]);
assert.equal(out.rest, "Factory B is");
out = extractSentences(out.rest + " 33.87 percent. Done", true);
assert.deepEqual(out.sentences, ["Factory B is 33.87 percent.", "Done"]);
assert.equal(out.rest, "");
assert.deepEqual(extractSentences("Timing test OK", true).sentences,
  ["Timing test OK"]);
console.log("voice-logic: all assertions passed");
