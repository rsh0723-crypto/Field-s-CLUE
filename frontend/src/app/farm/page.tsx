"use client";

import { Suspense } from "react";
import { NeedFarm } from "@/components/app/app-shell";
import { useFarms } from "@/components/app/farm-context";
import { ConnectionStatus } from "@/components/connection-status";
import { DemoAccountPanel, useDemoAccount } from "@/components/demo-access";
import { FarmSetup } from "@/components/farm/farm-setup";
import { MyFarmView } from "@/components/farm/my-farm-view";
import { FarmChecklist } from "@/components/farm-checklist";
import { FarmFertilizer } from "@/components/farm-fertilizer";
import { FarmLocation } from "@/components/farm-location";
import { FarmSoil } from "@/components/farm-soil";

export default function MyFarmPage() {
  return <>
    <h1 className="visually-hidden">My Farm</h1>
    <Suspense><NeedFarm>{(farmId, farmName) => <MyFarmView key={farmId} farmId={farmId} farmName={farmName} info={<>
      <FarmSetup />
      <FarmLocation key={`location-${farmId}`} farmId={farmId} />
      <FarmFertilizer key={`fert-${farmId}`} farmId={farmId} />
      <FarmSoil key={`soil-${farmId}`} farmId={farmId} farmName={farmName} />
      <details className="clue-more"><summary>예보 기반 점검표 · 근거와 응답 이력</summary>
        <FarmChecklist key={`checks-${farmId}`} farmId={farmId} farmName={farmName} />
      </details>
    </>} />}</NeedFarm></Suspense>
    <NoFarmSetup />
    <DemoAccountPanel />
    <AdminOnly><ConnectionStatus /></AdminOnly>
  </>;
}

/** Operations details (server connection) are for the admin; farmers do not need them. */
function AdminOnly({ children }: { children: React.ReactNode }) {
  const { enabled, role } = useDemoAccount();
  return !enabled || role === "admin" ? <>{children}</> : null;
}

function NoFarmSetup() {
  // Registering the first farm happens here; once a farm is selected it lives under "밭 정보".
  return <NeedFarmMissing><FarmSetup /></NeedFarmMissing>;
}

function NeedFarmMissing({ children }: { children: React.ReactNode }) {
  const { farm, loading } = useFarms();
  return !loading && !farm ? <>{children}</> : null;
}
