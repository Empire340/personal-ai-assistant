import assert from "node:assert/strict";
import fs from "node:fs";
const read = (p) => fs.readFileSync(new URL(p, import.meta.url), "utf8");

const lib = await import("../web/lib/googleAuth.ts");
const jwt = (claims) =>
  `h.${Buffer.from(JSON.stringify(claims)).toString("base64url")}.s`;
const token = jwt({ sub: "user-123", email: "musk@example.com" });

// Success callback: tokens + expiry parsed, identity from JWT claims.
const ok = lib.parseGoogleCallback(
  `#access_token=${token}&refresh_token=refresh-1&expires_in=3600&token_type=bearer`,
);
assert.equal(ok.kind, "session");
assert.equal(ok.session.access_token, token);
assert.equal(ok.session.refresh_token, "refresh-1");
assert.equal(ok.session.expires_in, 3600);
assert.deepEqual(ok.session.user, { id: "user-123", email: "musk@example.com" });

// Error callback (hash and query forms) surfaces a readable message.
const err = lib.parseGoogleCallback("#error=access_denied&error_description=User+cancelled");
assert.equal(err.kind, "error");
assert.match(err.message, /cancelled/);
assert.equal(lib.parseGoogleCallback("", "?error=server_error").kind, "error");

// Plain visit: nothing to do. Bad expiry values are dropped, not NaN.
assert.deepEqual(lib.parseGoogleCallback(""), { kind: "none" });
assert.equal(lib.parseGoogleCallback("#access_token=x&expires_in=abc").session.expires_in, undefined);

// Page: noticeable Google button in both modes, callback stores + routes.
const page = read("../web/app/sign-in/page.tsx");
assert.match(page, /Continue with Google/);
assert.match(page, /auth-google/);
assert.match(page, /\/auth\/google-url\?origin=/);
assert.match(page, /parseGoogleCallback\(window\.location\.hash/);
assert.match(page, /verifyAndEnter\(result\.session\)/);
assert.match(page, /"\/me"/); // session verified before dashboard
assert.match(page, /router\.replace\("\/dashboard"\)/);
assert.match(page, /Forgot password\?/);
assert.match(page, /Resend confirmation/);
assert.match(page, /\/auth\/forgot-password/);
assert.match(page, /\/auth\/resend-confirmation/);
assert.match(page, /15_000/); // Google button watchdog unlocks
assert.match(page, /clearSession\(\)/); // stale session cleared first
assert.match(page, /href="\/privacy"/);
// Blocked Google account gets the specific testing message.
const blocked = lib.parseGoogleCallback(
  "#error=access_denied&error_description=Access+blocked");
assert.match(blocked.message, /approved test accounts/);
// Recovery callback is typed so the page can route to reset.
const recovery = lib.parseGoogleCallback(
  `#access_token=${token}&type=recovery`);
assert.equal(recovery.kind, "session");
assert.equal(recovery.callbackType, "recovery");
// Reset + privacy routes exist with the right wiring.
const reset = read("../web/app/reset-password/page.tsx");
assert.match(reset, /\/auth\/reset-password/);
assert.match(reset, /pa_recovery_token/);
assert.match(reset, /replaceState/);
const privacy = read("../web/app/privacy/page.tsx");
assert.match(privacy, /Privacy Policy/);
assert.match(privacy, /canonical: "\/privacy"/);
assert.match(page, /replaceState/); // tokens scrubbed from the URL
const css = read("../web/app/globals.css");
assert.match(css, /\.auth-google\{[^}]*min-height:54px/);

console.log("google-auth ok");
