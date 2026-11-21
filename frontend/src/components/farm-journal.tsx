"use client";

import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { FarmSoil } from "@/components/farm-soil";
import { FarmChecklist } from "@/components/farm-checklist";
import { FarmAlertInbox } from "@/components/farm-alert-inbox";
import { FarmLocation } from "@/components/farm-location";
import { useCanWrite } from "@/components/demo-access";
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
  const [farms, setFarms] = useState<Farm[]>([]);
  const [selected, setSelected] = useState("");
  const [records, setRecords] = useState<RecordItem[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const generation = useRef(0);
  const loadFarms = useCallback(async () => {
    await api<Farm[]>("/farms").then(
      (next) => setFarms(next),
      (e: Error) => setError(e.message),
    ).finally(() => setLoading(false));
  }, []);
  useEffect(() => { void loadFarms(); }, [loadFarms]);

  async function selectFarm(id: string) {
    const request = ++generation.current;
    setSelected(id); setRecords([]); setError(""); setMessage("");
    if (!id) { setLoading(false); return; }
    setLoading(true);
    try {
      const next = await api<RecordItem[]>(`/farms/${id}/records`);
      if (request === generation.current) setRecords(next);
    } catch (e) { if (request === generation.current) setError((e as Error).message); }
    finally { if (request === generation.current) setLoading(false); }
  }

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

  return <section className="journal" aria-labelledby="journal-title">
    <h2 id="journal-title">내 밭과 일상 기록</h2>
    <p className="hint">공용 데모입니다. 실제 개인정보 대신 시험용 밭과 기록을 사용해 주세요.</p>
    <p role="status" aria-live="polite">{message}</p>
    {error && <div role="alert"><p>{error}</p><button type="button" disabled={busy || loading} onClick={() => { void loadFarms(); void selectFarm(selected); }}>다시 불러오기</button></div>}
    <form onSubmit={addFarm}>
      <fieldset disabled={busy || !canWrite}><legend>밭 등록</legend>
        <label>밭 이름<input name="name" required maxLength={80} placeholder="예: 시험용 고추밭" /></label>
        <p className="hint">작물: 고추</p>
        <label>정식일<input type="date" name="planted_on" required /></label>
        <label className="checkbox"><input type="checkbox" name="repeat_cropping" />같은 밭에서 고추를 연작하고 있어요</label>
        <button type="submit">밭 등록하기</button>
      </fieldset>
    </form>
    <label>기록할 밭<select aria-label="기록할 밭" value={selected} disabled={busy} onChange={(e) => void selectFarm(e.target.value)}>
      <option value="">밭을 선택해 주세요</option>
      {farms.map((farm) => <option key={farm.id} value={farm.id}>{farm.name}</option>)}
    </select></label>
    {loading && <p>불러오는 중이에요.</p>}
    {selected && !loading && <>
      <FarmLocation key={`location-${selected}`} farmId={selected} />
      <FarmAlertInbox key={`alerts-${selected}`} farmId={selected} />
      <FarmChecklist key={selected} farmId={selected} farmName={farms.find((farm) => farm.id === selected)?.name || "선택한 밭"} />
      <FarmSoil key={`soil-${selected}`} farmId={selected} farmName={farms.find((farm) => farm.id === selected)?.name || "선택한 밭"} />
      <form onSubmit={addRecord}><fieldset disabled={busy || !canWrite}><legend>일상 기록</legend>
        <label>날짜<input type="date" name="recorded_on" defaultValue={today()} required /></label>
        <label>작업 종류<select name="kind">{Object.entries(kinds).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
        <label>기록 내용<textarea name="notes" required maxLength={2000} rows={3} placeholder="오늘 확인하거나 한 일을 적어 주세요." /></label>
        <label>작업 상태<select name="status" defaultValue="unknown">{Object.entries(statuses).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></label>
        <button type="submit">기록 저장하기</button>
      </fieldset></form>
      <h3>저장한 기록</h3>
      {!records.length && <p className="hint">아직 기록이 없어요. 첫 기록을 남겨 보세요.</p>}
      <ul className="records">{records.map((item) => <li key={item.id}>
        <article><p className="hint">{item.recorded_on} · {kinds[item.kind]}</p><p className="record-note">{item.notes}</p><p>현재 상태: <strong>{statuses[item.status]}</strong></p>
          <div className="status-buttons" role="group" aria-label="작업 상태 변경">{Object.entries(statuses).map(([value, text]) => <button type="button" key={value} disabled={busy || !canWrite} aria-pressed={item.status === value} onClick={() => void updateStatus(item, value as Status)}>{text}</button>)}</div>
        </article>
      </li>)}</ul>
    </>}
  </section>;
}
