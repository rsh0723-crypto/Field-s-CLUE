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
    </div>
    <p className="page-sub">본 증상이나 궁금한 점을 말하면 공식 자료에서 단서를 찾아 함께 살펴봐요. 기록은 확인한 뒤에만 남겨요.</p>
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
