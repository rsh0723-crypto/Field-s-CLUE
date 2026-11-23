"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import styles from "./clue-chat.module.css";

type Row = Record<string, string>;
type Registry = {
  crop: string; disease: string; available: boolean; fetched_at?: string; total_count?: number;
  rows: Row[]; notice: string; lookup_url: string; source: string;
};

// Registry field → label. Values are shown exactly as the registry returned them.
const SHOWN: [string, string][] = [
  ["pestiKorName", "품목명"], ["compName", "회사"], ["useName", "용도"], ["cropName", "작물"],
  ["diseaseWeedName", "병해충"], ["pestiUse", "사용 적기·방법"], ["dilutUnit", "희석배수"],
  ["useSuittime", "안전사용기준(수확 ~일 전)"], ["useNum", "안전사용기준(~회 이내)"], ["indictSymbl", "계통 표시"],
];
const STEP = 20;
const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });

/** D5 registry snapshot, opened on demand. No ranking or selection; filter only narrows the list. */
function Product({ row }: { row: Row }) {
  return <li>
    <b>{row.pestiBrandName || "(상표명 없음)"}</b>
    <dl>{SHOWN.filter(([name]) => row[name]).map(([name, label]) =>
      <div key={name}><dt>{label}</dt><dd>{row[name]}</dd></div>)}</dl>
  </li>;
}

const rowKey = (row: Row) => `${row.pestiCode}-${row.diseaseUseSeq}-${row.cropName}`;

/** Registry rows grouped by the mode-of-action code, largest group first. Facts only, no ranking. */
function Groups({ rows }: { rows: Row[] }) {
  const groups = new Map<string, Row[]>();
  for (const row of rows) {
    const code = row.indictSymbl?.trim() || "표시 없음";
    groups.set(code, [...(groups.get(code) ?? []), row]);
  }
  const ordered = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0], "ko"));
  return <>
    <p className={styles.meta}>계통 표시(작용기작) {ordered.length}종 · 등록 제품이 많은 순. 같은 계통을 연이어 쓰지 않도록 계통을 바꿔 가며 쓰는 데 참고하세요.</p>
    {ordered.map(([code, items]) => <details key={code} className={styles.group}>
      <summary><span className={styles.code}>{code}</span> 계통 · 제품 {items.length}개</summary>
      <ol className={styles.registryList}>{items.map((row) => <Product key={rowKey(row)} row={row} />)}</ol>
    </details>)}
  </>;
}

/** D5 registry snapshot. No ranking or selection; filter and grouping only narrow the list. */
export function PesticideRegistry({ farmId, disease, grouped = false, defaultOpen = false }: {
  farmId: string; disease: string; grouped?: boolean; defaultOpen?: boolean;
}) {
  const [data, setData] = useState<Registry | null>(null);
  const [error, setError] = useState("");
  const [filter, setFilter] = useState("");
  const [shown, setShown] = useState(STEP);
  const started = useRef(false);

  const open = useCallback(async () => {
    if (started.current) return;
    started.current = true;
    try { setData(await api<Registry>(`/farms/${farmId}/pesticide-registrations?disease=${encodeURIComponent(disease)}`)); }
    catch (failure) { setError((failure as Error).message); }
  }, [disease, farmId]);
  useEffect(() => {
    if (!defaultOpen) return;
    const timer = setTimeout(() => void open(), 0);
    return () => clearTimeout(timer);
  }, [defaultOpen, open]);
  const word = filter.trim();
  const rows = (data?.rows ?? []).filter((row) => !word
    || [row.pestiBrandName, row.pestiKorName, row.compName].some((value) => value?.includes(word)));

  return <details className={styles.registry} open={defaultOpen} onToggle={(event) => { if ((event.target as HTMLDetailsElement).open) void open(); }}>
    <summary>{defaultOpen ? `${disease} 의심 · 등록 약제 계통과 제품` : `${disease} 등록 약제 정보 보기`}</summary>
    {!data && !error && <p className={styles.meta} role="status">불러오는 중이에요…</p>}
    {error && <p className={styles.unknown} role="alert">{error}</p>}
    {data && !data.available && <p className={styles.unknown}>
      아직 조회해 둔 등록 정보가 없어요. <a href={data.lookup_url} target="_blank" rel="noreferrer">농약안전정보시스템에서 확인</a></p>}
    {data?.available && <>
      <p className={styles.caution}><b>{data.notice}</b></p>
      <p className={styles.meta}>{data.source} · 조회 시각 {time(data.fetched_at!)} · {data.crop} {data.disease} 등록 {data.rows.length}건 · 희석배수·안전사용기준은 등록 정보 그대로</p>
      <label className="visually-hidden" htmlFor={`registry-${disease}-${grouped}`}>상표·품목·회사 이름으로 찾기</label>
      <input id={`registry-${disease}-${grouped}`} value={filter} placeholder="상표·품목·회사 이름으로 찾기"
        onChange={(event) => { setFilter(event.target.value); setShown(STEP); }} />
      {grouped ? <Groups rows={rows} /> : <>
        <ol className={styles.registryList}>{rows.slice(0, shown).map((row) => <Product key={rowKey(row)} row={row} />)}</ol>
        {rows.length > shown && <button type="button" className={styles.secondary} onClick={() => setShown((n) => n + STEP)}>
          더 보기 ({shown}/{rows.length})</button>}
      </>}
      {rows.length === 0 && <p className={styles.meta}>찾는 이름이 없어요.</p>}
      <a className={styles.lookup} href={data.lookup_url} target="_blank" rel="noreferrer">농약안전정보시스템에서 최신 정보 확인</a>
    </>}
  </details>;
}
