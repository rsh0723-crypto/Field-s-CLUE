"use client";

import { Mark, MarkLegend } from "@/components/record/record-icons";
import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useFarms } from "@/components/app/farm-context";
import { api } from "@/lib/api";
import { useCanWrite } from "@/components/demo-access";

type Status = "pending" | "done" | "later" | "unsure";
type Task = {
  id: string; code: string; title: string; status: Status; version: number;
  evidence: { source: string; field: string; sick_key: string; text: string;
    source_mode?: string; imported_at_kst?: string; collected_at_kst?: string };
  forecast_evidence: { time_kst: string; precipitation_type: string; precipitation_raw: string }[];
};
type Checklist = {
  id: string; remaining: number; generated_at: string; items: Task[];
  forecast: { issued_at_kst: string; nx: number; ny: number; expired: boolean; superseded: boolean;
    selected_points: number; rain_points: number; first_point_kst: string; last_point_kst: string; source?: string; collected_at_kst?: string };
};
type Change = { status: Status; version: number; changed_at: string; source: string };
const statuses: Record<Status, string> = { done: "했어요", later: "나중에", unsure: "모르겠어요", pending: "미확인" };
const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });

async function readJSON(value: FormDataEntryValue | null, required: boolean) {
  if (!(value instanceof File) || value.size === 0) {
    if (required) throw new Error("필수 JSON 파일 두 개를 선택해 주세요.");
    return null;
  }
  if (value.size > 2 * 1024 * 1024) throw new Error("각 파일은 2MB 이하여야 해요.");
  try { return JSON.parse((await value.text()).replace(/^\uFEFF/, "")); }
  catch { throw new Error("JSON 파일 형식을 확인해 주세요. CSV나 API 키 파일은 선택하지 마세요."); }
}

export function FarmChecklist({ farmId, farmName }: { farmId: string; farmName: string }) {
  const canWrite = useCanWrite();
  const farm = useFarms().farms.find((item) => item.id === farmId);
  const [doc, setDoc] = useState<Checklist | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [history, setHistory] = useState<Record<string, Change[]>>({});
  const generation = useRef(0);
  const base = `/farms/${farmId}/checklists`;

  const load = useCallback(async () => {
    const request = ++generation.current;
    setLoading(true); setError("");
    try {
      const next = await api<Checklist | null>(`${base}/latest`);
      if (request === generation.current) { setDoc(next); setHistory({}); }
    } catch (e) { if (request === generation.current) setError((e as Error).message); }
    finally { if (request === generation.current) setLoading(false); }
  }, [base]);
  useEffect(() => {
    let active = true;
    api<Checklist | null>(`${base}/latest`).then(
      (next) => { if (active) setDoc(next); },
      (e: Error) => { if (active) setError(e.message); },
    ).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [base]);

  async function importSources(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      const ncpms = await readJSON(values.get("ncpms"), true);
      const forecast = await readJSON(values.get("forecast"), true);
      const legacy_responses = await readJSON(values.get("responses"), false);
      const body = JSON.stringify({ ncpms, forecast, legacy_responses, confirmed_mapping: values.get("confirmed") === "on" });
      if (new Blob([body]).size > 3 * 1024 * 1024) throw new Error("선택한 파일의 합계는 3MB 이하여야 해요.");
      await api<Checklist>(`${base}/import`, { method: "POST", body });
      await load();
      form.reset();
      setMessage("자료를 가져왔어요. 가장 최근 발표의 점검표를 표시합니다. 기존 응답은 유지했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function refreshForecast() {
    if (!doc) return;
    setBusy(true); setError(""); setMessage("기상청 예보를 가져오는 중이에요. 잠시 기다려 주세요.");
    try {
      const next = await api<Checklist & { refresh_result: string }>(`${base}/refresh`, {
        method: "POST", body: JSON.stringify({ batch_id: doc.id }),
        signal: AbortSignal.timeout(45000),
      });
      setDoc(next); setHistory({});
      setMessage(next.refresh_result === "already_current"
        ? "현재 조회 가능한 발표의 점검표가 이미 있어요. 응답은 그대로 유지했어요."
        : "새 예보로 점검표를 갱신했어요. 기본 점검 응답은 유지했어요.");
    } catch (e) {
      setMessage("");
      setError((e as Error).name === "TimeoutError"
        ? "요청 시간이 초과됐어요. 점검표 새로고침으로 결과를 먼저 확인해 주세요."
        : (e as Error).message);
    } finally { setBusy(false); }
  }

  async function respond(task: Task, status: Status) {
    setBusy(true); setError(""); setMessage("");
    try {
      await api(`${base}/tasks/${task.id}/status`, { method: "PATCH", body: JSON.stringify({ status, version: task.version }) });
      await load(); setMessage("점검 응답을 저장했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function showHistory(task: Task) {
    setBusy(true); setError("");
    try {
      const entries = await api<Change[]>(`${base}/tasks/${task.id}/history`);
      setHistory((old) => ({ ...old, [task.id]: entries }));
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <section className="checklist" aria-labelledby="checklist-title">
    <h3 id="checklist-title">{farmName} · 근거가 있는 점검함</h3>
    <p className="hint">기상 기반 자체 점검 · 공식 예측 아님. 병 진단이나 농약 처방을 제공하지 않아요.</p>
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
    <div className="status-buttons">
      <button type="button" disabled={busy || loading} onClick={() => void load()}>점검표 새로고침</button>
      {canWrite && <button type="button" disabled={busy || loading || !doc} onClick={() => void refreshForecast()}>최신 예보로 갱신</button>}
    </div>
    <p className="hint">{canWrite ? "처음 연결한 지역의 새 예보로 점검을 갱신해요. 처음 사용할 때는 아래에서 저장 자료를 한 번 가져와 주세요." : "저장된 점검표와 응답을 조회해요. 각 항목의 ‘점검 근거 보기’를 열어 원문을 확인하세요."}</p>
    {loading ? <p>점검표를 불러오는 중이에요.</p> : !doc ? <p>{canWrite ? "아직 점검표가 없어요. 아래에서 저장해 둔 자료를 가져와 주세요." : "아직 점검표가 준비되지 않았어요. 작업 기록과 지역 토양 정보를 먼저 둘러보세요."}</p> : <>
      <p>남은 점검 <strong>{doc.remaining}개</strong></p>
      <p className="hint">예보 발표: {time(doc.forecast.issued_at_kst)} (한국 시각)<br />예보 격자: {doc.forecast.nx}, {doc.forecast.ny} · 생성 당시 검사한 시각: {doc.forecast.selected_points}개</p>
      {(doc.forecast.expired || doc.forecast.superseded) && <p className="notice">{doc.forecast.expired ? "예보 기간이 지났어요." : "발표 후 시간이 지났어요."} {canWrite ? "‘최신 예보로 갱신’을 누르거나 새로운 예보 원본을 가져오세요. 이전 기록의 응답은 계속 저장할 수 있어요." : "아래 내용은 저장 당시의 점검 근거이며 현재 날씨를 보장하지 않아요."}</p>}
      {doc.forecast.collected_at_kst && <p className="hint">기상청 API 수집: {time(doc.forecast.collected_at_kst)} (한국 시각)</p>}
      <MarkLegend />
      <ul className="records">{doc.items.map((task) => <li key={task.id}><article>
        <h4>{task.title}</h4><p>현재 상태: <Mark status={task.status} /></p>
        {canWrite && <div className="status-buttons" role="group" aria-label={`${task.title} 응답`}>
          {Object.entries(statuses).map(([value, label]) => <button type="button" key={value} disabled={!canWrite || busy || loading} aria-pressed={task.status === value} aria-label={value === "pending" ? "미확인으로 되돌리기" : label} title={label}
            onClick={() => void respond(task, value as Status)}>{value === "pending" ? "되돌리기" : <Mark status={value} size={22} />}</button>)}
        </div>}
        <details><summary>점검 근거 보기</summary>
          <p className="hint">{task.evidence.source} · {farm?.crop ?? "작물"} 병 정보 · {task.evidence.sick_key} · {task.evidence.field}</p>
          {task.evidence.source_mode === "operator_file" && <p className="hint">이전에 확보한 본문을 가져온 자료예요. 원 수집 시각은 확인되지 않았어요.
            {task.evidence.imported_at_kst && <> 가져온 시각: {time(task.evidence.imported_at_kst)} (한국 시각)</>}
          </p>}
          {task.evidence.source_mode === "ncpms_api" && task.evidence.collected_at_kst && <p className="hint">NCPMS API 수집: {time(task.evidence.collected_at_kst)} (한국 시각)</p>}
          <p className="record-note">{task.evidence.text}</p>
          {task.forecast_evidence.map((point) => <p key={point.time_kst} className="hint">{time(point.time_kst)} · 강수형태 {point.precipitation_type} · 강수량 원문 {point.precipitation_raw}</p>)}
        </details>
        <button type="button" disabled={busy || loading} onClick={() => void showHistory(task)}>응답 이력 보기</button>
        {history[task.id] && <ul className="history">{history[task.id].map((change) => <li key={change.version}>{time(change.changed_at)} · <Mark status={change.status} size={14} />{change.source === "legacy_import" ? " · 이전 파일에서 가져옴" : ""}</li>)}</ul>}
      </article></li>)}</ul>
      <p className="hint">기본 점검의 완료는 직접 초기화할 때까지 유지해요. 비 관련 점검은 예보 발표별로 새로 생성될 수 있어요. 제공되지 않은 시간의 강수와 병 발생 여부는 판단하지 않아요.</p>
    </>}
    {canWrite && <details className="import-panel"><summary>저장한 자료로 점검표 만들기</summary>
      <p className="hint">기존 data 폴더의 원본 JSON을 선택하세요. CSV·API 키·.env는 올리지 마세요. 원본 파일은 수정하지 않으며 필요한 근거와 예보 요약만 DB에 저장해요.</p>
      <form onSubmit={importSources}><fieldset disabled={!canWrite || busy || loading}><legend>이 밭에 자료 연결</legend>
        <label>NCPMS 상세 JSON<input type="file" name="ncpms" accept=".json" required /></label>
        <p className="hint">ncpms-pepper-anthracnose-detail.json</p>
        <label>기상청 예보 원본 JSON<input type="file" name="forecast" accept=".json" required /></label>
        <p className="hint">forecast-날짜-시각.json (hourly.csv·daily.csv 아님)</p>
        <label>기존 점검 응답 JSON (선택)<input type="file" name="responses" accept=".json" /></label>
        <p className="hint">checklist-responses.json · 처음 생성되는 항목에만 적용하며 DB의 응답은 덮어쓰지 않아요. 안동 테스트 격자 91,107용 기존 응답만 지원해요.</p>
        <label className="checkbox"><input type="checkbox" name="confirmed" required />선택한 자료의 격자와 기존 응답이 ‘{farmName}’의 자료임을 확인했어요.</label>
        <button type="submit">자료 가져와 점검표 만들기</button>
      </fieldset></form>
    </details>}
  </section>;
}
