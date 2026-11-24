// Free-question contract (backend app/agent/ask.py). Answers only cite evidence the server returned.

export type EvidenceKind = "official_passage" | "knowledge" | "weather" | "record";
export type Evidence = {
  id: number; kind: EvidenceKind; title: string; text: string; locator: string;
  url: string | null; browsable: boolean; reviewed: boolean; synthetic: boolean;
  publisher?: string; collected_at?: string | null; source_date?: string | null;
  license_status?: "confirmed" | "unconfirmed"; notes?: string; issued_at?: string | null;
};
export type AskStatus = "answered" | "not_found" | "guarded" | "out_of_scope" | "found_records";
export type AskResponse = {
  mode: "model" | "rules"; status: AskStatus; intent: string; tools: string[];
  answer: { text: string; cites: number[] }[]; evidence: Evidence[];
  scope?: { crop: string; topic: string }; notice: string; pesticide_lookup_url: string;
};

export const KIND_LABEL: Record<EvidenceKind, string> = {
  official_passage: "공식 원문 · 검토 전",
  knowledge: "검토된 지식",
  weather: "저장된 예보 · 공식 예측 아님",
  record: "이 밭의 기록",
};

export const TOOL_LABEL: Record<string, string> = {
  official_passages: "공식 원문",
  knowledge_graph: "지식 그래프",
  weather: "예보",
  records: "작업 기록",
};

/** Sentence-ending and question words that mark a question rather than a field note. */
export function looksLikeQuestion(text: string): boolean {
  const value = text.trim();
  return /[?？]$/.test(value)
    || /(왜|어떻게|무엇|뭐|뭘|언제|어디|어떤|인가요|나요|까요|할까|될까|돼요\?|맞아|맞나|알려)/.test(value);
}

/** 1-based citation numbers shown next to each sentence, in evidence order. */
export function citeNumbers(cites: number[], evidence: Evidence[]): number[] {
  const known = new Set(evidence.map((item) => item.id));
  return [...new Set(cites)].filter((cite) => known.has(cite)).sort((a, b) => a - b).map((cite) => cite + 1);
}

export type ClueRoute = "symptom" | "ask" | "record";
// Something seen on the plant now: a part or sign word with an observed-state ending.
const SIGN = /(잎|열매|과실|고추|줄기|밑동|뿌리|포기|꽃|반점|점이|점들|병반|무늬|포자|곰팡이|구멍)/;
const OBSERVED = /(생겼|생겨|났어|났네|나요$|있어|있네|있음|보여|보이|됐어|되었|변했|변해|물러|무르|시들|썩었|썩어|말라|말랐|떨어졌|번졌|퍼졌|갈색|검게|검은|하얗|노랗)/;
const WORK = /(물\s?줬|물\s?주|물을\s?줬|비료|방제|살포|뿌렸|심었|정식|수확했|따냈|김매|풀\s?뽑|기록할래|기록해|작업)/;

/**
 * One Clue box, like a doctor's first question: a description of the plant goes to the symptom
 * check, a question to cited answers, anything else (work done) to a record draft.
 */
export function routeClue(text: string): ClueRoute {
  const value = text.trim();
  if (SIGN.test(value) && OBSERVED.test(value)) return "symptom";
  if (looksLikeQuestion(value)) return "ask";
  if (WORK.test(value)) return "record";
  return SIGN.test(value) ? "symptom" : "record";
}
