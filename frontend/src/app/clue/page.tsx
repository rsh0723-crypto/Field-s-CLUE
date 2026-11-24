"use client";

import { ClueSlot } from "@/components/app/app-shell";
import { useDemoAccount } from "@/components/demo-access";
import { OfficialReferences } from "@/components/official-references";

export default function CluePage() {
  const { enabled, role } = useDemoAccount();
  return <>
    <div className="page-head">
      <h1 className="page-title">Clue</h1>
    </div>
    <p className="page-sub">식물 의사에게 묻듯이, 본 모습이나 궁금한 점을 편하게 말해 주세요.</p>
    {/* The conversation lives in the app shell and is attached here, so it survives tab changes. */}
    <ClueSlot />
    {/* Answers already cite the passages; the raw passage search stays for the admin only. */}
    {(!enabled || role === "admin") && <details className="clue-more">
      <summary>공식 원문 참고</summary>
      <OfficialReferences />
    </details>}
  </>;
}
