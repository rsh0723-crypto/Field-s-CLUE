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

// What the first letter of the registry's mode-of-action mark (작용기작 표시) means for fungicides:
// a short word for the card, a sentence when it is opened, and a small picture.
const ACTION: Record<string, { word: string; text: string; tone: string; art: React.ReactNode }> = {
  가: { word: "핵산 막기", text: "균의 핵산(유전 정보) 만들기를 막아요", tone: "#e7e0f5",
    art: <path d="M8 4c8 4 8 12 0 16M16 4c-8 4-8 12 0 16M9 8h6M9 12h6M9 16h6" /> },
  나: { word: "세포 분열 막기", text: "균의 세포가 둘로 나뉘지 못하게 해요", tone: "#e5ecf7",
    art: <><circle cx="8" cy="12" r="4.5" /><circle cx="16" cy="12" r="4.5" /><path d="M12 5v14" strokeDasharray="2 2" /></> },
  다: { word: "호흡 막기", text: "균이 숨 쉬며 에너지를 만들지 못하게 해요", tone: "#e1f0f7",
    art: <><path d="M4 9h10a3 3 0 1 0-3-3M4 13h14a3 3 0 1 1-3 3M4 17h7" /><path d="M18 4l3 3M21 4l-3 3" /></> },
  라: { word: "단백질 막기", text: "균의 단백질 만들기를 막아요", tone: "#f5ece0",
    art: <><circle cx="5" cy="12" r="2.4" /><circle cx="12" cy="12" r="2.4" /><circle cx="19" cy="12" r="2.4" /><path d="M7.4 12h2.2M14.4 12h2.2" /></> },
  마: { word: "신호 막기", text: "균 안의 신호 전달을 막아요", tone: "#f7e8ef",
    art: <><path d="M12 13v7" /><path d="M8 10a5 5 0 0 1 8 0M5 7a9 9 0 0 1 14 0" /><path d="M4 4l16 16" /></> },
  바: { word: "막 지질 막기", text: "균의 막(기름 성분) 만들기를 막아요", tone: "#fbf2d6",
    art: <path d="M12 3c3 4 6 7 6 11a6 6 0 0 1-12 0c0-4 3-7 6-11z" /> },
  사: { word: "세포막 막기", text: "균의 세포막 성분 만들기를 막아요", tone: "#e6f1df",
    art: <><circle cx="12" cy="12" r="8" strokeDasharray="4 3" /><circle cx="12" cy="12" r="3" /></> },
  아: { word: "세포벽 막기", text: "균의 세포벽 만들기를 막아요", tone: "#efe9dc",
    art: <><rect x="3" y="5" width="18" height="14" rx="1" /><path d="M3 10h18M3 14.5h18M9 5v5M15 10v4.5M9 14.5V19" /></> },
  자: { word: "멜라닌 막기", text: "균이 식물을 뚫는 데 쓰는 색소를 막아요", tone: "#eceef1",
    art: <><circle cx="12" cy="12" r="7" /><circle cx="12" cy="12" r="3" fill="currentColor" /></> },
  차: { word: "식물 힘 키우기", text: "식물 스스로 버티는 힘을 끌어올려요", tone: "#e6f1df",
    art: <><path d="M12 21v-8" /><path d="M12 13c-4 0-6-2-6-6 4 0 6 2 6 6zM12 11c0-4 2-6 6-6 0 4-2 6-6 6z" /></> },
  카: { word: "여러 곳 보호", text: "여러 곳에 함께 작용해 잎·열매를 감싸 보호해요", tone: "#e5ecf7",
    art: <path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z" /> },
};
const TOP = 5;
const actionsOf = (code: string) => code.split("+").map((part) => ACTION[part.trim().charAt(0)]).filter(Boolean);

function ActionIcon({ code, size = 30 }: { code: string; size?: number }) {
  const first = actionsOf(code)[0];
  return <span className={styles.actionIcon} style={{ background: first?.tone ?? "#eceef1", width: size + 14, height: size + 14 }}>
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {first?.art ?? <circle cx="12" cy="12" r="6" />}
    </svg>
  </span>;
}

/** Picture: why to switch families (A → B → C → A), and a reminder to read the label first. */
function HowToUse({ codes }: { codes: string[] }) {
  const loop = codes.slice(0, 3);
  return <div className={styles.howTo}>
    <div className={styles.rotate} aria-label="같은 계통만 계속 쓰지 말고 번호가 다른 계통으로 번갈아 써요">
      {loop.map((code, index) => <span key={code} className={styles.rotateStep}>
        <ActionIcon code={code} size={18} /><b>{code}</b>{index < loop.length - 1 && <span aria-hidden="true" className={styles.arrow}>→</span>}
      </span>)}
      <span aria-hidden="true" className={styles.arrow}>↺</span>
    </div>
    <p className={styles.meta}><b>번갈아 써요.</b> 같은 계통만 계속 쓰면 균이 버텨 잘 안 들어요.</p>
    <div className={styles.labelCheck}>
      <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <rect x="5" y="3" width="11" height="17" rx="2" /><path d="M8 7h5M8 10h5M8 13h3" /><circle cx="16.5" cy="16.5" r="3.5" /><path d="M19 19l2.5 2.5" />
      </svg>
      <p><b>쓰기 전에 제품 라벨을 꼭 확인해요.</b> 희석배수·쓰는 시기·횟수는 라벨과 최신 등록 정보를 따라요.</p>
    </div>
  </div>;
}

/**
 * Registry rows grouped by the mode-of-action code. The five families with the most registered
 * products come first as picture cards (a count, not a recommendation); tapping one shows its
 * products exactly as registered. Other families are folded.
 */
function Groups({ rows }: { rows: Row[] }) {
  const [picked, setPicked] = useState<string | null>(null);
  const groups = new Map<string, Row[]>();
  for (const row of rows) {
    const code = row.indictSymbl?.trim() || "표시 없음";
    groups.set(code, [...(groups.get(code) ?? []), row]);
  }
  const ordered = [...groups.entries()].sort((a, b) => b[1].length - a[1].length || a[0].localeCompare(b[0], "ko"));
  const top = ordered.slice(0, TOP);
  const chosen = ordered.find(([code]) => code === picked);
  return <>
    <p className={styles.meta}>등록 제품이 많은 계통 {top.length}개예요. 그림을 누르면 제품을 볼 수 있어요. (등록 수 순 · 추천 아님)</p>
    <div className={styles.families} role="group" aria-label="많이 등록된 계통">
      {top.map(([code, items], index) => <button type="button" key={code} data-family={code} aria-pressed={picked === code}
        className={styles.family} onClick={() => setPicked(picked === code ? null : code)}>
        <span className={styles.rank}>{index + 1}</span>
        <ActionIcon code={code} />
        <b className={styles.code}>{code}</b>
        <span className={styles.familyWord}>{actionsOf(code).map((item) => item.word).join(" + ") || "표시 없음"}</span>
        <small className={styles.meta}>제품 {items.length}개</small>
      </button>)}
    </div>
    {chosen && <div className={styles.familyPanel}>
      <b><span className={styles.code}>{chosen[0]}</span> {actionsOf(chosen[0]).map((item) => item.text).join(" · ")}</b>
      <ol className={styles.registryList}>{chosen[1].map((row) => <Product key={rowKey(row)} row={row} />)}</ol>
    </div>}
    <HowToUse codes={top.map(([code]) => code)} />
    {ordered.length > TOP && <details className={styles.group}>
      <summary><span className={styles.meta}>나머지 계통 {ordered.length - TOP}종 더 보기</span></summary>
      {ordered.slice(TOP).map(([code, items]) => <details key={code} className={styles.group}>
        <summary><span className={styles.code}>{code}</span><span className={styles.familyWord}>{actionsOf(code).map((item) => item.word).join(" + ")}</span><small className={styles.meta}>제품 {items.length}개</small></summary>
        <ol className={styles.registryList}>{items.map((row) => <Product key={rowKey(row)} row={row} />)}</ol>
      </details>)}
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
    {/* 2026-12-05: the registry was read and has no product for this crop and disease. */}
    {data?.available && data.rows.length === 0 && <div className={`${styles.unknown} ${styles.noneRegistered}`}>
      <p>{time(data.fetched_at!)} 조회 기준, 농약안전정보시스템에 등록된 {data.crop} · {data.disease} 약제가 없어요.</p>
      {/* 2026-12-05: fixed text, no product is named or chosen (0004). */}
      <b>이럴 때는</b>
      <ul className={styles.plain}>
        <li>다른 병이나 다른 작물에 등록된 약을 대신 쓰지 마세요. {data.crop}에 등록되지 않은 약은 잔류농약 기준(PLS)을 넘을 수 있어요.</li>
        <li>결과에 나온 관리 방법(공식 원문)을 먼저 따라 주세요.</li>
        <li>번지거나 판단이 어려우면 가까운 농업기술센터에 물어보세요.</li>
      </ul>
      <a href={data.lookup_url} target="_blank" rel="noreferrer">등록은 바뀔 수 있어요 · 최신 정보 확인</a>
    </div>}
    {data?.available && data.rows.length > 0 && <>
      {grouped ? <Groups rows={data.rows} /> : <>
        <ol className={styles.registryList}>{rows.slice(0, shown).map((row) => <Product key={rowKey(row)} row={row} />)}</ol>
        {rows.length > shown && <button type="button" className={styles.secondary} onClick={() => setShown((n) => n + STEP)}>
          더 보기 ({shown}/{rows.length})</button>}
      </>}
      <div className={styles.search}>
        <label htmlFor={`registry-${disease}-${grouped}`} className={styles.meta}>제품 이름으로 찾기</label>
        <input id={`registry-${disease}-${grouped}`} value={filter} placeholder="상표·품목·회사 이름"
          onChange={(event) => { setFilter(event.target.value); setShown(STEP); }} />
        {grouped && word && <ol className={styles.registryList}>{rows.slice(0, shown).map((row) => <Product key={rowKey(row)} row={row} />)}</ol>}
        {grouped && word && rows.length > shown && <button type="button" className={styles.secondary} onClick={() => setShown((n) => n + STEP)}>
          더 보기 ({shown}/{rows.length})</button>}
        {word && rows.length === 0 && <p className={styles.meta}>찾는 이름이 없어요.</p>}
      </div>
      <p className={styles.source}>출처: 농약안전정보시스템 등록 정보 · 조회 {time(data.fetched_at!)} · 등록 {data.rows.length}건 ·{" "}
        <a href={data.lookup_url} target="_blank" rel="noreferrer">최신 정보 확인</a></p>
    </>}
  </details>;
}
