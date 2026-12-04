"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { type SymptomCase, patternText } from "@/lib/symptoms";
import styles from "./record-panel.module.css";
import { SymptomCard } from "./symptom-card";

const day = (value: string) => new Date(value).toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul", month: "2-digit", day: "2-digit" }).replace(/\s/g, "").replace(/\.$/, "");

/** Symptom checks saved from Clue: date · suspected name · signs, with the weather kept that day. */
export function SymptomCases({ farmId }: { farmId: string }) {
  const [items, setItems] = useState<SymptomCase[] | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    api<{ cases: SymptomCase[] }>(`/farms/${farmId}/symptoms/cases`).then(
      (value) => { if (active) setItems(value.cases); },
      (failure: Error) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [farmId]);

  return <section aria-labelledby="symptom-cases-title">
    <h2 id="symptom-cases-title" className={styles.title}>증상 기록</h2>
    {error && <p role="alert">{error}</p>}
    {items && !items.length && <p className="hint">아직 증상 기록이 없어요. Clue에서 증상을 확인하고 ‘기록만 하기’나 ‘기록하고 알림도 받기’를 고르면 여기에 쌓여요.</p>}
    <ul className={styles.list}>{items?.map((item) => <li key={item.case_id} className={styles.item}><details>
      <summary className={styles.row}>
        <span className={styles.rowDate}>{day(item.opened_at)}</span>
        <strong className={styles.rowKind}>{item.suspected ? `${item.suspected} 의심` : "판정 보류"}</strong>
        <span className={styles.rowNote}>{item.signs.join(", ") || "확인한 단서 없음"}</span>
        <span className={`chip ${item.pattern ? "chip-forecast" : "chip-synthetic"}`}>{item.pattern ? "날씨 저장" : "날씨 없음"}</span>
      </summary>
      <p className="hint">확인한 단서: {item.signs.join(", ") || "없음"}</p>
      <p className="hint">{item.pattern ? `그날 날씨(기상청 단기예보 3일): ${patternText(item.pattern)}` : "밭 위치가 없어서 그날 날씨는 남기지 못했어요."}</p>
      {item.pattern && <p className="hint">비슷한 날씨가 다시 예보되면 알림함으로 알려 드려요(우리 밭 기록 알림이 켜져 있을 때).</p>}
      {open === item.case_id
        ? <SymptomCard item={item} onClose={() => setOpen(null)} />
        : <button type="button" onClick={() => setOpen(item.case_id)}>요약 카드 보기</button>}
    </details></li>)}</ul>
  </section>;
}
