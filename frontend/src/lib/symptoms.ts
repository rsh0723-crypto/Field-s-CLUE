// Symptom-check contract (backend app/agent/symptom_routes.py). Signs come from reviewed relations only.

export type SignState = "support" | "counter" | "unknown";
export type Sign = { id: string; label: string; locator: string; quote: string };
export type Suggestion = { clue_id: string; state: SignState; why: string };
export type PhotoRead = { quality: "clear" | "unclear" | "not_crop"; seen: string };
export type SuggestResponse = {
  mode: "model" | "rules"; suggestions: Suggestion[]; signs: Sign[];
  note?: string | null; photo?: PhotoRead | null;
};
export type WeatherPattern = {
  from: string; to: string; hours: number; rain_hours: number; mean_temp: number; max_temp: number;
  mean_humidity: number; max_humidity: number; source: string;
};
export type Cause = { steps: { title: string; short: string; text: string; sources: { locator: string; text: string }[] }[]; weather_note: string };
export type Judgment =
  // kind "group": signs fit only one group of look-alike diseases (e.g. viruses); members are its diseases (0006).
  | { status: "suspected"; kind?: "disease" | "group"; id: string; ids?: string[]; members?: string[]; label: string; title: string; basis: string[]; note: string; more: string; cause?: Cause | null }
  | { status: "held"; reason: string };
// A pair the NCPMS text itself calls alike, with its sentence and the difference it names.
export type Passage = { topic: string; passage_id: string; quote: string };
export type NotedLookalike = { part?: string; sign?: string; similar: Passage; difference?: Passage | null };
export type Vectors = { vector: string; diseases: string[]; sources: { disease: string; passage_id: string; quote: string }[] }[];
export type CareStep = { candidate: string; kind: "reviewed_action" | "official_passage"; text: string; locator?: string; url: string | null };
export type ToView = {
  id: string; ids: string[]; label: string; kind: "disease" | "group"; members: string[]; title: string;
  matched: string[]; unmatched: string[]; seen: number; note: string;
  cause?: Cause | null; steps: CareStep[]; vectors: Vectors;
};
export type Assessment = {
  judgment: Judgment;
  outcome: string; gate_reason: string | null; gate_text: string;
  candidates: { id: string; label: string; has_support: boolean }[];
  // 0006: diseases fitting every seen sign, and symptom look-alikes from the knowledge graph.
  possible?: { id: string; label: string; has_support: boolean }[];
  lookalikes?: { id: string; label: string; shared_signs: string[]; shared_parts: string[]; group?: string | null; similar_looks?: string[]; noted?: NotedLookalike | null }[];
  // 2026-12-03: insects the official text says carry the suspected virus (registry shown only).
  vectors?: Vectors;
  // 2026-12-05: held across several diseases — each one to look at, with its own cause, care and registry.
  // Not a judgment: the word '의심' is kept for one disease (0004).
  to_view?: ToView[];
  question: { id: string; label: string } | null;
  // 0006: while the signs fit several diseases, one more sign to check (rules choose it).
  next_sign?: { id: string; label: string; question: string } | null;
  has_location?: boolean;
  observations: { clue_id: string; state: SignState; label: string }[];
  conditions: { candidate: string; condition: string; locator: string; text: string }[];
  weather: { issued_at: string | null; events: { start_at: string; end_at: string }[]; note: string };
  steps: CareStep[];
  pesticide_lookup_url: string; notice: string; reviewed_relation_count: number;
  compare?: Compare | null;
  saved: { case_id: string; opened_at: string; record_id: string | null; saved_observations: number;
    pattern?: WeatherPattern | null; has_location?: boolean; suspected?: string | null;
    alerts_on?: boolean; repeated?: boolean } | null;
};

export const STATE_LABEL: Record<SignState, string> = { support: "있음", counter: "없음", unknown: "모름" };

/** Signs to show first: suggested or already answered. The rest fold under "직접 고르기". */
export function splitSigns<T extends { id: string; label: string }>(signs: T[], states: Record<string, SignState>,
  suggested: Set<string>): { first: T[]; rest: T[] } {
  const first = signs.filter((sign) => suggested.has(sign.id) || states[sign.id] !== "unknown");
  return { first, rest: signs.filter((sign) => !first.includes(sign)) };
}

/** Narrow the folded list by words in the sign or its source passage. */
export function filterSigns<T extends { label: string; quote: string }>(signs: T[], query: string): T[] {
  const words = query.trim().split(/\s+/).filter(Boolean);
  if (!words.length) return signs;
  return signs.filter((sign) => words.every((word) => sign.label.includes(word) || sign.quote.includes(word)));
}

export type SaveChoice = { keep_record: boolean; alerts: boolean };

export function obsParam(states: Record<string, SignState>): string {
  return Object.entries(states).filter(([, state]) => state !== "unknown")
    .map(([id, state]) => `${id}:${state}`).join(",");
}

export async function blobToBase64(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(binary);
}

export type SymptomCase = {
  case_id: string; opened_at: string; suspected: string | null; pattern: WeatherPattern | null; signs: string[];
  crop: string | null; absent: string[]; photos: number; sources: string[];
};

/** "비 12시간 · 평균 26℃ · 습도 88%" from a stored forecast pattern. */
export function patternText(pattern: WeatherPattern): string {
  return `비 ${pattern.rain_hours}시간 · 평균 ${pattern.mean_temp}℃ · 습도 ${pattern.mean_humidity}%`;
}

/** Two candidates side by side, from reviewed relations only (backend symptoms.compare). */
export type Compare = {
  candidates: { label: string; parts: string[]; signs: { label: string; seen: boolean }[]; conditions: string[] }[];
  shared_conditions: string[];
};

/** 과/와 after a Korean word (역병과, 탄저병과, 오이와). */
export function withGwa(word: string): string {
  const last = word.charCodeAt(word.length - 1);
  const final = last >= 0xac00 && last <= 0xd7a3 ? (last - 0xac00) % 28 : 0;
  return `${word}${final ? "과" : "와"}`;
}

/** "단서 1/2": how many of the signs the person saw this candidate's reviewed relations hold. */
export function viewFit(view: Pick<ToView, "matched" | "seen">): string {
  return `단서 ${view.matched.length}/${view.seen}`;
}

/** The diseases whose registry tables a candidate shows: a group's members, else itself. */
export function viewDiseases(view: Pick<ToView, "label" | "members">): string[] {
  return view.members.length ? view.members : [view.label];
}
