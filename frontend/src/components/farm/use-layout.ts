"use client";

import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

export const FIELD = { columns: 32, rows: 20 };
export type Zone = { crop: string; x: number; y: number; w: number; h: number };
export type Layout = { version: number; columns: number; rows: number; zones: Zone[]; created_at: string };

/** Latest crop-zone layout of a farm (versioned on the server; every save appends a version). */
export function useLayout(farmId: string | undefined) {
  const [layout, setLayout] = useState<Layout | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!farmId) return;
    let active = true;
    api<Layout | null>(`/farms/${farmId}/layout`).then(
      (value) => { if (active) { setLayout(value); setError(""); } },
      (failure: Error) => { if (active) setError(failure.message); },
    ).finally(() => { if (active) setLoaded(true); });
    return () => { active = false; };
  }, [farmId]);

  const save = useCallback(async (zones: Zone[]) => {
    if (!farmId) return;
    const next = await api<Layout>(`/farms/${farmId}/layout`, {
      method: "POST",
      body: JSON.stringify({ base_version: layout?.version ?? 0, columns: FIELD.columns, rows: FIELD.rows, zones }),
    });
    setLayout(next);
    return next;
  }, [farmId, layout?.version]);

  return { layout, loaded, error, save };
}

/** Crop codes repeated by planted area, for the moving rows. */
export function cropMix(zones: Zone[] | undefined): string[] {
  if (!zones?.length) return ["pepper"];
  const area: Record<string, number> = {};
  let total = 0;
  for (const zone of zones) { area[zone.crop] = (area[zone.crop] || 0) + zone.w * zone.h; total += zone.w * zone.h; }
  const list: string[] = [];
  for (const [crop, value] of Object.entries(area)) {
    for (let index = 0; index < Math.max(1, Math.round(value / total * 10)); index++) list.push(crop);
  }
  return list;
}

export function mainCrop(zones: Zone[] | undefined): string {
  const mix = cropMix(zones);
  const counts: Record<string, number> = {};
  mix.forEach((crop) => { counts[crop] = (counts[crop] || 0) + 1; });
  return Object.entries(counts).sort((a, b) => b[1] - a[1])[0]?.[0] || "pepper";
}
