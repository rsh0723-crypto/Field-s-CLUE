import assert from "node:assert/strict";
import { test } from "node:test";
import { firstOverlap, hasOverlap, overlaps } from "../src/lib/zones.ts";

test("zones that share a cell overlap; zones that only touch do not", () => {
  const a = { x: 0, y: 0, w: 4, h: 4 };
  assert.equal(overlaps(a, { x: 3, y: 3, w: 2, h: 2 }), true);
  assert.equal(overlaps(a, { x: 4, y: 0, w: 2, h: 4 }), false);
  assert.equal(overlaps(a, { x: 0, y: 4, w: 4, h: 2 }), false);
  assert.equal(overlaps(a, { x: 1, y: 1, w: 1, h: 1 }), true);
});

test("new zones are checked against existing ones and old layouts are flagged", () => {
  const zones = [{ x: 0, y: 0, w: 4, h: 4 }, { x: 6, y: 0, w: 4, h: 4 }];
  assert.equal(firstOverlap(zones, { x: 7, y: 2, w: 3, h: 3 }), 1);
  assert.equal(firstOverlap(zones, { x: 0, y: 5, w: 3, h: 3 }), -1);
  assert.equal(hasOverlap(zones), false);
  assert.equal(hasOverlap([...zones, { x: 2, y: 2, w: 2, h: 2 }]), true);
});
