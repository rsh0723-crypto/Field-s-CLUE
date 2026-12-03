// Fertilizer contract (backend app/fertilizer.py). Values are shown as the RDA services give them.

export type Amounts = Record<"pre_Fert_N" | "pre_Fert_P" | "pre_Fert_K" | "post_Fert_N" | "post_Fert_P" | "post_Fert_K", string>;
export type Exam = Record<string, string>;
export type Fertilizer = {
  crop: string; variants: string[]; variant: string | null;
  standard: { crop_code: string; crop_name: string; amounts: Amounts; fetched_at: string; unit: string; source: string } | null;
  parcel: { jibun: string; consented_at: string; version: number } | null;
  soil_test: { status: "found" | "none"; fetched_at: string; exams: Exam[]; source: string;
    fields: Record<string, { label: string; unit: string }>; prescription?: Prescription | null } | null;
  prescription: { available: boolean; reason: string };
  notice: string;
};
export type Lot = { selection_token: string; jibun: string };
export type Prescription = {
  crop_code: string; crop_name: string; amounts: Amounts; unit: string; source: string;
  compost: Record<"pre_Compost_Cattl" | "pre_Compost_Pig" | "pre_Compost_Chick" | "pre_Compost_Mix", string>;
};
export const COMPOST: [keyof Prescription["compost"], string][] = [
  ["pre_Compost_Cattl", "우분 퇴비"], ["pre_Compost_Pig", "돈분 퇴비"], ["pre_Compost_Chick", "계분 퇴비"], ["pre_Compost_Mix", "혼합 퇴비"],
];

export const AREA_UNITS = { pyeong: { label: "평", m2: 400 / 121 }, m2: { label: "㎡", m2: 1 } } as const;
export type AreaUnit = keyof typeof AREA_UNITS;

/** kg for the given field area from an amount per 10a (1,000 ㎡); null when not a number. */
export function forArea(perTenAre: string, area: number, unit: AreaUnit): number | null {
  const value = Number(perTenAre);
  if (!Number.isFinite(value) || !Number.isFinite(area) || area <= 0) return null;
  return Math.round(value * area * AREA_UNITS[unit].m2 / 1000 * 10) / 10;
}

/** 20240401 → 2024. 4. 1. */
export function examDay(value: string): string {
  const match = /^(\d{4})(\d{2})(\d{2})$/.exec(value);
  return match ? `${match[1]}. ${Number(match[2])}. ${Number(match[3])}.` : value || "날짜 없음";
}
