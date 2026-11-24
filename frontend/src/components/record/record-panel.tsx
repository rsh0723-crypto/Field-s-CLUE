"use client";

import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { useFarms } from "@/components/app/farm-context";
import { useCanWrite } from "@/components/demo-access";
import { DemoCases } from "@/components/demo-cases";
import { api } from "@/lib/api";
import styles from "./record-panel.module.css";

export type Status = "done" | "later" | "unknown";
export type RecordItem = {
  id: string; farm_id: string; recorded_on: string; kind: string; notes: string; status: Status; version: number;
};
export const STATUSES: Record<Status, string> = { done: "했어요", later: "나중에", unknown: "모르겠어요" };
export const KINDS: Record<string, string> = {
  watering: "물주기", fertilizing: "비료", spraying: "방제", symptom: "증상 관찰", other: "기타",
};

export function seoulToday() {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
  }).format(new Date());
}

/** Quick record buttons, the record form and the record list with three-way status. */
export function RecordPanel({ farmId }: { farmId: string }) {
  const canWrite = useCanWrite();
  const { fixture } = useFarms();
  const [records, setRecords] = useState<RecordItem[]>([]);
  const [kind, setKind] = useState("watering");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const notesRef = useRef<HTMLTextAreaElement>(null);

  const fetchRecords = useCallback(() => api<RecordItem[]>(`/farms/${farmId}/records`)
    .then((next) => { setRecords(next); setError(""); }, (e: Error) => setError(e.message))
    .finally(() => setLoading(false)), [farmId]);
  useEffect(() => { void fetchRecords(); }, [fetchRecords]);
  const load = () => { setLoading(true); void fetchRecords(); };

  async function addRecord(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      const item = await api<RecordItem>(`/farms/${farmId}/records`, {
        method: "POST",
        body: JSON.stringify({ recorded_on: values.get("recorded_on"), kind, notes: values.get("notes"), status: values.get("status") }),
      });
      setRecords((old) => [item, ...old].sort((a, b) => b.recorded_on.localeCompare(a.recorded_on)));
      form.reset(); setMessage("기록을 저장했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function updateStatus(item: RecordItem, status: Status) {
    setBusy(true); setError(""); setMessage("");
    try {
      const next = await api<RecordItem>(`/farms/${farmId}/records/${item.id}/status`, {
        method: "PATCH", body: JSON.stringify({ status, version: item.version }),
      });
      setRecords((old) => old.map((record) => record.id === next.id ? next : record));
      setMessage("작업 상태를 저장했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <div className={styles.panel}>
    <p role="status" aria-live="polite" className={styles.message}>{message}</p>
    {error && <div role="alert"><p>{error}</p><button type="button" onClick={load}>다시 불러오기</button></div>}
    {canWrite && <form onSubmit={addRecord} className={styles.form}>
      <fieldset disabled={busy}>
        <legend>오늘 무엇을 했나요?</legend>
        <div className={styles.kinds} role="group" aria-label="작업 종류">
          {Object.entries(KINDS).map(([value, text]) => <button type="button" key={value}
            aria-pressed={kind === value} className={styles.kind}
            onClick={() => { setKind(value); notesRef.current?.focus(); }}>{text}</button>)}
        </div>
        <label>날짜<input type="date" name="recorded_on" defaultValue={seoulToday()} required /></label>
        <label>기록 내용<textarea ref={notesRef} name="notes" required maxLength={2000} rows={3}
          placeholder="오늘 확인하거나 한 일을 적어 주세요." /></label>
        <label>작업 상태<select name="status" defaultValue="done">
          {Object.entries(STATUSES).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
        </select></label>
        <button type="submit">{KINDS[kind]} 기록 저장</button>
      </fieldset>
    </form>}

    <section aria-labelledby="record-list-title">
      <h2 id="record-list-title" className={styles.title}>지난 기록</h2>
      {loading && <p role="status">불러오는 중이에요.</p>}
      {!loading && !records.length && !error && <p className="hint">
        {canWrite ? "아직 기록이 없어요. 첫 기록을 남겨 보세요." : "아직 작업 기록이 없어요."}</p>}
      <ul className={styles.list}>{records.map((item) => <li key={item.id} className={styles.item}><details>
        <summary className={styles.row}>
          <span className={styles.rowDate}>{item.recorded_on.slice(5).replace("-", ".")}</span>
          <strong className={styles.rowKind}>{KINDS[item.kind] || "기타"}</strong>
          <span className={styles.rowNote}>{item.notes}</span>
          <span className={`chip ${styles[`status_${item.status}`]}`}>{STATUSES[item.status]}</span>
        </summary>
        <p className="hint">{item.recorded_on}</p>
        <p className="record-note">{item.notes}</p>
        {canWrite && <div className={styles.status} role="group" aria-label="작업 상태 변경">
          {(Object.keys(STATUSES) as Status[]).map((value) => <button type="button" key={value} disabled={busy}
            aria-pressed={item.status === value} className={`${styles.statusButton} ${styles[`button_${value}`]}`}
            onClick={() => void updateStatus(item, value)}>{STATUSES[value]}</button>)}
        </div>}
      </details></li>)}</ul>
    </section>
    {fixture && fixture.farm_id === farmId && <DemoCases fixture={fixture} />}
  </div>;
}
