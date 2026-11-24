"use client";

import { ClueSlot } from "@/components/app/app-shell";
import { OfficialReferences } from "@/components/official-references";

export default function CluePage() {
  return <>
    <div className="page-head">
      <h1 className="page-title">Clue</h1>
    </div>
    <p className="page-sub">본 증상이나 궁금한 점을 말하면 공식 자료에서 단서를 찾아 함께 살펴봐요. 기록은 확인한 뒤에만 남겨요.</p>
    {/* The conversation lives in the app shell and is attached here, so it survives tab changes. */}
    <ClueSlot />
    <details className="clue-more">
      <summary>공식 원문 참고</summary>
      <OfficialReferences />
    </details>
  </>;
}
