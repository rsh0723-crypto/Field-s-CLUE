"use client";

import { NeedFarm } from "@/components/app/app-shell";
import { FarmAlertInbox } from "@/components/farm-alert-inbox";
import { FarmChecklist } from "@/components/farm-checklist";

export default function InboxPage() {
  return <>
    <h1 className="page-title">Inbox</h1>
    <p className="page-sub">우리 밭 · 강우 사건 · 지역 안내 알림과 점검함이 있어요. 예보에서 나온 알림은 공식 예측이 아니에요.</p>
    <NeedFarm>{(farmId, farmName) => <>
      <FarmAlertInbox key={farmId} farmId={farmId} />
      <div id="inbox-checks" className="demo-section"><FarmChecklist key={`checks-${farmId}`} farmId={farmId} farmName={farmName} /></div>
    </>}</NeedFarm>
  </>;
}
