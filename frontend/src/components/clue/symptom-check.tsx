"use client";

import Link from "next/link";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { CasePhotoUpload } from "@/components/case-photo-upload";
import { PesticideRegistry } from "@/components/clue/pesticide-registry";
import { api } from "@/lib/api";
import { PHOTO_UPLOAD_ENABLED } from "@/lib/features";
import { type Assessment, type Compare, type SignState, STATE_LABEL, type SuggestResponse, obsParam, withGwa } from "@/lib/symptoms";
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
  // When the result appears, scroll the chat so its top (the verdict) is in view, not its end.
  const resultRef = useRef<HTMLDivElement>(null);
  const shownId = result ? `${result.judgment.status}-${result.saved?.case_id ?? ""}` : "";
  useEffect(() => {
    const el = resultRef.current;
    const list = el?.closest<HTMLElement>('[aria-live="polite"]');
    if (!el || !list || !shownId || shownId.endsWith("-") === false) return;
    list.scrollTo({ top: list.scrollTop + el.getBoundingClientRect().top - list.getBoundingClientRect().top - 8, behavior: "smooth" });
  }, [shownId]);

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
    {data.photo && <div className={styles.cond}>
      <span className={styles.label}>AI가 사진에서 본 것 · 확인 필요</span>
      <div>{data.photo.seen || "설명 없음"}</div>
      {data.photo.quality === "clear" && <p className={styles.meta}>아래 단서는 사진을 보고 고른 후보예요. 실제와 맞는지 하나씩 확인해 주세요.</p>}
    </div>}
    {data.note ? <div className={styles.unknown}>{data.note}</div> : null}
    {result ? <details className={styles.fold}>
      <summary><span>확인한 단서 {seen}개</span><span className={styles.meta}>고치기 ›</span></summary>
      {signList}
    </details> : <>
      <p className={styles.meta}>보이는 특징을 골라 두었어요. 실제로 본 것과 맞게 고쳐 주세요.</p>
      {signList}
      <button type="button" disabled={busy} onClick={() => void run(false)}>결과 보기</button>
    </>}
    {error && <p className={styles.unknown} role="alert">{error}</p>}
    <div ref={resultRef} />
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
  // A suspected group (e.g. 바이러스병) covers its member diseases: their care steps and registry tables.
  const covered = judged?.members?.length ? judged.members : judged ? [judged.label] : [];
  const others = result.candidates.filter((candidate) => !covered.includes(candidate.label));
  return <>
    {judged ? <section className={styles.verdict}>
      <span className={styles.verdictChip}>규칙 판정 · 확진 아님</span>
      <b className={styles.verdictTitle}>{judged.title}</b>
      <p className={styles.meta}>확인한 단서: {judged.basis.join(", ")}</p>
      {judged.kind === "group" && <p className={styles.meta}>{judged.note} 포함: {covered.join(", ")}</p>}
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
    {judged && <CareCard steps={steps.filter((step) => covered.includes(step.candidate))} />}
    <section className={styles.rows}>
      {judged && <details open><summary><b>등록 약제</b><span className={styles.meta}>많이 등록된 계통 5개 ›</span></summary>
        {covered.map((disease, index) => <div key={disease}>
          {covered.length > 1 && <p className={styles.meta}><b>{disease}</b></p>}
          <PesticideRegistry farmId={farmId} disease={disease} grouped defaultOpen={index === 0} />
        </div>)}
      </details>}
      {others.length > 0 && <details><summary><b>{judged ? `${withGwa(others[0].label)} 어떻게 달라요?` : "함께 볼 가능성"}</b>
        <span className={styles.meta}>{judged ? "관리 방법과 모습" : others.map((c) => c.label).join(", ")} ›</span></summary>
        {others.slice(0, 2).map((candidate) => <div key={candidate.id} className={styles.otherCare}>
          {steps.some((step) => step.candidate === candidate.label) && <CareCard title={`${candidate.label}이라면 이렇게 관리해요`}
            steps={steps.filter((step) => step.candidate === candidate.label)} />}
          <FeatureCard side={result.compare?.candidates.find((side) => side.label === candidate.label)} />
        </div>)}
        {result.gate_text && <p className={styles.meta}>판단 보류: {result.gate_text}</p>}
        {result.question && <p className={styles.meta}>헷갈리면 확인해요: <b>{result.question.label}</b></p>}
      </details>}
      {!judged && steps.length > 0 && <details><summary><b>관리 방법</b><span className={styles.meta}>{steps.length}가지 ›</span></summary>
        <CareCard steps={steps} />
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

type Step = Assessment["steps"][number];

// A picture for each kind of care, chosen from words in the reviewed or official text.
const CARE_ICONS: [RegExp, string, ReactNode][] = [
  [/종자|씨|묘/, "seed", <><path d="M12 20v-7" /><path d="M12 13c-4 0-6-2-6-6 4 0 6 2 6 6zM12 11c0-4 2-6 6-6 0 4-2 6-6 6z" /></>],
  [/품종/, "shield", <><path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z" /><path d="M9 12l2 2 4-4" /></>],
  [/소독/, "drop", <><path d="M12 3c3 4 6 7 6 11a6 6 0 0 1-12 0c0-4 3-7 6-11z" /></>],
  [/돌려|이어/, "rotate", <><path d="M4 12a8 8 0 0 1 14-5l2 2M20 12a8 8 0 0 1-14 5l-2-2" /><path d="M20 4v5h-5M4 20v-5h5" /></>],
  [/배수|물 빠|습/, "water", <><path d="M3 15c3 0 3-2 6-2s3 2 6 2 3-2 6-2" /><path d="M3 19c3 0 3-2 6-2s3 2 6 2 3-2 6-2" /><path d="M12 3v7M9 7l3 3 3-3" /></>],
  [/제거|뽑|치우/, "remove", <><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" /></>],
  [/약제|살포|관주/, "spray", <><rect x="7" y="10" width="9" height="11" rx="2" /><path d="M9 10V7h5v3M14 7h4l1 2" /></>],
];
const careIcon = (text: string) => {
  const found = CARE_ICONS.find(([pattern]) => pattern.test(text)) ?? [null, "leaf", <path key="l" d="M5 19C5 9 11 5 19 5c0 8-4 14-14 14zM5 19l7-7" />];
  return <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{found[2]}</svg>;
};
const firstSentence = (text: string) => {
  const plain = text.replace(/^[-·\s]+/, "").trim();
  const cut = plain.split(/(?<=[.다요])\s/)[0];
  return cut.length > 46 ? `${cut.slice(0, 44)}…` : cut;
};

/** Care steps as picture cards; the reviewed or official wording and its source fold below. */
function CareCard({ steps, title = "이렇게 관리해요" }: { steps: Step[]; title?: string }) {
  if (!steps.length) return null;
  return <section className={styles.careCard}>
    <b>{title}</b>
    <ol className={styles.careList}>{steps.slice(0, 6).map((step, index) => <li key={index}>
      <span className={styles.careIcon}>{careIcon(step.text)}</span>
      <span>{firstSentence(step.text)}</span>
    </li>)}</ol>
    <details><summary className={styles.meta}>원문과 출처 보기 ›</summary>
      <ul className={styles.plain}>{steps.map((step, index) => <li key={index}>
        <small>{step.kind === "reviewed_action" ? "검토된 일반 관리" : step.locator}</small>
        <blockquote>{step.text}</blockquote>
        {step.url && <a href={step.url} target="_blank" rel="noreferrer">출처 열기</a>}
      </li>)}</ul>
    </details>
  </section>;
}

// Small pictures for where a sign shows and what it looks like (chosen from the reviewed wording).
const SIGN_ICONS: [RegExp, ReactNode][] = [
  [/포자/, <><circle cx="8" cy="9" r="1.6" /><circle cx="13" cy="7" r="1.6" /><circle cx="16" cy="12" r="1.6" /><circle cx="10" cy="14" r="1.6" /><circle cx="14" cy="17" r="1.6" /></>],
  [/시들/, <><path d="M12 21v-8q0-4-5-6" /><path d="M12 13q0-4 5-5" /><path d="M7 7q-2 3-1 6M17 8q2 3 1 6" /></>],
  [/줄기|지제|뿌리/, <><path d="M12 3v18" strokeWidth="3" /><path d="M8 21h8" /><path d="M10.5 15h3" stroke="#8a5a2b" strokeWidth="3" /></>],
  [/겹무늬/, <><circle cx="12" cy="12" r="8" /><circle cx="12" cy="12" r="5" /><circle cx="12" cy="12" r="2" /></>],
  [/과실|열매|반점/, <><path d="M12 6c4-1 7 3 6 8-1 5-5 7-7 7s-5-3-5-8c0-4 2-6 6-7z" /><circle cx="11" cy="13" r="2" /><path d="M12 6q1-3 3-3" /></>],
];
const signIcon = (text: string) => {
  const art = SIGN_ICONS.find(([pattern]) => pattern.test(text))?.[1] ?? <circle cx="12" cy="12" r="5" />;
  return <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{art}</svg>;
};

/** One disease's look, from reviewed relations: where it shows, its signs (✓ = I said 있음), when. */
function FeatureCard({ side }: { side?: Compare["candidates"][number] }) {
  if (!side) return null;
  return <section className={styles.featureCard}>
    <b>{side.label}은 이런 모습이에요</b>
    {side.parts.length > 0 && <p className={styles.meta}>주로 생기는 곳: <span className={styles.partChip}>{side.parts.join(", ")}</span></p>}
    <ul className={styles.signCards}>{side.signs.map((sign) => <li key={sign.label} className={sign.seen ? styles.seen : undefined}>
      <span className={styles.careIcon}>{signIcon(sign.label)}</span><span>{sign.label}{sign.seen ? " · 내가 본 모습" : ""}</span>
    </li>)}</ul>
    {side.conditions.length > 0 && <p className={styles.meta}>잘 생기는 때: {side.conditions.join(", ")}</p>}
    <p className={styles.meta}>검토된 관계표 기준이에요. 헷갈리면 농업기술센터에 확인하세요.</p>
  </section>;
}
