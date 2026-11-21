"use client";

import { FormEvent, useCallback, useEffect, useId, useRef, useState } from "react";
import { FarmSoil } from "@/components/farm-soil";
import { FarmChecklist } from "@/components/farm-checklist";
import { FarmAlertInbox } from "@/components/farm-alert-inbox";
import { FarmLocation } from "@/components/farm-location";
import { useCanWrite } from "@/components/demo-access";
import { DemoCases, type DemoFixture } from "@/components/demo-cases";
import { OfficialReferences } from "@/components/official-references";
import { api } from "@/lib/api";

type Farm = { id: string; name: string; crop: string; planted_on: string; repeat_cropping: boolean };
type Status = "done" | "later" | "unknown";
type RecordItem = { id: string; farm_id: string; recorded_on: string; kind: string; notes: string; status: Status; version: number };
const statuses: Record<Status, string> = { done: "했어요", later: "나중에", unknown: "모르겠어요" };
const kinds: Record<string, string> = { watering: "물주기", fertilizing: "비료", spraying: "방제", symptom: "증상 관찰", other: "기타" };

function today() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}

export function FarmJournal() {
  const canWrite = useCanWrite();
  const sectionId = useId();
  const recordId = `${sectionId}-records`;
  const checklistId = `${sectionId}-checklist`;
  const soilId = `${sectionId}-soil`;
  const referenceId = `${sectionId}-references`;
  const [farms, setFarms] = useState<Farm[]>([]);
  const [fixture, setFixture] = useState<DemoFixture | null>(null);
  const [fixtureError, setFixtureError] = useState("");
  const [selected, setSelected] = useState("");
  const [records, setRecords] = useState<RecordItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const generation = useRef(0);
  const selectFarm = useCallback(async (id: string) => {
    const request = ++generation.current;
    setSelected(id); setRecords([]); setError(""); setMessage("");
    try {
      if (id) sessionStorage.setItem("fields-clue-selected-farm", id);
      else sessionStorage.removeItem("fields-clue-selected-farm");
    } catch { /* Selection still works without browser storage. */ }
    if (!id) { setLoading(false); return; }
    setLoading(true);
    try {
      const next = await api<RecordItem[]>(`/farms/${id}/records`);
      if (request === generation.current) setRecords(next);
    } catch (e) { if (request === generation.current) setError((e as Error).message); }
    finally { if (request === generation.current) setLoading(false); }
  }, []);

  const loadFarms = useCallback(() => Promise.all([
    api<Farm[]>("/farms"),
    api<DemoFixture | null>("/demo/fixture").then(
      (value) => ({ value, error: "" }),
      () => ({ value: null, error: "고정 데모 안내를 불러오지 못했어요. 기존 밭은 선택할 수 있어요." }),
    ),
  ]).then(
    ([next, demo]) => {
      setFarms(next);
      setFixture(demo.value); setFixtureError(demo.error);
      let previous = "";
      try { previous = sessionStorage.getItem("fields-clue-selected-farm") || ""; }
      catch { /* A fresh selection is available below. */ }
      const pinned = demo.value && next.some((farm) => farm.id === demo.value?.farm_id)
        ? demo.value.farm_id : "";
      const initial = next.some((farm) => farm.id === previous) ? previous
        : !canWrite && pinned ? pinned : !canWrite && next.length === 1 ? next[0].id : "";
      return selectFarm(initial);
    },
  ).catch((error: Error) => {
      setError((error as Error).message); setLoading(false);
  }), [canWrite, selectFarm]);
  useEffect(() => { void loadFarms(); }, [loadFarms]);

  async function addFarm(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      const farm = await api<Farm>("/farms", { method: "POST", body: JSON.stringify({ name: values.get("name"), crop: "고추", planted_on: values.get("planted_on"), repeat_cropping: values.get("repeat_cropping") === "on" }) });
      setFarms((old) => [...old, farm]);
      await selectFarm(farm.id);
      form.reset(); setMessage("밭을 등록했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function addRecord(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      const item = await api<RecordItem>(`/farms/${selected}/records`, { method: "POST", body: JSON.stringify({ recorded_on: values.get("recorded_on"), kind: values.get("kind"), notes: values.get("notes"), status: values.get("status") }) });
      setRecords((old) => [item, ...old].sort((a, b) => b.recorded_on.localeCompare(a.recorded_on)));
      form.reset(); setMessage("기록을 저장했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function updateStatus(item: RecordItem, status: Status) {
    setBusy(true); setError(""); setMessage("");
    try {
      const next = await api<RecordItem>(`/farms/${selected}/records/${item.id}/status`, { method: "PATCH", body: JSON.stringify({ status, version: item.version }) });
      setRecords((old) => old.map((record) => record.id === next.id ? next : record));
      setMessage("작업 상태를 저장했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const recordList = <section id={recordId} tabIndex={-1} className="demo-section" aria-labelledby={`${recordId}-title`}>
    <h3 id={`${recordId}-title`}>저장한 작업 기록</h3>
    {!records.length && !error && <p className="hint">{canWrite ? "아직 기록이 없어요. 첫 기록을 남겨 보세요." : "아직 시연용 작업 기록이 준비되지 않았어요."}</p>}
    <ul className="records">{records.map((item) => <li key={item.id}>
      <article><p className="hint">{item.recorded_on} · {kinds[item.kind]}</p><p className="record-note">{item.notes}</p><p>현재 상태: <strong>{statuses[item.status]}</strong></p>
        {canWrite && <div className="status-buttons" role="group" aria-label="작업 상태 변경">{Object.entries(statuses).map(([value, text]) => <button type="button" key={value} disabled={busy} aria-pressed={item.status === value} onClick={() => void updateStatus(item, value as Status)}>{text}</button>)}</div>}
      </article>
    </li>)}</ul>
    {fixture && selected === fixture.farm_id && <DemoCases fixture={fixture} />}
  </section>;

  return <section className="journal" aria-labelledby="journal-title">
    <h2 id="journal-title">{canWrite ? "내 밭과 일상 기록" : "기록과 근거 둘러보기"}</h2>
    <p className="hint">공용 데모입니다. 실제 개인정보 대신 시험용 밭과 기록을 사용해 주세요.</p>
    {fixtureError && <p className="hint">{fixtureError}</p>}
    {!canWrite && fixture && selected !== fixture.farm_id && farms.some((farm) => farm.id === fixture.farm_id) && <button
      type="button" disabled={busy || loading} onClick={() => void selectFarm(fixture.farm_id)}>
      고정 합성 데모 열기
    </button>}
    <p role="status" aria-live="polite">{message}</p>
    {error && <div role="alert"><p>{error}</p><button type="button" disabled={busy || loading} onClick={() => { setLoading(true); void loadFarms(); }}>다시 불러오기</button></div>}
    {canWrite && <form onSubmit={addFarm}>
      <fieldset disabled={busy || !canWrite}><legend>밭 등록</legend>
        <label>밭 이름<input name="name" required maxLength={80} placeholder="예: 시험용 고추밭" /></label>
        <p className="hint">작물: 고추</p>
        <label>정식일<input type="date" name="planted_on" required /></label>
        <label className="checkbox"><input type="checkbox" name="repeat_cropping" />같은 밭에서 고추를 연작하고 있어요</label>
        <button type="submit">밭 등록하기</button>
      </fieldset>
    </form>}
    <label>{canWrite ? "기록할 밭" : "둘러볼 밭"}<select value={selected} disabled={busy} onChange={(e) => void selectFarm(e.target.value)}>
      <option value="">밭을 선택해 주세요</option>
      {farms.map((farm) => <option key={farm.id} value={farm.id}>{farm.name}</option>)}
    </select></label>
    {loading && <p>불러오는 중이에요.</p>}
    {!canWrite && !loading && !farms.length && !error && <p role="status">데모 밭을 준비 중이에요. 관리자가 자료를 등록하면 여기에서 둘러볼 수 있어요.</p>}
    {!canWrite && !loading && farms.length > 1 && !selected && <p>위에서 체험할 밭을 선택해 주세요. 선택한 밭의 기록과 근거를 순서대로 확인할 수 있어요.</p>}
    {selected && !loading && <>
      {!canWrite && <nav className="demo-guide" aria-label="데모 체험 순서">
        <h3>네 단계로 살펴보세요</h3>
        <p className="hint">저장된 자료를 둘러보는 체험입니다. 기록과 점검 응답은 변경되지 않아요.</p>
        <ol className="demo-steps">
          <li><a href={`#${recordId}`}>1. 기록과 사례 보기</a><p>밭의 작업 기록과 합성 사례를 구분해 읽어요.</p></li>
          <li><a href={`#${checklistId}`}>2. 점검 근거 확인</a><p>‘점검 근거 보기’를 열어 출처와 예보 시점을 확인해요.</p></li>
          <li><a href={`#${soilId}`}>3. 지역 토양 살펴보기</a><p>지역 통계와 밭의 실제 상태를 구분해요.</p></li>
          <li><a href={`#${referenceId}`}>4. 공식 원문 참고</a><p>적재된 원문 문단과 출처를 검토된 판단 근거와 구분해 읽어요.</p></li>
        </ol>
      </nav>}
      {!canWrite && recordList}
      {canWrite && <><FarmLocation key={`location-${selected}`} farmId={selected} />
        <FarmAlertInbox key={`alerts-${selected}`} farmId={selected} /></>}
      <div id={checklistId} tabIndex={-1} className="demo-section"><FarmChecklist key={selected} farmId={selected} farmName={farms.find((farm) => farm.id === selected)?.name || "선택한 밭"} /></div>
      <div id={soilId} tabIndex={-1} className="demo-section"><FarmSoil key={`soil-${selected}`} farmId={selected} farmName={farms.find((farm) => farm.id === selected)?.name || "선택한 밭"} /></div>
      <div id={referenceId} tabIndex={-1} className="demo-section"><OfficialReferences /></div>
      {!canWrite && <details className="demo-extra"><summary>예보 격자와 알림함 더보기</summary>
        <FarmLocation key={`location-${selected}`} farmId={selected} />
        <FarmAlertInbox key={`alerts-${selected}`} farmId={selected} />
      </details>}
      {canWrite && <><form onSubmit={addRecord}><fieldset disabled={busy}><legend>일상 기록</legend>
        <label>날짜<input type="date" name="recorded_on" defaultValue={today()} required /></label>
        <label>작업 종류<select name="kind">{Object.entries(kinds).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
        <label>기록 내용<textarea name="notes" required maxLength={2000} rows={3} placeholder="오늘 확인하거나 한 일을 적어 주세요." /></label>
        <label>작업 상태<select name="status" defaultValue="unknown">{Object.entries(statuses).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
        <button type="submit">기록 저장하기</button>
      </fieldset></form>{recordList}</>}
    </>}
  </section>;
}
