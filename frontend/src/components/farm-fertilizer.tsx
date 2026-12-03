"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useCanWrite } from "@/components/demo-access";
import { api } from "@/lib/api";
import { AREA_UNITS, type AreaUnit, COMPOST, type Fertilizer, type Lot, examDay, forArea } from "@/lib/fertilizer";
import styles from "./farm-fertilizer.module.css";

const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });
const NUTRIENTS: ["N" | "P" | "K", string][] = [["N", "질소"], ["P", "인산"], ["K", "칼리"]];

/**
 * Fertilizer guidance (docs/soil-fertilizer.md): the crop's official standard amounts, and the farm's
 * own soil test when the person confirms the lot and agrees to send its parcel number to the RDA
 * service. Nothing is recommended or chosen here; values are shown as given, with source and time.
 */
export function FarmFertilizer({ farmId }: { farmId: string }) {
  const canWrite = useCanWrite();
  const base = `/farms/${farmId}/fertilizer`;
  const [data, setData] = useState<Fertilizer | null>(null);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [area, setArea] = useState("300");
  const [unit, setUnit] = useState<AreaUnit>("pyeong");

  const load = useCallback(async () => { setData(await api<Fertilizer>(base)); }, [base]);
  useEffect(() => {
    let active = true;
    api<Fertilizer>(base).then(
      (next) => { if (active) { setData(next); setError(""); } },
      (failure: Error) => { if (active) setError(failure.message); },
    );
    return () => { active = false; };
  }, [base, reload]);

  const act = async (work: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await work(); } catch (failure) { setError((failure as Error).message); } finally { setBusy(false); }
  };

  if (!data) return <section className={styles.card} aria-labelledby="fert-title">
    <h3 id="fert-title">비료 · 토양검정</h3>
    {error ? <p role="alert">{error}</p> : <p className="hint">비료 정보를 불러오는 중이에요.</p>}
  </section>;

  const standard = data.standard;
  const size = Number(area);
  return <section className={styles.card} aria-labelledby="fert-title">
    <div className={styles.head}>
      <h3 id="fert-title">비료 · 토양검정</h3>
      {data.variants.length > 1 && <div className={styles.variant} role="group" aria-label="이 밭의 재배 방식">
        <span>재배 방식</span>
        {data.variants.map((name) => <button type="button" key={name} aria-pressed={data.variant === name}
          className={data.variant === name ? styles.on : styles.secondary} disabled={busy || (!canWrite && data.variant !== name)}
          onClick={() => canWrite && data.variant !== name && act(async () => {
            // Saved on the farm (밭 정보): standard amounts and the parcel prescription follow it.
            await api(`/farms/${farmId}/cultivation`, { method: "PATCH", body: JSON.stringify({ cultivation: name }) });
            setReload((count) => count + 1);
          })}>{name.replace("재배", "")}</button>)}
      </div>}
    </div>
    <p className="hint">{data.notice}</p>
    {error && <p role="alert" className={styles.error}>{error}</p>}

    {standard ? <div className={styles.block}>
      <h4>{standard.crop_name} 표준 사용량 <span className={styles.tag}>토양검정 전 기준</span></h4>
      <div className={styles.grid}>
        <div className={styles.scroll}><table className={styles.table}>
          <caption>10a(1,000㎡, 약 302평)당 성분량 · kg</caption>
          <thead><tr><th scope="col">시기</th>{NUTRIENTS.map(([, name]) => <th key={name} scope="col">{name}</th>)}</tr></thead>
          <tbody>
            <tr><th scope="row">밑거름</th>{NUTRIENTS.map(([k]) => <td key={k}>{standard.amounts[`pre_Fert_${k}`]}</td>)}</tr>
            <tr><th scope="row">웃거름</th>{NUTRIENTS.map(([k]) => <td key={k}>{standard.amounts[`post_Fert_${k}`]}</td>)}</tr>
          </tbody>
        </table></div>
        <div className={styles.calc}>
          <label htmlFor={`fert-area-${farmId}`}>내 밭 면적</label>
          <div className={styles.inputs}>
            <input id={`fert-area-${farmId}`} inputMode="decimal" value={area} onChange={(event) => setArea(event.target.value)} />
            <select aria-label="면적 단위" value={unit} onChange={(event) => setUnit(event.target.value as AreaUnit)}>
              {(Object.keys(AREA_UNITS) as AreaUnit[]).map((key) => <option key={key} value={key}>{AREA_UNITS[key].label}</option>)}
            </select>
          </div>
          {size > 0 ? <ul className={styles.sum}>{NUTRIENTS.map(([k, name]) => {
            const total = [forArea(standard.amounts[`pre_Fert_${k}`], size, unit), forArea(standard.amounts[`post_Fert_${k}`], size, unit)];
            return <li key={k}><span>{name}</span><b>{total[0] ?? "—"} + {total[1] ?? "—"} kg</b></li>;
          })}</ul> : <p className="hint">면적을 숫자로 적어 주세요.</p>}
          <p className="hint">밑거름 + 웃거름 성분량을 면적에 맞춰 곱했어요. 비료 제품의 양은 포대에 적힌 성분 함량(%)에 따라 달라요.</p>
        </div>
      </div>
      <p className="hint">출처: {standard.source} · 작물코드 {standard.crop_code} · 받은 시각 {time(standard.fetched_at)}</p>
    </div> : <p className="hint">이 작물의 표준 사용량을 아직 불러오지 못했어요. 잠시 후 다시 열어 주세요.</p>}

    <div className={styles.block}>
      <h4>내 밭 토양검정</h4>
      {data.parcel ? <Parcel data={data} canWrite={canWrite} busy={busy}
        onFetch={() => act(async () => {
          await api(`${base}/soil-test`, { method: "POST" });
          await load();
        })}
        onForget={() => act(async () => { await api(`${base}/parcel`, { method: "DELETE" }); await load(); })} />
        : canWrite ? <ChooseLot base={base} busy={busy} onSaved={load} act={act} />
          : <p className="hint">토양검정 값은 ‘내 밭’에서 밭 지번을 확인하고 동의한 뒤에 볼 수 있어요.</p>}
      {data.prescription.reason && <p className="hint">{data.prescription.reason}</p>}
    </div>
  </section>;
}

function Parcel({ data, canWrite, busy, onFetch, onForget }: {
  data: Fertilizer; canWrite: boolean; busy: boolean; onFetch: () => void; onForget: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const test = data.soil_test;
  const latest = test?.exams[0];
  return <>
    <p>밭 지번: <b>{data.parcel!.jibun}</b><br /><span className="hint">동의한 시각 {time(data.parcel!.consented_at)}</span></p>
    {canWrite && <div className={styles.actions}>
      <button type="button" disabled={busy} onClick={onFetch}>{test ? "토양검정 다시 조회" : "토양검정 결과 조회"}</button>
      {asking ? <span className={styles.confirm}>지번과 받아 둔 검정 결과를 지울까요?
        <button type="button" className={styles.secondary} disabled={busy} onClick={() => { setAsking(false); onForget(); }}>지우기</button>
        <button type="button" className={styles.secondary} onClick={() => setAsking(false)}>그대로 두기</button></span>
        : <button type="button" className={styles.secondary} disabled={busy} onClick={() => setAsking(true)}>지번 지우기</button>}
    </div>}
    {!test ? <p className="hint">아직 조회하지 않았어요.</p>
      : !latest ? <p className="hint">이 필지에는 토양검정 기록이 없어요({time(test.fetched_at)} 조회). 시군 농업기술센터에 흙을 맡기면 무료로 검정하고 비료사용처방서를 받을 수 있어요.</p>
        : <>
          <div className={styles.scroll}><table className={styles.table}>
            <caption>{examDay(latest.Exam_Day)} 검정 · 측정값 그대로</caption>
            <tbody>{Object.entries(test.fields).map(([name, field]) =>
              <tr key={name}><th scope="row">{field.label}</th><td>{latest[name] || "—"}{latest[name] && field.unit ? ` ${field.unit}` : ""}</td></tr>)}</tbody>
          </table></div>
          {test.prescription && <Prescribed rx={test.prescription} />}
          {test.exams.length > 1 && <p className="hint">이전 검정 {test.exams.length - 1}건: {test.exams.slice(1).map((exam) => examDay(exam.Exam_Day)).join(", ")}</p>}
          <p className="hint">적정 범위 판정은 하지 않아요(검증된 기준 연결 전). 단위는 토양검정에서 쓰는 표준 단위로 표시했어요. 출처: {test.source} · 조회 {time(test.fetched_at)}</p>
        </>}
  </>;
}

function ChooseLot({ base, busy, onSaved, act }: {
  base: string; busy: boolean; onSaved: () => Promise<void>; act: (work: () => Promise<void>) => Promise<void>;
}) {
  const [query, setQuery] = useState("");
  const [lots, setLots] = useState<Lot[] | null>(null);
  const [picked, setPicked] = useState("");
  const [mine, setMine] = useState(false);
  const [agree, setAgree] = useState(false);

  const search = (event: FormEvent) => {
    event.preventDefault();
    void act(async () => {
      const found = await api<Lot[]>(`${base}/parcel-search`, { method: "POST", body: JSON.stringify({ query }) });
      setLots(found); setPicked(found[0]?.selection_token ?? "");
    });
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    void act(async () => {
      await api(`${base}/parcel`, { method: "PATCH", body: JSON.stringify({ selection_token: picked, is_my_field: true, agree_to_send: true }) });
      await onSaved();
    });
  };
  return <>
    <p className="hint">밭의 지번(예: ○○면 ○○리 123-4)으로 농촌진흥청 토양검정 기록을 찾아요. 농업기술센터에서 검정한 밭만 결과가 있어요.</p>
    <form onSubmit={search} className={styles.search}>
      <label className="visually-hidden" htmlFor="fert-lot">밭 지번 주소</label>
      <input id="fert-lot" value={query} minLength={5} maxLength={200} required placeholder="예: 완주군 이서면 용서리 672-12" onChange={(event) => setQuery(event.target.value)} />
      <button type="submit" disabled={busy}>지번 찾기</button>
    </form>
    {lots && (lots.length === 0 ? <p className="hint">지번이 있는 주소를 찾지 못했어요. 도로명 대신 ○○리 번지로 적어 주세요.</p>
      : <form onSubmit={save} className={styles.consent}>
        <fieldset><legend>이 지번이 밭인가요?</legend>
          {lots.map((lot) => <label key={lot.selection_token} className={styles.radio}>
            <input type="radio" name="lot" checked={picked === lot.selection_token} onChange={() => setPicked(lot.selection_token)} />{lot.jibun}</label>)}
        </fieldset>
        <label className={styles.check}><input type="checkbox" checked={mine} onChange={(event) => setMine(event.target.checked)} />이 지번이 내가 경작하는 밭이 맞아요.</label>
        <label className={styles.check}><input type="checkbox" checked={agree} onChange={(event) => setAgree(event.target.checked)} />
          비료 처방을 찾으려고 이 밭의 지번(필지번호)을 농촌진흥청 토양 정보 서비스에 보내는 데 동의해요. 지번은 서버에만 저장하고 화면에는 주소만 보여요. AI에는 보내지 않아요. 내가 경작하는 밭만 조회하고, 여기서 언제든 지울 수 있어요.</label>
        <button type="submit" disabled={busy || !picked || !mine || !agree}>동의하고 저장</button>
      </form>)}
  </>;
}

function Prescribed({ rx }: { rx: NonNullable<NonNullable<Fertilizer["soil_test"]>["prescription"]> }) {
  return <div className={styles.rx}>
    <h4>내 밭 비료 처방 <span className={styles.tag}>토양검정 기반</span></h4>
    <div className={styles.scroll}><table className={styles.table}>
      <caption>{rx.crop_name} · 10a당 성분량 · kg</caption>
      <thead><tr><th scope="col">시기</th>{NUTRIENTS.map(([, name]) => <th key={name} scope="col">{name}</th>)}</tr></thead>
      <tbody>
        <tr><th scope="row">밑거름</th>{NUTRIENTS.map(([k]) => <td key={k}>{rx.amounts[`pre_Fert_${k}`]}</td>)}</tr>
        <tr><th scope="row">웃거름</th>{NUTRIENTS.map(([k]) => <td key={k}>{rx.amounts[`post_Fert_${k}`]}</td>)}</tr>
      </tbody>
    </table></div>
    <div className={styles.scroll}><table className={styles.table}>
      <caption>밑거름 퇴비 · 10a당 kg · 쓰는 퇴비 종류의 양을 보세요</caption>
      <tbody>{COMPOST.map(([key, name]) => <tr key={key}><th scope="row">{name}</th><td>{rx.compost[key] || "—"}</td></tr>)}</tbody>
    </table></div>
    <p className="hint">처방서 값을 그대로 보여 드려요. 출처: {rx.source} · 처방 작물코드 {rx.crop_code}</p>
  </div>;
}
