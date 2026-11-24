"use client";

import Link from "next/link";
import { type ReactNode, useState } from "react";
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
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [uploadId] = useState(() => crypto.randomUUID());
  const [alertsOn, setAlertsOn] = useState(false);
  const why = Object.fromEntries(data.suggestions.map((item) => [item.clue_id, item.why]));

  if (data.signs.length === 0) {
    return <div className={styles.note}>
      <b>증상 확인</b>
      <div className={styles.unknown}>아직 검토된 단서가 없어 증상 확인을 할 수 없어요. 관계표 검토 후 사용할 수 있어요.</div>
    </div>;
  }

  const run = async (save: boolean, alertsToo = false) => {
    setBusy(true); setError("");
    try {
      const observations = Object.entries(states).filter(([, state]) => state !== "unknown")
        .map(([clue_id, state]) => ({ clue_id, state }));
      const next = save
        ? await api<Assessment>(`/farms/${farmId}/symptoms`, { method: "POST", body: JSON.stringify({ text, observations, keep_record: true }) })
        : await api<Assessment>(`/farms/${farmId}/symptoms/assess?obs=${encodeURIComponent(obsParam(states))}`);
      if (save && alertsToo && next.saved?.pattern) setAlertsOn(await turnOnAlerts(farmId));
      setResult(next);
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  };

  const signList = <ul className={styles.signs}>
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
  </ul>;
  const seen = Object.values(states).filter((state) => state === "support").length;

  return <div className={styles.note}>
    <div className={styles.answerHead}>
      <b>증상 확인</b>
      <span className={`chip ${data.mode === "model" ? "chip-official" : "chip-synthetic"}`}>
        {data.mode === "model" ? "AI 제안 · 확인 필요" : "문장 비교 제안"}
      </span>
    </div>
    {result ? <details className={styles.fold}>
      <summary><span>확인한 단서 {seen}개</span><span className={styles.meta}>고치기 ›</span></summary>
      {signList}
    </details> : <>
      <p className={styles.meta}>보이는 특징을 골라 두었어요. 실제로 본 것과 맞게 고쳐 주세요.</p>
      {signList}
      <button type="button" disabled={busy} onClick={() => void run(false)}>결과 보기</button>
    </>}
    {error && <p className={styles.unknown} role="alert">{error}</p>}
    {result && <SymptomResult result={result} farmId={farmId} record={<RecordCard
      result={result} canWrite={canWrite} busy={busy} alertsOn={alertsOn} farmId={farmId}
      onSave={(alertsToo) => void run(true, alertsToo)} onAlerts={async () => setAlertsOn(await turnOnAlerts(farmId))} />} />}
    {result?.saved && photo && PHOTO_UPLOAD_ENABLED && <div className={styles.cond}>
      <span className={styles.label}>첨부한 사진도 사례에 저장할까요?</span>
      <CasePhotoUpload farmId={farmId} bytes={photo} uploadId={uploadId} onUploading={setBusy}
        initialCase={{ id: result.saved.case_id, opened_at: result.saved.opened_at }} />
    </div>}
  </div>;
}

async function turnOnAlerts(farmId: string): Promise<boolean> {
  const endpoint = `/farms/${farmId}/alerts/settings`;
  try {
    const current = await api<{ own_record_alerts: boolean; version: number }>(endpoint);
    if (!current.own_record_alerts) {
      await api(endpoint, { method: "PATCH", body: JSON.stringify({ own_record_alerts: true, version: current.version }) });
    }
    return true;
  } catch { return false; }
}

const CAUSE_TONES = [styles.toneSoil, styles.toneRain, styles.toneSun];
const CAUSE_ICONS = [
  <svg key="soil" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 3v3M12 18v3M3 12h3M18 12h3" /></svg>,
  <svg key="rain" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M7 16a4 4 0 1 1 1-7.9A5 5 0 0 1 18 9a3.5 3.5 0 0 1-1 7z" /><path d="M9 19l-1 2M13 19l-1 2M17 19l-1 2" /></svg>,
  <svg key="sun" width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2" /></svg>,
];

/** Design A: verdict first, three cause tiles, the weather/record card, the rest folded into one-line rows. */
function SymptomResult({ result, farmId, record }: { result: Assessment; farmId: string; record: ReactNode }) {
  const steps = result.steps;
  const judged = result.judgment.status === "suspected" ? result.judgment : null;
  const others = result.candidates.filter((candidate) => candidate.id !== judged?.id);
  return <>
    {judged ? <section className={styles.verdict}>
      <span className={styles.verdictChip}>규칙 판정 · 확진 아님</span>
      <b className={styles.verdictTitle}>{judged.title}</b>
      <p className={styles.meta}>확인한 단서: {judged.basis.join(", ")}</p>
    </section> : <section className={styles.unknown}>
      <span className={styles.label}>병명 판정 보류</span>
      {result.judgment.status === "held" ? result.judgment.reason : ""}
    </section>}
    {judged?.cause && <section className={styles.causeCard}>
      <b>왜 생겼을까요?</b>
      <div className={styles.tiles}>{judged.cause.steps.map((step, index) =>
        <div key={index} className={`${styles.tile} ${CAUSE_TONES[index % 3]}`}>
          {CAUSE_ICONS[index % 3]}<b>{step.title}</b><span>{step.short}</span>
        </div>)}</div>
      <details><summary className={styles.meta}>공식 원문 요약 보기 ›</summary>
        <ol className={styles.causeSteps}>{judged.cause.steps.map((step, index) => <li key={index}>
          <b>{step.title}</b><span>{step.text}</span>
          {step.sources.map((source) => <blockquote key={source.locator}>{source.text}<br /><small>{source.locator}</small></blockquote>)}
        </li>)}</ol>
      </details>
    </section>}
    {record}
    <section className={styles.rows}>
      <details><summary><b>관리 방법 {steps.length ? `${steps.length}가지` : ""}</b><span className={styles.meta}>{steps.slice(0, 2).map((step) => step.text.replace(/^-\s*/, "").slice(0, 12)).join(" · ")} ›</span></summary>
        {steps.length ? <ul className={styles.plain}>{steps.map((step, index) => <li key={index}>
          <b>{step.candidate}</b> · {step.kind === "reviewed_action" ? "검토된 일반 관리" : step.locator}
          <blockquote>{step.text}</blockquote>
          {step.url && <a href={step.url} target="_blank" rel="noreferrer">출처 열기</a>}
        </li>)}</ul> : <p className={styles.meta}>적재된 관리 방법 원문이 없어요.</p>}
      </details>
      {judged && <details><summary><b>등록 약제</b><span className={styles.meta}>{judged.label} 계통별 보기 ›</span></summary>
        <PesticideRegistry farmId={farmId} disease={judged.label} grouped defaultOpen />
        <a className={styles.lookup} href={result.pesticide_lookup_url} target="_blank" rel="noreferrer">농약안전정보시스템에서 최신 정보 확인</a>
      </details>}
      {others.length > 0 && <details><summary><b>함께 볼 가능성</b><span className={styles.meta}>{others.map((c) => c.label).join(", ")} ›</span></summary>
        {result.gate_text && <p className={styles.meta}>판단 보류: {result.gate_text}</p>}
        {result.question && <p className={styles.meta}>구분 질문: <b>{result.question.label}</b></p>}
        {others.slice(0, 2).map((candidate) => <PesticideRegistry key={candidate.id} farmId={farmId} disease={candidate.label} grouped />)}
      </details>}
      {(result.conditions.length > 0 || result.weather.events.length > 0) && <details><summary><b>관련 조건 · 예보</b><span className={styles.meta}>원문과 비 예보 ›</span></summary>
        <ul className={styles.plain}>{result.conditions.map((item, index) =>
          <li key={index}><b>{item.candidate}</b> · {item.condition}<blockquote>{item.text}</blockquote></li>)}</ul>
        {result.weather.events.length > 0 && <ul className={styles.plain}>{result.weather.events.slice(0, 3).map((event) =>
          <li key={event.start_at}>비 예보 {time(event.start_at)} ~ {time(event.end_at)}</li>)}</ul>}
        <p className={styles.meta}>{result.weather.note}</p>
      </details>}
    </section>
    <p className={styles.caution}>{result.notice}</p>
  </>;
}

/** The weather/record card of design A: record (and opt in to similar-weather alerts) in one tap. */
function RecordCard({ result, canWrite, busy, alertsOn, farmId, onSave, onAlerts }: {
  result: Assessment; canWrite: boolean; busy: boolean; alertsOn: boolean; farmId: string;
  onSave: (alertsToo: boolean) => void; onAlerts: () => void;
}) {
  void farmId;
  const saved = result.saved;
  if (!canWrite) return <section className={styles.recordCard}>
    <b>오늘 날씨도 함께 기록해요</b>
    <p className={styles.meta}>공용 예시 밭에는 기록하지 않아요. My Farm에서 내 밭을 만들면 기록하고 알림을 받을 수 있어요.</p>
  </section>;
  if (!saved) return <section className={styles.recordCard}>
    <b>이 내용을 기록할까요?</b>
    <p className={styles.meta}>기록하면 오늘부터 3일 기상청 예보(비·기온·습도)를 함께 남기고, 비슷한 날씨가 다시 오면 알려 드려요.</p>
    <button type="button" disabled={busy} onClick={() => onSave(true)}>기록하고, 비슷한 날씨 오면 알림 받기</button>
    <button type="button" className={styles.secondary} disabled={busy} onClick={() => onSave(false)}>기록만 하기</button>
  </section>;
  const pattern = saved.pattern;
  return <section className={styles.recordCard}>
    <div className={styles.recordHead}><b>기록했어요</b>{saved.record_id && <Link href="/record">Record에서 보기</Link>}</div>
    {pattern ? <>
      <span className={styles.meta}>오늘 날씨 · 기상청 예보 3일</span>
      <div className={styles.stats}>
        <div><span>비</span><b>{pattern.rain_hours}<small>시간</small></b></div>
        <div><span>평균 기온</span><b>{pattern.mean_temp}<small>℃</small></b></div>
        <div><span>평균 습도</span><b>{pattern.mean_humidity}<small>%</small></b></div>
      </div>
      {alertsOn ? <p className={styles.meta}>비슷한 날씨가 예보되면 알림함으로 알려 드려요. My Farm → 알림에서 끌 수 있어요.</p>
        : <button type="button" className={styles.secondary} onClick={onAlerts}>비슷한 날씨 오면 알림 받기</button>}
    </> : saved.has_location ? <p className={styles.meta}>예보를 불러오지 못해 날씨는 함께 남기지 못했어요.</p>
      : <p className={styles.meta}>밭 위치를 저장하면 다음부터 그날 날씨도 함께 남기고 알려 드려요. <Link href="/farm?panel=info">밭 위치 저장하기</Link></p>}
    <p className={styles.caution}>내 기록 기반 비교예요. 공식 예측이 아니에요.</p>
  </section>;
}
