"use client";

import { type AskResponse, KIND_LABEL, TOOL_LABEL, citeNumbers } from "@/lib/ask";
import { PesticideRegistry } from "@/components/clue/pesticide-registry";
import styles from "./clue-chat.module.css";

const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });

/** One answer: cited sentences, then the evidence each number points to. */
export function ClueAnswer({ data, farmId, onStartSymptoms }: { data: AskResponse; farmId?: string; onStartSymptoms?: () => void }) {
  const routed = data.tools.map((tool) => TOOL_LABEL[tool] ?? tool);
  return <div className={styles.note}>
    <div className={styles.answerHead}>
      <span className={`chip ${data.mode === "model" ? "chip-official" : "chip-synthetic"}`}>
        {data.mode === "model" ? "AI 설명 · 근거 인용" : "근거 검색"}
      </span>
      {routed.length > 0 && <span className={styles.meta}>찾아본 곳: {routed.join(" · ")}</span>}
    </div>
    <div className={data.status === "answered" || data.status === "found_records" ? styles.fact : styles.unknown}>
      {data.answer.map((sentence, index) => <p key={index} className={styles.sentence}>
        {sentence.text}
        {citeNumbers(sentence.cites, data.evidence).map((number) =>
          <sup key={number} className={styles.cite}><a href={`#evidence-${number}`}>[{number}]</a></sup>)}
      </p>)}
    </div>
    {data.status === "guarded" && data.intent === "pesticide_request" &&
      <a className={styles.lookup} href={data.pesticide_lookup_url} target="_blank" rel="noreferrer">농약안전정보시스템에서 등록 정보 확인</a>}
    {data.status === "guarded" && data.intent === "pesticide_request" && farmId && data.scope?.topic &&
      <PesticideRegistry farmId={farmId} disease={data.scope.topic} grouped />}
    {onStartSymptoms && <button type="button" className={styles.secondary} onClick={onStartSymptoms}>증상 알려 주기</button>}
    {data.evidence.length > 0 && <details className={styles.evidence} open={data.status !== "guarded"}>
      <summary>근거 {data.evidence.length}개 보기</summary>
      <ol>
        {data.evidence.map((item) => <li key={item.id} id={`evidence-${item.id + 1}`}>
          <span className={styles.label}>[{item.id + 1}] {KIND_LABEL[item.kind]}{item.synthetic ? " · 합성" : ""}</span>
          <b>{item.title}</b>{item.locator && <span className={styles.meta}> · {item.locator}</span>}
          <blockquote>{item.text}</blockquote>
          {item.notes && <p className={styles.meta}>메모: {item.notes}</p>}
          {item.kind === "official_passage" && <p className={styles.meta}>
            {item.publisher} · 원문 수집 시각 {item.collected_at ? time(item.collected_at) : "확인되지 않음"} · 원자료 기준일 {item.source_date ?? "확인되지 않음"}
            {item.license_status === "unconfirmed" ? " · 이용 조건 확인 필요" : ""}
          </p>}
          {item.url && (item.browsable
            ? <a href={item.url} target="_blank" rel="noreferrer">출처 열기</a>
            : <p className={styles.meta}>출처: {item.url} (기관 API 주소 · 브라우저로 열람되지 않아요)</p>)}
        </li>)}
      </ol>
    </details>}
    <p className={styles.caution}>{data.notice}</p>
  </div>;
}
