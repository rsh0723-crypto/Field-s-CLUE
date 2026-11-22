import assert from "node:assert/strict";
import { test } from "node:test";
import { citeNumbers, looksLikeQuestion } from "../src/lib/ask.ts";

test("questions and field notes are told apart for links from Today", () => {
  assert.equal(looksLikeQuestion("탄저병은 비 오면 왜 번지나요?"), true);
  assert.equal(looksLikeQuestion("어떻게 예방해"), true);
  assert.equal(looksLikeQuestion("그제 비 온 뒤 열매에 둥근 점이 생겼어"), false);
  assert.equal(looksLikeQuestion("오늘 물 줬어"), false);
});

test("citations show only evidence the server returned, numbered from 1", () => {
  const evidence = [{ id: 0 }, { id: 1 }];
  assert.deepEqual(citeNumbers([1, 0, 1, 7], evidence), [1, 2]);
  assert.deepEqual(citeNumbers([], evidence), []);
});
