// Run with: npm test   (Node's built-in test runner; no extra dependencies)
import assert from "node:assert/strict";
import { test, beforeEach } from "node:test";

const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};
globalThis.window = globalThis;
globalThis.Headers = Headers;

const { apiFetch, saveSession, clearSession, getAccessToken } = await import("../src/api/client.js");

beforeEach(() => store.clear());

test("apiFetch sends the bearer token when signed in", async () => {
  saveSession("tok123", { role: "patient", subject: "P1" });
  let seen;
  globalThis.fetch = async (url, options) => { seen = options.headers.get("Authorization"); return { ok: true }; };
  await apiFetch("http://x/test");
  assert.equal(seen, "Bearer tok123");
});

test("apiFetch sends no Authorization header when signed out", async () => {
  let seen = "unset";
  globalThis.fetch = async (url, options) => { seen = options.headers.get("Authorization"); return { ok: true }; };
  await apiFetch("http://x/test");
  assert.equal(seen, null);
});

test("clearSession removes token and identity (logout)", () => {
  saveSession("t", { role: "doctor" });
  assert.equal(getAccessToken(), "t");
  clearSession();
  assert.equal(getAccessToken(), null);
  assert.equal(store.get("medikiosk_identity"), undefined);
});
