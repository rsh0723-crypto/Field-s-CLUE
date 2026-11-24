"use client";

import { NeedFarm } from "@/components/app/app-shell";
import { RecordPanel } from "@/components/record/record-panel";

export default function RecordPage() {
  return <>
    <h1 className="page-title">Record</h1>
    <p className="page-sub">오늘 한 일을 골라 한 줄로 남겨요.</p>
    <NeedFarm>{(farmId) => <RecordPanel key={farmId} farmId={farmId} />}</NeedFarm>
  </>;
}
