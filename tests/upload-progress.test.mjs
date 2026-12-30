import assert from "node:assert";
import { uploadPercent } from "../web/lib/uploadLogic.ts";

// real bytes-sent percentage, clamped
assert.equal(uploadPercent(0, 1000), 0);
assert.equal(uploadPercent(250, 1000), 25);
assert.equal(uploadPercent(999, 1000), 100);
assert.equal(uploadPercent(1500, 1000), 100);
assert.equal(uploadPercent(-5, 1000), 0);
// unknown total never fakes progress
assert.equal(uploadPercent(500, 0), 0);
assert.equal(uploadPercent(Number.NaN, 1000), 0);
console.log("upload-progress: all assertions passed");
