"use client";

import Link from "next/link";
import { useState } from "react";
import { CasePhotoUpload } from "@/components/case-photo-upload";
import { PesticideRegistry } from "@/components/clue/pesticide-registry";
import { api } from "@/lib/api";
import { PHOTO_UPLOAD_ENABLED } from "@/lib/features";
import { type Assessment, type SignState, STATE_LABEL, type SuggestResponse, obsParam } from "@/lib/symptoms";
import styles from "./clue-chat.module.css";

const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "numeric" });

/**
 * C3 symptom check: suggested signs (person confirms each) → rule result from reviewed relations →
 * linked conditions, stored forecast, official steps → optional save. Never names a confirmed disease.
 */
export function SymptomCheck({ farmId, text, data, canWrite, photo }: {
  farmId: string; text: string; data: SuggestResponse; canWrite: boolean; photo: Blob | null;
}) {
  const [states, setStates] = useState<Record<string, SignState>>(() => {
    const initial: Record<string, SignState> = {};
    for (const sign of data.signs) initial[sign.id] = "unknown";
    for (const item of data.suggestions) initial[item.clue_id] = item.state;
    return initial;
  });
  const [result, setResult] = useState<Assessment | null>(null);
  const [keep, setKeep] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [uploadId] = useState(() => crypto.randomUUID());
  const why = Object.fromEntries(data.suggestions.map((item) => [item.clue_id, item.why]));

  if (data.signs.length === 0) {
    return <div className={styles.note}>
      <b>증상 확인</b>
      <div className={styles.unknown}>아직 검토된 단서가 없어 증상 확인을 할 수 없어요. 관계표 검토 후 사용할 수 있어요.</div>
    </div>;
  }

  const run = async (save: boolean) => {
    setBusy(true); setError("");
    try {
      const observations = Object.entries(states).filter(([, state]) => state !== "unknown")
        .map(([clue_id, state]) => ({ clue_id, state }));
      setResult(save
        ? await api<Assessment>(`/farms/${farmId}/symptoms`, { method: "POST", body: JSON.stringify({ text, observations, keep_record: keep }) })
        : await api<Assessment>(`/farms/${farmId}/symptoms/assess?obs=${encodeURIComponent(obsParam(states))}`));
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  };

  return <div className={styles.note}>
    <div className={styles.answerHead}>
      <b>증상 확인 · 보이는 특징</b>
      <span className={`chip ${data.mode === "model" ? "chip-official" : "chip-synthetic"}`}>
        {data.mode === "model" ? "AI 제안 · 확인 필요" : "문장 비교 제안"}
      </span>
    </div>
    <p className={styles.meta}>검토된 단서 목록이에요. 실제로 본 것과 맞게 고쳐 주세요.</p>
    <ul className={styles.signs}>
      {data.signs.map((sign) => <li key={sign.id}>
        <span className={styles.signLabel}>{sign.label}</span>
        {why[sign.id] && <span className={styles.meta}>제안 이유: {why[sign.id]}</span>}
        <div className={styles.toggle} role="group" aria-label={`${sign.label} 관측`}>
          {(["support", "counter", "unknown"] as SignState[]).map((state) =>
            <button type="button" key={state} aria-pressed={states[sign.id] === state} disabled={!!result?.saved}
              onClick={() => { setStates((old) => ({ ...old, [sign.id]: state })); setResult(null); }}>
              {STATE_LABEL[state]}
            </button>)}
        </div>
        <details><summary className={styles.meta}>원문 보기 · {sign.locator}</summary><blockquote>{sign.quote}</blockquote></details>
      </li>)}
    </ul>
    {!result && <button type="button" disabled={busy} onClick={() => void run(false)}>가능성과 관리 방법 보기</button>}
    {error && <p className={styles.unknown} role="alert">{error}</p>}
    {result && <SymptomResult result={result} farmId={farmId} />}
    {result && !result.saved && canWrite && <div className={styles.saveRow}>
      <label><input type="checkbox" checked={keep} onChange={(event) => setKeep(event.target.checked)} /> 기록(Record)으로도 남기기</label>
      <button type="button" disabled={busy} onClick={() => void run(true)}>이 확인 저장</button>
    </div>}
    {result && !canWrite && <p className={styles.meta}>체험 계정은 저장하지 않아요. ‘내 밭 만들어 체험하기’로 내 밭을 만들면 저장할 수 있어요.</p>}
    {result?.saved && <div className={styles.fact}>
      <span className={styles.label}>저장했어요</span>
      관측 {result.saved.saved_observations}개와 오늘 저장된 예보 요약을 사례로 남겼어요.
      {result.saved.record_id && <> <Link href="/record">Record에서 보기</Link></>}
    </div>}
    {result?.saved && photo && PHOTO_UPLOAD_ENABLED && <div className={styles.cond}>
      <span className={styles.label}>첨부한 사진도 사례에 저장할까요?</span>
      <CasePhotoUpload farmId={farmId} bytes={photo} uploadId={uploadId} onUploading={setBusy}
        initialCase={{ id: result.saved.case_id, opened_at: result.saved.opened_at }} />
    </div>}
  </div>;
}

function SymptomResult({ result, farmId }: { result: Assessment; farmId: string }) {
  const steps = result.steps;
  const judged = result.judgment.status === "suspected" ? result.judgment : null;
  return <>
    {judged ? <div className={styles.judged}>
      <span className={styles.label}>규칙 판정 · 확진 아님</span>
      <b className={styles.judgedTitle}>{judged.title}</b>
      <p className={styles.meta}>근거 단서: {judged.basis.join(", ")}</p>
      <p className={styles.meta}>{judged.note}</p>
      {judged.more && <p className={styles.meta}>더 확인하면 좋아요: {judged.more}</p>}
    </div> : <div className={styles.unknown}>
      <span className={styles.label}>병명 판정 보류</span>
      {result.judgment.status === "held" ? result.judgment.reason : ""}
    </div>}
    <div className={result.candidates.length ? styles.cond : styles.unknown}>
      <span className={styles.label}>함께 살펴볼 가능성</span>
      {result.candidates.length
        ? <>검토된 관계로 보면 <b>{result.candidates.map((c) => c.label).join(", ")}</b> 가능성을 함께 살펴봐야 해요.</>
        : "고른 특징으로는 살펴볼 후보가 없어요."}
      {result.gate_text && <p className={styles.meta}>판단 보류: {result.gate_text}</p>}
      {result.question && <p className={styles.meta}>구분 질문: <b>{result.question.label}</b>
        {!result.saved && " 확인했으면 위 목록에서 해당 특징을 고친 뒤 다시 보기를 누르세요."}</p>}
    </div>
    {result.conditions.length > 0 && <div className={styles.cond}>
      <span className={styles.label}>관련 조건 · 원문</span>
      <ul className={styles.plain}>{result.conditions.map((item, index) =>
        <li key={index}><b>{item.candidate}</b> · {item.condition}
          <details><summary className={styles.meta}>{item.locator}</summary><blockquote>{item.text}</blockquote></details></li>)}</ul>
    </div>}
    <div className={styles.cond}>
      <span className={styles.label}>저장된 예보 <span className="chip chip-forecast">공식 예측 아님</span></span>
      {result.weather.events.length
        ? <ul className={styles.plain}>{result.weather.events.slice(0, 3).map((event) =>
          <li key={event.start_at}>비 예보 {time(event.start_at)} ~ {time(event.end_at)}</li>)}</ul>
        : <p className={styles.meta}>앞으로 저장된 비 예보가 없어요.</p>}
      <p className={styles.meta}>{result.weather.note}</p>
    </div>
    <div className={steps.length ? styles.fact : styles.unknown}>
      <span className={styles.label}>공식 원문의 관리 방법</span>
      {steps.length ? <ul className={styles.plain}>{steps.map((step, index) => <li key={index}>
        <b>{step.candidate}</b> · {step.kind === "reviewed_action" ? "검토된 일반 관리" : step.locator}
        <blockquote>{step.text}</blockquote>
        {step.url && <a href={step.url} target="_blank" rel="noreferrer">출처 열기</a>}
      </li>)}</ul> : "적재된 관리 방법 원문이 없어요."}
    </div>
    {judged && <PesticideRegistry farmId={farmId} disease={judged.label} grouped defaultOpen />}
    {result.candidates.slice(0, 2).filter((candidate) => candidate.id !== judged?.id).map((candidate) =>
      <PesticideRegistry key={candidate.id} farmId={farmId} disease={candidate.label} grouped />)}
    <a className={styles.lookup} href={result.pesticide_lookup_url} target="_blank" rel="noreferrer">농약안전정보시스템에서 등록 약제 확인</a>
    <p className={styles.caution}>{result.notice}</p>
  </>;
}
