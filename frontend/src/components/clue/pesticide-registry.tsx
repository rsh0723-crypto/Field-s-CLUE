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

// What the first letter of the registry's mode-of-action mark (작용기작 표시) means for fungicides.
const ACTION: Record<string, string> = {
  가: "균의 핵산 합성을 막아요", 나: "균의 세포 분열을 막아요", 다: "균의 호흡(에너지 만들기)을 막아요",
  라: "균의 단백질 합성을 막아요", 마: "균의 신호 전달을 막아요", 바: "균의 막(지질) 합성을 막아요",
  사: "균의 세포막 성분 합성을 막아요", 아: "균의 세포벽 합성을 막아요", 자: "균의 멜라닌 합성을 막아요",
  차: "식물 스스로 버티는 힘을 끌어올려요", 카: "여러 곳에 함께 작용해요(보호용)",
};
const TOP = 5;

/**
 * Registry rows grouped by the mode-of-action code, most registered products first. The order is a
 * count from the registry, not a recommendation; the first five are shown, the rest folded.
 */
function Groups({ rows }: { rows: Row[] }) {
  const groups = new Map<string, Row[]>();
  for (const row of rows) {
    const code = row.indictSymbl?.trim() || "표시 없음";
    groups.set(code, [...(groups.get(code) ?? []), row]);
  }
  const ordered = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0], "ko"));
  const group = ([code, items]: [string, Row[]], index: number) => <details key={code} className={styles.group}>
    <summary>
      {index < TOP && <span className={styles.rank}>{index + 1}</span>}
      <span className={styles.code}>{code}</span>
      <span className={styles.groupText}>{code.split("+").map((part) => ACTION[part.trim().charAt(0)]).filter(Boolean).join(" · ") || "작용 방식 표시 없음"}
        <small className={styles.meta}>제품 {items.length}개</small></span>
    </summary>
    <ol className={styles.registryList}>{items.map((row) => <Product key={rowKey(row)} row={row} />)}</ol>
  </details>;
  return <>
    <p className={styles.meta}>등록 제품이 많은 계통 {Math.min(TOP, ordered.length)}개예요(추천 순위가 아니라 등록 수 순). 같은 계통만 계속 쓰면 잘 안 듣게 될 수 있어 번호가 다른 계통을 번갈아 써요.</p>
    {ordered.slice(0, TOP).map(group)}
    {ordered.length > TOP && <details className={styles.group}>
      <summary><span className={styles.meta}>나머지 계통 {ordered.length - TOP}종 더 보기</span></summary>
      {ordered.slice(TOP).map((entry, index) => group(entry, TOP + index))}
    </details>}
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
    <summary>{defaultOpen ? `${disease} 등록 약제 · 많이 등록된 계통 ${TOP}개` : `${disease} 등록 약제 보기`}</summary>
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
