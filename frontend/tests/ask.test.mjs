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

test("one Clue box routes a sentence like a doctor's first question", async () => {
  const { routeClue } = await import("../src/lib/ask.ts");
  for (const text of ["열매에 움푹 들어간 둥근 반점이 생겼어요", "잎에 점이 생겼어요", "열매가 물러져요",
    "땅 가까운 줄기가 검게 썩었어요", "그제 비 온 뒤 열매에 둥근 점이 생겼어", "열매에 점이 생겼는데 뭐예요?"]) {
    assert.equal(routeClue(text), "symptom", text);
  }
  for (const text of ["탄저병은 비가 오면 왜 번지나요?", "무슨 농약을 몇 배로 뿌려요?", "줄기 밑동이 썩으면?",
    "토마토 잎 반점은?", "이거 탄저병 맞아요?"]) {
    assert.equal(routeClue(text), "ask", text);
  }
  for (const text of ["오늘 물 줬어", "어제 비료 줬어", "오늘 한 일을 기록할래요", "방제했어요"]) {
    assert.equal(routeClue(text), "record", text);
  }
});
