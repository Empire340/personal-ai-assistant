import assert from "node:assert";
import { isEcho, normalizeSpeech, presetFallbackNote, shouldBargeIn, silenceDelayMs, isSpeechLevel, shouldFinishUtterance, preferredRecorderMime, extractSentences, detectVoiceAction, isPureVoiceCommand, FISH_FIRST_SENTENCE_WAIT_MS, FISH_SENTENCE_WAIT_MS, FISH_FIRST_SENTENCE_NO_BROWSER_WAIT_MS, FISH_SENTENCE_NO_BROWSER_WAIT_MS, fishWaitMs } from "../web/lib/voiceLogic.ts";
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

// deterministic voice app-actions (screenshot wording included)
assert.equal(detectVoiceAction("Can you respond back to me in voice?"), "voice-on");
assert.equal(detectVoiceAction("I can't hear anything you say"), "voice-on");
assert.equal(detectVoiceAction("Turn voice on"), "voice-on");
assert.equal(detectVoiceAction("speak to me"), "voice-on");
assert.equal(detectVoiceAction("Turn voice off"), "voice-off");
assert.equal(detectVoiceAction("stop speaking, text only"), "voice-off");
assert.equal(detectVoiceAction("End live"), "end-live");
assert.equal(detectVoiceAction("stop listening"), "end-live");
assert.equal(detectVoiceAction("What is the capital of France?"), null);
assert.equal(detectVoiceAction("Write a voice note about my day"), null);
assert.equal(isPureVoiceCommand("Can you respond back to me in voice?"), true);
assert.equal(isPureVoiceCommand("Turn voice on and tell me a long story about rockets and space"), false);
assert.ok(FISH_FIRST_SENTENCE_WAIT_MS <= 3000);
// Fish deadline: short only when browser speech has real voices to
// fall back to; with no browser voices Fish is the only audio path,
// so it gets 20s first sentence / 12s later instead of a 3s abort.
assert.equal(FISH_FIRST_SENTENCE_WAIT_MS, 3000);
assert.equal(FISH_SENTENCE_WAIT_MS, 8000);
assert.equal(FISH_FIRST_SENTENCE_NO_BROWSER_WAIT_MS, 20000);
assert.equal(FISH_SENTENCE_NO_BROWSER_WAIT_MS, 12000);
assert.equal(fishWaitMs(true, true), 3000);
assert.equal(fishWaitMs(false, true), 8000);
assert.equal(fishWaitMs(true, false), 20000);
assert.equal(fishWaitMs(false, false), 12000);
