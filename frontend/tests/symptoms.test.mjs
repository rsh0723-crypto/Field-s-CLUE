import assert from "node:assert/strict";
import { test } from "node:test";
import { filterSigns, splitSigns, viewDiseases, viewFit } from "../src/lib/symptoms.ts";

const signs = [
  { id: "A", label: "과실에 움푹 들어간 원형 반점", quote: "움푹 들어간 원형반점" },
  { id: "B", label: "잎 앞면에 흰 가루", quote: "잎에 흰 가루 모양" },
  { id: "C", label: "포기 전체가 시들어 죽음", quote: "포기 전체가 시든다" },
];

test("suggested or answered signs come first; the rest fold away", () => {
  const { first, rest } = splitSigns(signs, { A: "unknown", B: "unknown", C: "counter" }, new Set(["A"]));
  assert.deepEqual(first.map((s) => s.id), ["A", "C"]);
  assert.deepEqual(rest.map((s) => s.id), ["B"]);
});

test("the folded list is narrowed by every word typed", () => {
  assert.deepEqual(filterSigns(signs, "흰 가루").map((s) => s.id), ["B"]);
  assert.deepEqual(filterSigns(signs, "  ").map((s) => s.id), ["A", "B", "C"]);
  assert.deepEqual(filterSigns(signs, "포기 반점"), []);
});

test("each candidate to look at shows its fit and the diseases whose registry it lists", () => {
  assert.equal(viewFit({ matched: ["과실 반점"], seen: 2 }), "단서 1/2");
  assert.deepEqual(viewDiseases({ label: "탄저병", members: [] }), ["탄저병"]);
  assert.deepEqual(viewDiseases({ label: "바이러스병", members: ["모자이크병", "칼라병"] }), ["모자이크병", "칼라병"]);
});
