import assert from "node:assert/strict";
import { afterEach, beforeEach, test } from "node:test";
import { api, apiRequest, demoToken, setDemoToken } from "../src/lib/api.ts";

const originalFetch = globalThis.fetch;
let expired;

beforeEach(() => {
  const store = new Map();
  const browser = new EventTarget();
  browser.sessionStorage = {
    getItem: (key) => store.get(key) ?? null,
    setItem: (key, value) => store.set(key, value),
    removeItem: (key) => store.delete(key),
  };
  globalThis.window = browser;
  expired = 0;
  browser.addEventListener("fields-clue-login-required", () => { expired += 1; });
  setDemoToken("");
});

afterEach(() => {
  setDemoToken("");
  globalThis.fetch = originalFetch;
  delete globalThis.window;
});

test("an expired current session is removed and asks for login", async () => {
  setDemoToken("a".repeat(43));
  globalThis.fetch = async () => new Response(null, { status: 401 });
  await apiRequest("/farms");
  assert.equal(demoToken(), "");
  assert.equal(expired, 1);
});

test("a late 401 from a logged-out session cannot erase the new login", async () => {
  const oldToken = "a".repeat(43);
  const newToken = "b".repeat(43);
  let finish;
  setDemoToken(oldToken);
  globalThis.fetch = (_url, options) => {
    assert.equal(options.headers.get("Authorization"), `Bearer ${oldToken}`);
    return new Promise((resolve) => { finish = resolve; });
  };
  const previousRequest = apiRequest("/farms");
  setDemoToken("");
  setDemoToken(newToken);
  finish(new Response(null, { status: 401 }));
  await previousRequest;
  assert.equal(demoToken(), newToken);
  assert.equal(expired, 0);
});

test("a pre-login request cannot clear a later authenticated session", async () => {
  let finish;
  globalThis.fetch = () => new Promise((resolve) => { finish = resolve; });
  const previousRequest = apiRequest("/farms");
  setDemoToken("b".repeat(43));
  finish(new Response(null, { status: 401 }));
  await previousRequest;
  assert.equal(demoToken(), "b".repeat(43));
  assert.equal(expired, 0);
});

test("wrong login credentials do not expire an unrelated current session", async () => {
  setDemoToken("a".repeat(43));
  globalThis.fetch = async () => new Response(null, { status: 401 });
  await apiRequest("/auth/login", { method: "POST" });
  assert.equal(demoToken(), "a".repeat(43));
  assert.equal(expired, 0);
});

test("JSON and binary requests authenticate through headers only", async () => {
  const token = "a".repeat(43);
  setDemoToken(token);
  globalThis.fetch = async (url, options) => {
    assert.equal(url.includes(token), false);
    assert.equal(options.headers.get("Authorization"), `Bearer ${token}`);
    assert.equal(options.headers.get("Content-Type"), "application/json");
    assert.equal(options.cache, "no-store");
    return new Response('{"ok":true}', { status: 200 });
  };
  assert.deepEqual(await api("/farms"), { ok: true });
  globalThis.fetch = async (_url, options) => {
    assert.equal(options.headers.get("Content-Type"), "image/jpeg");
    assert.equal(options.headers.get("Authorization"), `Bearer ${token}`);
    return new Response(null, { status: 201 });
  };
  assert.equal((await apiRequest("/photo", {
    method: "POST", headers: { "Content-Type": "image/jpeg" }, body: new Uint8Array([1]),
  })).status, 201);
});
