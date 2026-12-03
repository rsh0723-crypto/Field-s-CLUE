import assert from "node:assert/strict";
import { test } from "node:test";
import { examDay, forArea } from "../src/lib/fertilizer.ts";

test("amounts per 10a scale to the field area", () => {
  assert.equal(forArea("10.3", 1000, "m2"), 10.3);
  assert.equal(forArea("10.3", 302.5, "pyeong"), 10.3);  // 302.5평 = 1,000㎡
  assert.equal(forArea("0", 500, "m2"), 0);
  assert.equal(forArea("", 500, "m2"), 0);
  assert.equal(forArea("abc", 500, "m2"), null);
  assert.equal(forArea("10", 0, "m2"), null);
});

test("soil test dates read as Korean dates", () => {
  assert.equal(examDay("20240401"), "2024. 4. 1.");
  assert.equal(examDay(""), "날짜 없음");
});
