"use client";

import { NeedFarm } from "@/components/app/app-shell";
import { ConnectionStatus } from "@/components/connection-status";
import { DemoAccountPanel } from "@/components/demo-access";
import { FarmSetup } from "@/components/farm/farm-setup";
import { FarmLocation } from "@/components/farm-location";
import { FarmSoil } from "@/components/farm-soil";

export default function MyFarmPage() {
  return <>
    <h1 className="page-title">My Farm</h1>
    <FarmSetup />
    <NeedFarm>{(farmId, farmName) => <>
      <FarmLocation key={`location-${farmId}`} farmId={farmId} />
      <FarmSoil key={`soil-${farmId}`} farmId={farmId} farmName={farmName} />
    </>}</NeedFarm>
    <DemoAccountPanel />
    <ConnectionStatus />
  </>;
}
