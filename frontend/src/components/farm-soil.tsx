"use client";

import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useDemoAccount } from "@/components/demo-access";
import styles from "./farm-fertilizer.module.css";

type Area = { code: string; label: string; area_ha: string };
type SoilTable = { source: string; source_url: string; service: string; unit: "ha"; total_ha: string; areas: Area[] };
type Soil = {
  farm_id: string; region_code: string; region_name: string; crop: string;
  imported_at: string; reference_date: null; version: number;
  drainage: SoilTable; suitability: SoilTable;
};

// Good-to-poor order from the official tables; "기타" stays grey so it never reads as a grade.
const SHADES = ["#2f6b3a", "#4f8a4f", "#8db36b", "#d6b25e", "#b9773f", "#8a4b2a"];
const OTHER = "#b8b8b0";
const GOOD_DRAINAGE = ["exceswell_Drain_Area", "well_Drain_Area"];
const GOOD_SUIT = ["high_Suit_Area", "suit_Area"];

function shares(table: SoilTable) {
  const total = Number(table.total_ha);
  return table.areas.map((area, index) => ({
    ...area,
    share: total > 0 ? Number(area.area_ha) / total * 100 : 0,
    color: area.code === "etc_Area" ? OTHER : SHADES[Math.min(index, SHADES.length - 1)],
  }));
}

function percent(table: SoilTable, codes: string[]) {
  const total = Number(table.total_ha);
  if (!(total > 0)) return null;
  const part = table.areas.filter((area) => codes.includes(area.code)).reduce((sum, area) => sum + Number(area.area_ha), 0);
  return Math.round(part / total * 100);
}

function Bar({ title, table }: { title: string; table: SoilTable }) {
  const parts = shares(table).filter((part) => part.share > 0);
  return <figure className={styles.soilBar}>
    <figcaption>{title}</figcaption>
    <div className={styles.bar} role="img" aria-label={`${title}: ${parts.map((part) => `${part.label} ${part.share.toFixed(0)}%`).join(", ")}`}>
      {parts.map((part) => <span key={part.code} style={{ width: `${part.share}%`, background: part.color }} />)}
    </div>
    <ul className={styles.legend}>{parts.map((part) => <li key={part.code}>
      <i style={{ background: part.color }} aria-hidden="true" />{part.label} {part.share.toFixed(0)}%</li>)}</ul>
  </figure>;
}

async function xmlFile(value: FormDataEntryValue | null) {
  if (!(value instanceof File) || !value.size) throw new Error("배수등급과 토양적성 XML을 모두 선택해 주세요.");
  if (value.size > 100000) throw new Error("각 XML 파일은 100KB 이하여야 해요.");
  const buffer = await value.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  const encoding = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le"
    : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : "utf-8";
  try { return new TextDecoder(encoding, { fatal: true }).decode(buffer).replace(/^﻿/, ""); }
  catch { throw new Error("XML 인코딩을 확인해 주세요. UTF-8 또는 UTF-16 파일을 지원해요."); }
}

/**
 * Regional soil statistics (읍면동 분포) folded inside the fertilizer card. They describe the area,
 * never this field, so the fold says "내 밭 아님" and points back to the field's own soil test.
 * Hidden when nothing is linked; only the admin sees the XML import.
 */
export function RegionalSoil({ farmId, farmName }: { farmId: string; farmName: string }) {
  const account = useDemoAccount();
  const admin = !account.enabled || account.role === "admin";
  const base = `/farms/${farmId}/soil`;
  const [soil, setSoil] = useState<Soil | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    api<Soil | null>(base).then(
      (next) => { if (active) { setSoil(next); setLoaded(true); } },
      () => { if (active) setLoaded(false); },
    );
    return () => { active = false; };
  }, [base]);

  async function importSoil(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      const drainage_xml = await xmlFile(values.get("drainage"));
      const suitability_xml = await xmlFile(values.get("suitability"));
      const body = JSON.stringify({ drainage_xml, suitability_xml,
        confirmed_mapping: values.get("confirmed") === "on", version: soil?.version || 0 });
      if (new Blob([body]).size > 250 * 1024) throw new Error("선택한 XML의 전송 크기는 합계 250KB 이하여야 해요.");
      setSoil(await api<Soil>(`${base}/import`, { method: "POST", body }));
      form.reset(); setMessage("지역 흙 통계를 저장했어요. 점검표와 응답은 바꾸지 않았어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  if (!soil && !(admin && loaded)) return null;
  const good = soil && percent(soil.drainage, GOOD_DRAINAGE);
  const suit = soil && percent(soil.suitability, GOOD_SUIT);
  return <details className={styles.fold}>
    <summary><span>우리 지역 흙 통계 <span className={styles.chip}>내 밭 아님</span></span>
      <span className={styles.peek}>{soil ? soil.region_name : "자료 없음"}</span></summary>
    <div className={styles.foldBody}>
      {soil ? <>
        <p className={styles.answer}>{soil.region_name} {soil.crop}밭은 물 빠짐 <b>양호 이상 {good ?? "—"}%</b>,
          {" "}{soil.crop} <b>적지 이상 {suit ?? "—"}%</b>예요.</p>
        <p className="hint">지역 분포라 내 밭과 다를 수 있어요. 내 밭은 위 흙 검사가 더 정확해요. 이 통계로 병 원인이나 재배 적합성을 판단하지 않아요.</p>
        <Bar title="물 빠짐(배수등급)" table={soil.drainage} />
        <Bar title={`${soil.crop} 토양적성`} table={soil.suitability} />
        <p className="hint">출처: <a href={soil.drainage.source_url} target="_blank" rel="noreferrer">{soil.drainage.source}</a>
          {" "}· 비율은 자료 안 합계 기준(기타 포함) · 가져온 시각 {new Date(soil.imported_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })}</p>
      </> : <p className="hint">이 밭에 연결한 지역 흙 통계가 없어요. 농부에게는 이 줄이 보이지 않아요.</p>}
      {admin && <details className={styles.admin}><summary>관리자 · 지역 흙 통계 XML 가져오기</summary>
        <p role="status" aria-live="polite">{message}</p>
        {error && <p role="alert" className={styles.error}>{error}</p>}
        <form onSubmit={importSoil}><fieldset disabled={busy}>
          <legend>{farmName}에 연결할 지역 자료</legend>
          <label>배수등급 XML<input type="file" name="drainage" accept=".xml" required /></label>
          <label>작물 토양적성 XML<input type="file" name="suitability" accept=".xml" required /></label>
          <label className="checkbox"><input type="checkbox" name="confirmed" required />두 파일이 ‘{farmName}’이 속한 지역의 자료이며, 저장하면 기존 자료가 교체됨을 확인했어요.</label>
          <button type="submit">지역 흙 통계 저장</button>
        </fieldset></form>
      </details>}
    </div>
  </details>;
}
