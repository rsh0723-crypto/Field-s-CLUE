"use client";

import { NeedFarm } from "@/components/app/app-shell";
import { useFarms } from "@/components/app/farm-context";
import { ConnectionStatus } from "@/components/connection-status";
import { DemoAccountPanel, useDemoAccount } from "@/components/demo-access";
import { FarmSetup } from "@/components/farm/farm-setup";
import { MyFarmView } from "@/components/farm/my-farm-view";
import { FarmChecklist } from "@/components/farm-checklist";
import { FarmLocation } from "@/components/farm-location";
import { FarmSoil } from "@/components/farm-soil";

export default function MyFarmPage() {
  return <>
    <h1 className="visually-hidden">My Farm</h1>
    <VisitorStart />
    <NeedFarm>{(farmId, farmName) => <MyFarmView key={farmId} farmId={farmId} farmName={farmName} info={<>
      <FarmSetup />
      <FarmLocation key={`location-${farmId}`} farmId={farmId} />
      <FarmSoil key={`soil-${farmId}`} farmId={farmId} farmName={farmName} />
      <details className="clue-more"><summary>예보 기반 점검표 · 근거와 응답 이력</summary>
        <FarmChecklist key={`checks-${farmId}`} farmId={farmId} farmName={farmName} />
      </details>
    </>} />}</NeedFarm>
    <NoFarmSetup />
    <DemoAccountPanel />
    <ConnectionStatus />
  </>;
}

function NoFarmSetup() {
  // Registering the first farm happens here; once a farm is selected it lives under "밭 정보".
  return <NeedFarmMissing><FarmSetup /></NeedFarmMissing>;
}

function NeedFarmMissing({ children }: { children: React.ReactNode }) {
  const { farm, loading } = useFarms();
  return !loading && !farm ? <>{children}</> : null;
}

/** A visitor without a farm of its own sees how to make one before anything else. */
function VisitorStart() {
  const { role } = useDemoAccount();
  const { farms, loading } = useFarms();
  if (role !== "visitor" || loading || farms.some((farm) => farm.shared === false && farm.editable)) return null;
  return <section className="visitor-start" aria-labelledby="visitor-start-title">
    <h2 id="visitor-start-title">내 밭을 만들어 보세요</h2>
    <p className="hint">내 밭에서는 기록·사진·질문을 저장할 수 있어요. 공용 데모 밭은 둘러보기만 할 수 있어요.</p>
    <FarmSetup />
  </section>;
}
