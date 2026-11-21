"use client";

import { useFarms } from "@/components/app/farm-context";
import { FarmScene } from "@/components/farm/farm-scene";
import { useLayout } from "@/components/farm/use-layout";

/** The selected farm walking behind the Today popup (blurred while the popup is open). */
export function TodayScene() {
  const { farm } = useFarms();
  const { layout } = useLayout(farm?.id);
  return <FarmScene zones={layout?.zones} />;
}
