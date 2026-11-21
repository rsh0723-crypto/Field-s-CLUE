"use client";

import { NeedFarm } from "@/components/app/app-shell";
import { RecordPanel } from "@/components/record/record-panel";

export default function RecordPage() {
  return <>
    <h1 className="page-title">Record</h1>
    <p className="page-sub">오늘 한 일을 한 번에 남겨요. 지난 기록의 상태도 바꿀 수 있어요.</p>
    <NeedFarm>{(farmId) => <RecordPanel key={farmId} farmId={farmId} />}</NeedFarm>
  </>;
}
