"use client";

import { Suspense } from "react";
import { NeedFarm } from "@/components/app/app-shell";
import { AndroidCamera } from "@/components/android-camera";
import { ClueChat } from "@/components/clue/clue-chat";
import { DemoWriteAccess } from "@/components/demo-access";
import { OfficialReferences } from "@/components/official-references";
import { PHOTO_UPLOAD_ENABLED } from "@/lib/features";

export default function CluePage() {
  return <>
    <div className="page-head">
      <h1 className="page-title">Clue</h1>
      <span className="chip chip-synthetic">병명을 확정하지 않아요</span>
    </div>
    <p className="page-sub">궁금한 점을 말하거나 적으면 날짜와 작업을 정리해 기록 초안을 만들어요. 저장은 확인한 뒤에만 해요.</p>
    <NeedFarm>{(farmId) => <Suspense fallback={<p role="status">대화를 준비하는 중이에요.</p>}>
      <ClueChat key={farmId} farmId={farmId} />
    </Suspense>}</NeedFarm>
    {PHOTO_UPLOAD_ENABLED && <DemoWriteAccess><details className="clue-more" open>
      <summary>사진으로 남기기</summary>
      <AndroidCamera />
    </details></DemoWriteAccess>}
    <details className="clue-more">
      <summary>공식 원문 참고</summary>
      <OfficialReferences />
    </details>
  </>;
}
