"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useCanWrite } from "@/components/demo-access";

type Area = { code: string; label: string; area_ha: string };
type SoilTable = { source: string; source_url: string; service: string; unit: "ha"; total_ha: string; areas: Area[] };
type Soil = {
  farm_id: string; region_code: string; region_name: string; crop: "고추";
  imported_at: string; reference_date: null; version: number;
  drainage: SoilTable; suitability: SoilTable;
};
const number = (value: string) => Number(value).toLocaleString("ko-KR", { maximumFractionDigits: 6 });

function AreaTable({ title, table }: { title: string; table: SoilTable }) {
  const total = Number(table.total_ha);
  return <div className="soil-table-wrap"><table className="soil-table">
    <caption>{title} · 단위 ha</caption>
    <thead><tr><th scope="col">분류</th><th scope="col">면적</th><th scope="col">자료 내 비율</th></tr></thead>
    <tbody>{table.areas.map((area) => <tr key={area.code}>
      <th scope="row">{area.label}</th><td>{number(area.area_ha)}</td>
      <td>{total > 0 ? `${(Number(area.area_ha) / total * 100).toFixed(1)}%` : "계산 불가"}</td>
    </tr>)}</tbody>
    <tfoot><tr><th scope="row">자료 내 합계</th><td>{number(table.total_ha)}</td><td>{total > 0 ? "100%" : "계산 불가"}</td></tr></tfoot>
  </table><p className="hint">비율은 기타 면적을 포함한 이 자료의 합계 기준이며, 반올림으로 합이 다를 수 있어요. 지역 전체 면적과 동일하다고 가정하지 않아요.</p>
  <p className="hint">출처: <a href={table.source_url} target="_blank" rel="noreferrer">{table.source}</a></p></div>;
}

async function xmlFile(value: FormDataEntryValue | null) {
  if (!(value instanceof File) || !value.size) throw new Error("배수등급과 고추 토양적성 XML을 모두 선택해 주세요.");
  if (value.size > 100000) throw new Error("각 XML 파일은 100KB 이하여야 해요.");
  const buffer = await value.arrayBuffer();
  const bytes = new Uint8Array(buffer);
  const encoding = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le"
    : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : "utf-8";
  try { return new TextDecoder(encoding, { fatal: true }).decode(buffer).replace(/^\uFEFF/, ""); }
  catch { throw new Error("XML 인코딩을 확인해 주세요. UTF-8 또는 UTF-16 파일을 지원해요."); }
}

export function FarmSoil({ farmId, farmName }: { farmId: string; farmName: string }) {
  const canWrite = useCanWrite();
  const base = `/farms/${farmId}/soil`;
  const [soil, setSoil] = useState<Soil | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [loaded, setLoaded] = useState(false);

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try { setSoil(await api<Soil | null>(base)); setLoaded(true); }
    catch (e) { setError((e as Error).message); setLoaded(false); }
    finally { setLoading(false); }
  }, [base]);
  useEffect(() => {
    let active = true;
    api<Soil | null>(base).then(
      (next) => { if (active) { setSoil(next); setLoaded(true); } },
      (e: Error) => { if (active) setError(e.message); },
    ).finally(() => { if (active) setLoading(false); });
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
      form.reset(); setMessage("지역 토양 참고 자료를 저장했어요. 점검표와 응답은 변경하지 않았어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <section className="soil-panel" aria-labelledby="soil-title">
    <h3 id="soil-title">지역 토양 참고 정보</h3>
    <p className="notice">지역 통계이며 내 밭의 실측값이 아니에요. 이 자료만으로 밭의 배수등급·재배 적합성·탄저병 원인을 판단하지 않아요.</p>
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
    <button type="button" disabled={busy || loading} onClick={() => void load()}>토양 자료 새로고침</button>
    {loading ? <p>토양 자료를 불러오는 중이에요.</p> : soil ? <>
      <h4>{soil.region_name} · 고추</h4><p className="hint">법정동코드: {soil.region_code}<br />가져온 시각: {new Date(soil.imported_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })} (한국 시각)<br />원자료 기준일: 제공되지 않음</p>
      <AreaTable title="지역 배수등급 분포" table={soil.drainage} />
      <AreaTable title="지역 고추 토양적성 분포" table={soil.suitability} />
    </> : loaded ? <p className="hint">아직 연결한 토양 자료가 없어요. 자료가 없어도 기상 기반 점검과 기록은 사용할 수 있어요.</p> : null}
    {canWrite && <details><summary>저장한 토양 XML 가져오기</summary>
      <p className="hint">기존 data 폴더에서 배수등급과 고추 토양적성 XML을 선택해 주세요. 같은 지역의 두 자료가 필요하며, 기존 파일은 수정하지 않아요.</p>
      <form onSubmit={importSoil}><fieldset disabled={!canWrite || busy || loading || !loaded}>
        <legend>{farmName}에 연결할 지역 자료</legend>
        <label>배수등급 XML<input type="file" name="drainage" accept=".xml" required /></label>
        <p className="hint">soil-drainage-4717031022.xml</p>
        <label>고추 토양적성 XML<input type="file" name="suitability" accept=".xml" required /></label>
        <p className="hint">soil-pepper-suitability-4717031022.xml</p>
        <label className="checkbox"><input type="checkbox" name="confirmed" required />두 파일이 ‘{farmName}’이 속한 지역의 자료이며, 저장하면 이 밭의 기존 토양 참고 자료가 교체됨을 확인했어요.</label>
        <button type="submit">토양 참고 자료 저장</button>
      </fieldset></form>
    </details>}
  </section>;
}
