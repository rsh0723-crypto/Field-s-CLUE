"use client";

import Link from "next/link";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { CasePhotoUpload } from "@/components/case-photo-upload";
import { PesticideRegistry } from "@/components/clue/pesticide-registry";
import { api } from "@/lib/api";
import { PHOTO_UPLOAD_ENABLED } from "@/lib/features";
import { type Assessment, type Cause, type Compare, type SaveChoice, type Sign, type SignState, STATE_LABEL, type SuggestResponse, type ToView, type Vectors, filterSigns, obsParam, splitSigns, viewDiseases, viewFit, withGwa } from "@/lib/symptoms";
import styles from "./clue-chat.module.css";

const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "numeric" });

/**
 * Clue analysis (0006): suggested signs (person confirms each) → rule result from reviewed relations
 * (one more sign to check while several diseases fit) → cause, care, registry → the person's choice:
 * record, similar-weather alerts, both, or nothing. Never names a confirmed disease.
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
  // One id for this card's save, so a retry after a lost response does not save twice.
  const [requestId] = useState(() => crypto.randomUUID());
  const [alertsOn, setAlertsOn] = useState(false);
  const [asked, setAsked] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [declined, setDeclined] = useState(false);
  const sending = useRef(false);
  const suggested = new Set(data.suggestions.map((item) => item.clue_id));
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

  const assessNow = async (next: Record<string, SignState>, nextAsked: string[]) => {
    setBusy(true); setError("");
    try {
      const params = new URLSearchParams({ obs: obsParam(next) });
      if (nextAsked.length) params.set("asked", nextAsked.join(","));
      setResult(await api<Assessment>(`/farms/${farmId}/symptoms/assess?${params}`));
    } catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  };

  const saveWith = async (choice: SaveChoice) => {
    if (sending.current) return;  // a second tap while the first save is on its way
    sending.current = true;
    setBusy(true); setError("");
    try {
      const observations = Object.entries(states).filter(([, state]) => state !== "unknown")
        .map(([clue_id, state]) => ({ clue_id, state }));
      const next = await api<Assessment>(`/farms/${farmId}/symptoms`, { method: "POST",
        body: JSON.stringify({ text, observations, ...choice, request_id: requestId }) });
      setResult(next);
      setAlertsOn(Boolean(next.saved?.alerts_on));
    } catch (failure) { setError((failure as Error).message); }
    finally { sending.current = false; setBusy(false); }
  };

  // The narrowing question's answer is one more confirmed sign (or 모름, which moves it on).
  const answerSign = (id: string, state: SignState) => {
    const next = state === "unknown" ? states : { ...states, [id]: state };
    const nextAsked = state === "unknown" ? [...asked, id] : asked;
    setStates(next); setAsked(nextAsked);
    void assessNow(next, nextAsked);
  };

  const signItem = (sign: Sign) => <li key={sign.id}>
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
  </li>;
  // With every pepper disease reviewed there are many signs: the suggested ones first, the rest
  // folded with a word filter, so the person never has to scroll through all of them.
  const { first, rest } = splitSigns(data.signs, states, suggested);
  const shownRest = filterSigns(rest, query);
  const signList = <>
    {first.length > 0 ? <ul className={styles.signs}>{first.map(signItem)}</ul>
      : <p className={styles.unknown}>말씀하신 내용에서 단서를 찾지 못했어요. 아래에서 직접 고르거나, 어디에 어떤 모습인지 다시 적어 주세요.</p>}
    {rest.length > 0 && <details open={first.length === 0}>
      <summary className={styles.meta}>다른 단서 직접 고르기 ({rest.length}개) ›</summary>
      <label className="visually-hidden" htmlFor={`sign-filter-${requestId}`}>단서 찾기</label>
      <input id={`sign-filter-${requestId}`} value={query} placeholder="예: 잎, 흰 가루, 시듦"
        onChange={(event) => setQuery(event.target.value)} />
      <ul className={styles.signs}>{shownRest.slice(0, 30).map(signItem)}</ul>
      {shownRest.length > 30 && <p className={styles.meta}>{shownRest.length - 30}개 더 있어요. 낱말로 좁혀 보세요.</p>}
      {shownRest.length === 0 && <p className={styles.meta}>맞는 단서가 없어요.</p>}
    </details>}
  </>;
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
      <button type="button" disabled={busy} onClick={() => void assessNow(states, asked)}>이대로 분석하기</button>
    </>}
    {error && <p className={styles.unknown} role="alert">{error}</p>}
    <div ref={resultRef} />
    {result && <SymptomResult result={result} farmId={farmId}
      narrow={result.next_sign && !result.saved ? <section className={styles.recordCard}>
        <b>하나만 더 볼게요</b>
        <p>{result.next_sign.question}</p>
        <div className={styles.options}>
          <button type="button" className={styles.option} disabled={busy} onClick={() => answerSign(result.next_sign!.id, "support")}>있어요</button>
          <button type="button" className={styles.option} disabled={busy} onClick={() => answerSign(result.next_sign!.id, "counter")}>없어요</button>
          <button type="button" className={styles.option} disabled={busy} onClick={() => answerSign(result.next_sign!.id, "unknown")}>모르겠어요</button>
        </div>
        <p className={styles.meta}>검토된 단서 중 남은 병을 가장 잘 나누는 것을 규칙이 골랐어요.</p>
      </section> : null}
      record={<RecordCard result={result} canWrite={canWrite} busy={busy} alertsOn={alertsOn}
        declined={declined} onDecline={setDeclined}
        onChoose={(choice) => void saveWith(choice)} onAlerts={async () => setAlertsOn(await turnOnAlerts(farmId))} />} />}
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
function SymptomResult({ result, farmId, narrow, record }: { result: Assessment; farmId: string; narrow: ReactNode; record: ReactNode }) {
  const steps = result.steps;
  const judged = result.judgment.status === "suspected" ? result.judgment : null;
  // A suspected group (e.g. 바이러스병) covers its member diseases: their care steps and registry tables.
  const covered = judged?.members?.length ? judged.members : judged ? [judged.label] : [];
  // Judged: symptom look-alikes from the knowledge graph (shared signs, then the same part).
  // Held: the diseases that fit every sign the person saw. Never just the first disease by id.
  const similar = result.lookalikes ?? [];
  const others = judged ? similar : (result.possible ?? []).map((c) => ({ ...c, shared_signs: [] as string[], shared_parts: [] as string[], group: null, similar_looks: [] as string[] }));
  const why = (item: (typeof others)[number]) => [
    "noted" in item && item.noted ? `원문에 '비슷하다'고 적힘(${item.noted.part ?? ""} · ${item.noted.sign ?? ""})` : "",
    item.group ? `${item.group} 묶음` : "",
    item.shared_signs.length ? `같은 단서: ${item.shared_signs.join(", ")}` : item.shared_parts.length ? `같은 부위(${item.shared_parts.join(", ")})` : "",
    !item.shared_signs.length && item.similar_looks?.length ? `비슷한 모습: ${item.similar_looks.join("·")}` : "",
  ].filter(Boolean).join(" · ");
  // Held across several diseases: each one to look at, picked by the person (never a judgment).
  const views = judged ? [] : result.to_view ?? [];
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
    {narrow}
    {judged?.cause && <CauseCard cause={judged.cause} />}
    {views.length > 0 && <ViewPicker views={views} farmId={farmId} />}
    {record}
    {judged && <CareCard steps={steps.filter((step) => covered.includes(step.candidate))} />}
    <section className={styles.rows}>
      {judged && <Registry farmId={farmId} diseases={covered} vectors={result.vectors ?? []} />}
      {others.length > 0 && !views.length && <details><summary><b>{judged ? (others.length === 1 ? `${withGwa(others[0].label)} 어떻게 달라요?` : "비슷한 병과 어떻게 달라요?") : "함께 볼 가능성"}</b>
        <span className={styles.meta}>{others.map((c) => c.label).join(", ")} ›</span></summary>
        {judged && <p className={styles.meta}>증상이 겹치는 병이에요(검토된 관계의 같은 단서·같은 부위 기준).</p>}
        {others.slice(0, 3).map((candidate) => <div key={candidate.id} className={styles.otherCare}>
          {why(candidate) && <p className={styles.meta}><b>{candidate.label}</b> · {why(candidate)}</p>}
          {"noted" in candidate && candidate.noted && <>
            <blockquote>{candidate.noted.similar.quote}<br /><small>{candidate.noted.similar.topic} · {candidate.noted.similar.passage_id}</small></blockquote>
            {candidate.noted.difference && <p className={styles.meta}>다른 점(원문): {candidate.noted.difference.quote}</p>}
          </>}
          {steps.some((step) => step.candidate === candidate.label) && <CareCard title={`${candidate.label}이라면 이렇게 관리해요`}
            steps={steps.filter((step) => step.candidate === candidate.label)} />}
          <FeatureCard side={result.compare?.candidates.find((side) => side.label === candidate.label)} />
        </div>)}
        {result.gate_text && <p className={styles.meta}>판단 보류: {result.gate_text}</p>}
        {result.question && <p className={styles.meta}>헷갈리면 확인해요: <b>{result.question.label}</b></p>}
      </details>}
      {!judged && !views.length && steps.length > 0 && <details><summary><b>관리 방법</b><span className={styles.meta}>{steps.length}가지 ›</span></summary>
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

/** Why the disease came: plain tiles, with the official passages folded underneath. */
function CauseCard({ cause }: { cause: Cause }) {
  return <section className={styles.causeCard}>
    <b>왜 생겼을까요?</b>
    <div className={styles.tiles}>{cause.steps.map((step, index) =>
      <div key={index} className={`${styles.tile} ${CAUSE_TONES[index % 3]}`}>
        {CAUSE_ICONS[index % 3]}<b>{step.title}</b><span>{step.short}</span>
      </div>)}</div>
    <details><summary className={styles.meta}>공식 원문 요약 보기 ›</summary>
      <ol className={styles.causeSteps}>{cause.steps.map((step, index) => <li key={index}>
        <b>{step.title}</b><span>{step.text}</span>
        {step.sources.map((source) => <blockquote key={source.locator}>{source.text}<br /><small>{source.locator}</small></blockquote>)}
      </li>)}</ol>
    </details>
  </section>;
}

/** Official registry tables for each disease, then for the insects its text says carry it. */
function Registry({ farmId, diseases, vectors, note }: { farmId: string; diseases: string[]; vectors: Vectors; note?: string }) {
  return <details open><summary><b>등록 약제</b><span className={styles.meta}>많이 등록된 계통 5개 ›</span></summary>
    {note && <p className={styles.meta}>{note}</p>}
    {diseases.map((disease, index) => <div key={disease}>
      {diseases.length > 1 && <p className={styles.meta}><b>{disease}</b></p>}
      <PesticideRegistry farmId={farmId} disease={disease} grouped defaultOpen={index === 0} />
    </div>)}
    {vectors.map((item) => <div key={item.vector} className={styles.otherCare}>
      <p className={styles.meta}><b>바이러스를 옮기는 {item.vector}</b> · {item.diseases.join(", ")} 원문이 방제하라고 적은 해충이에요.</p>
      {item.sources.slice(0, 1).map((source) => <blockquote key={source.passage_id}>{source.quote.replace(/^[\s\-○·]+/, "")}<br /><small>{source.disease} · {source.passage_id}</small></blockquote>)}
      <PesticideRegistry farmId={farmId} disease={item.vector} grouped />
    </div>)}
  </details>;
}

/**
 * Held across several diseases: the person picks one to look at and sees the same parts as a suspected
 * disease (cause, care, registry). The label says '살펴볼 후보', never '의심' (0004).
 */
function ViewPicker({ views, farmId }: { views: ToView[]; farmId: string }) {
  const [picked, setPicked] = useState<string | null>(null);
  const view = views.find((item) => item.id === picked) ?? null;
  return <>
    <section className={styles.viewPick}>
      <b>살펴볼 후보</b>
      <p className={styles.meta}>단서가 여러 병에 맞아 한 병으로 정하지 않았어요. 눌러서 하나씩 살펴보세요.</p>
      <div className={styles.viewChips} role="group" aria-label="살펴볼 후보">
        {views.map((item) => <button type="button" key={item.id} aria-pressed={picked === item.id}
          onClick={() => setPicked(picked === item.id ? null : item.id)}>
          <b>{item.label}</b><small>{viewFit(item)}</small>
        </button>)}
      </div>
    </section>
    {view && <>
      <section className={styles.viewHead}>
        <span className={styles.viewChip}>살펴볼 후보 · 판정 보류</span>
        <b className={styles.verdictTitle}>{view.title}</b>
        {view.matched.length > 0 && <p className={styles.meta}>맞는 단서: {view.matched.join(", ")}</p>}
        {view.unmatched.length > 0 && <p className={styles.meta}>이 병의 검토된 단서에 없는 것: {view.unmatched.join(", ")}</p>}
        {view.kind === "group" && <p className={styles.meta}>포함: {view.members.join(", ")}</p>}
        <p className={styles.meta}>{view.note}</p>
      </section>
      {view.cause && <CauseCard cause={view.cause} />}
      <CareCard title={`${view.label}이라면 이렇게 관리해요`} steps={view.steps} />
      <section className={styles.rows}>
        <Registry farmId={farmId} diseases={viewDiseases(view)} vectors={view.vectors}
          note="이 후보로 판정한 것이 아니에요. 사용 전 제품 라벨과 등록 정보를 꼭 확인하세요." />
      </section>
    </>}
  </>;
}

/** The last step of a Clue analysis: the person chooses to record, get similar-weather alerts, both, or neither. */
function RecordCard({ result, canWrite, busy, alertsOn, declined, onDecline, onChoose, onAlerts }: {
  result: Assessment; canWrite: boolean; busy: boolean; alertsOn: boolean; declined: boolean;
  onDecline: (value: boolean) => void; onChoose: (choice: SaveChoice) => void; onAlerts: () => void;
}) {
  const saved = result.saved;
  const located = result.has_location !== false;
  if (!canWrite) return <section className={styles.recordCard}>
    <b>이 내용을 기록하거나 알림을 받으려면</b>
    <p className={styles.meta}>공용 예시 밭에는 기록하지 않아요. My Farm에서 내 밭을 만들면 기록하고 알림을 받을 수 있어요.</p>
  </section>;
  if (!saved && declined) return <section className={styles.recordCard}>
    <b>저장하지 않았어요</b>
    <button type="button" className={styles.secondary} onClick={() => onDecline(false)}>다시 고르기</button>
  </section>;
  if (!saved) return <section className={styles.recordCard}>
    <b>이 내용을 어떻게 할까요?</b>
    <p className={styles.meta}>기록하면 Record에 남아요. 알림을 받으면 오늘부터 3일 기상청 예보(비·기온·습도)를 함께 저장하고, 비슷한 날씨가 다시 예보되면 알림함으로 알려 드려요(내년에도).</p>
    {!located && <p className={styles.meta}>알림은 밭 위치가 있어야 받을 수 있어요. <Link href="/farm?panel=info">밭 위치 저장하기</Link></p>}
    <div className={styles.options}>
      <button type="button" disabled={busy || !located} onClick={() => onChoose({ keep_record: true, alerts: true })}>기록하고 알림도 받기</button>
      <button type="button" className={styles.secondary} disabled={busy} onClick={() => onChoose({ keep_record: true, alerts: false })}>기록만 하기</button>
      <button type="button" className={styles.secondary} disabled={busy || !located} onClick={() => onChoose({ keep_record: false, alerts: true })}>알림만 받기</button>
      <button type="button" className={styles.secondary} disabled={busy} onClick={() => onDecline(true)}>괜찮아요</button>
    </div>
  </section>;
  const pattern = saved.pattern;
  return <section className={styles.recordCard}>
    <div className={styles.recordHead}>
      <b>{saved.record_id ? (alertsOn ? "기록하고 알림을 켰어요" : "기록했어요") : "알림을 켰어요"}</b>
      {saved.record_id && <Link href="/record">Record에서 보기</Link>}
    </div>
    {!saved.record_id && <p className={styles.meta}>날씨를 비교하려고 이 증상과 그날 예보는 사례로 저장했어요. Record에는 남기지 않았어요.</p>}
    {pattern ? <>
      <span className={styles.meta}>오늘 날씨 · 기상청 예보 3일</span>
      <div className={styles.stats}>
        <div><span>비</span><b>{pattern.rain_hours}<small>시간</small></b></div>
        <div><span>평균 기온</span><b>{pattern.mean_temp}<small>℃</small></b></div>
        <div><span>평균 습도</span><b>{pattern.mean_humidity}<small>%</small></b></div>
      </div>
      {alertsOn ? <p className={styles.meta}>비슷한 날씨가 예보되면 알림함으로 알려 드려요. My Farm → 알림에서 끌 수 있어요.</p>
        : <button type="button" className={styles.secondary} onClick={onAlerts}>비슷한 날씨 오면 알림 받기</button>}
    </> : saved.has_location ? <p className={styles.meta}>예보를 불러오지 못해 날씨는 함께 남기지 못했어요. 이 기록은 날씨 비교 알림에 쓰이지 않아요.</p>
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
