import assert from "node:assert/strict";
import { test } from "node:test";
import { groupBySource } from "../src/lib/references.ts";

const source = (id) => ({
  id, title: id, url: `https://agri.test.kr/${id}`, browsable: true, publisher: "합성", license: "합성",
  license_status: "unconfirmed", acquisition: "saved_copy", acquisition_note: "합성",
  collected_at: null, source_date: null, loaded_at: "2026-11-21T03:00:00+00:00",
});
const passage = (id, sourceId, score) => ({
  passage_id: id, ordinal: 1, locator: id, text: id, score, source: source(sourceId),
});

test("passages stay with their own source and keep the ranked order", () => {
  const groups = groupBySource([passage("a2", "A", 2), passage("b1", "B", 2), passage("a1", "A", 1)]);
  assert.deepEqual(groups.map((group) => group.source.id), ["A", "B"]);
  assert.deepEqual(groups[0].passages.map((item) => item.passage_id), ["a2", "a1"]);
  assert.equal(groups[0].source.collected_at, null);
});

test("no results produce no source cards", () => {
  assert.deepEqual(groupBySource([]), []);
});
