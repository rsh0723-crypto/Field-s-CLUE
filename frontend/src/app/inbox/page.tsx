"use client";

import { NeedFarm } from "@/components/app/app-shell";
import { FarmAlertInbox } from "@/components/farm-alert-inbox";

export default function InboxPage() {
  return <>
    <h1 className="page-title">Inbox</h1>
    <p className="page-sub">알림이 쌓여요. 눌러서 자세히 보고, 받을 알림은 My Farm의 알림 설정에서 정해요. 예보에서 나온 알림은 공식 예측이 아니에요.</p>
    <NeedFarm>{(farmId) => <FarmAlertInbox key={farmId} farmId={farmId} />}</NeedFarm>
  </>;
}
