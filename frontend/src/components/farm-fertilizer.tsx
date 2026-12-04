"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useCanWrite } from "@/components/demo-access";
import { api } from "@/lib/api";
import { RegionalSoil } from "@/components/farm-soil";
import { AREA_UNITS, type AreaUnit, type Amounts as AmountsType, COMPOST, type Fertilizer, type Lot, type Prescription, examDay, forArea } from "@/lib/fertilizer";
import styles from "./farm-fertilizer.module.css";

const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });
const NUTRIENTS: ["N" | "P" | "K", string][] = [["N", "질소"], ["P", "인산"], ["K", "칼리"]];

/**
 * Fertilizer guidance (docs/soil-fertilizer.md), answer first: the amounts for this field's area,
 * from the field's own soil-test prescription when there is one, otherwise the crop's official
 * standard. Official per-10a values, the soil test and regional statistics sit in folds. Nothing is
 * recommended or chosen here; values are shown as given, with source and time.
 */
export function FarmFertilizer({ farmId, farmName }: { farmId: string; farmName: string }) {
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
    <h3 id="fert-title">비료</h3>
    {error ? <p role="alert">{error}</p> : <p className="hint">비료 정보를 불러오는 중이에요.</p>}
  </section>;

  const standard = data.standard;
  const rx = data.soil_test?.prescription ?? null;
  // The field's own prescription wins; before a soil test the official standard fills the same spot.
  const shown = rx ? { amounts: rx.amounts, source: rx.source } : standard;
  const size = Number(area);
  const unitLabel = AREA_UNITS[unit].label;
  return <section className={styles.card} aria-labelledby="fert-title">
    <div className={styles.head}>
      <h3 id="fert-title">{data.crop} 비료</h3>
      {data.variants.length > 1 && <div className={styles.variant} role="group" aria-label="이 밭의 재배 방식">
        {data.variants.map((name) => <button type="button" key={name} aria-pressed={data.variant === name}
          className={data.variant === name ? styles.on : styles.secondary} disabled={busy || (!canWrite && data.variant !== name)}
          onClick={() => canWrite && data.variant !== name && act(async () => {
            // Saved on the farm (밭 정보): standard amounts and the parcel prescription follow it.
            await api(`/farms/${farmId}/cultivation`, { method: "PATCH", body: JSON.stringify({ cultivation: name }) });
            setReload((count) => count + 1);
          })}>{name.replace("재배", "")}</button>)}
      </div>}
    </div>
    {error && <p role="alert" className={styles.error}>{error}</p>}

    {shown ? <>
      <p className={styles.lead}><b>내 밭 {size > 0 ? size.toLocaleString("ko-KR") : "—"}{unitLabel}에 줄 양</b> · 성분량 kg
        {" "}<span className={styles.chip}>{rx ? "내 밭 흙 검사 기반" : "흙 검사 전 표준량"}</span></p>
      {size > 0 ? <BigAmounts amounts={shown.amounts} size={size} unit={unit} />
        : <p className="hint">면적을 숫자로 적어 주세요.</p>}
      <div className={styles.area}>
        <label htmlFor={`fert-area-${farmId}`}>면적</label>
        <input id={`fert-area-${farmId}`} inputMode="decimal" value={area} onChange={(event) => setArea(event.target.value)} />
        <select aria-label="면적 단위" value={unit} onChange={(event) => setUnit(event.target.value as AreaUnit)}>
          {(Object.keys(AREA_UNITS) as AreaUnit[]).map((key) => <option key={key} value={key}>{AREA_UNITS[key].label}</option>)}
        </select>
        <span className="hint">바꾸면 바로 다시 계산해요</span>
      </div>
      <p className={styles.help}><b>처음이세요?</b> 성분량은 비료 포대 무게가 아니라 그 안의 질소·인산·칼리 양이에요.
        포대에 적힌 함량(%)으로 나누면 포대 양이 돼요. 예: 질소 2kg ÷ 20% = 10kg.</p>
    </> : <p className="hint">이 작물의 표준 사용량을 아직 불러오지 못했어요. 잠시 후 다시 열어 주세요.</p>}

    {rx && <Compost rx={rx} size={size} unit={unit} />}

    <details className={styles.fold}>
      <summary><span>{soilTitle(data)}</span><span className={styles.peek}>{soilPeek(data, canWrite)}</span></summary>
      <div className={styles.foldBody}>
        {data.parcel ? <Parcel data={data} canWrite={canWrite} busy={busy}
          onFetch={() => act(async () => {
            await api(`${base}/soil-test`, { method: "POST" });
            await load();
          })}
          onForget={() => act(async () => { await api(`${base}/parcel`, { method: "DELETE" }); await load(); })} />
          : canWrite ? <ChooseLot base={base} busy={busy} onSaved={load} act={act} />
            : <p className="hint">흙 검사 값은 밭 주인이 지번을 확인하고 동의한 뒤에 볼 수 있어요.</p>}
        {data.prescription.reason && <p className="hint">{data.prescription.reason}</p>}
      </div>
    </details>

    {standard && <details className={styles.fold}>
      <summary><span>{rx ? "흙 검사 전 표준량과 비교" : "공식 표준량 원래 값"}</span><span className={styles.peek}>10a당</span></summary>
      <div className={styles.foldBody}>
        {rx && <Amounts caption={`내 밭 처방 · ${rx.crop_name} · 10a(약 302평)당 성분량 kg`} amounts={rx.amounts} />}
        <Amounts caption={`흙 검사 전 표준량 · ${standard.crop_name} · 10a(약 302평)당 성분량 kg`} amounts={standard.amounts} />
        <p className="hint">출처: {standard.source} · 작물코드 {standard.crop_code}{rx ? ` · 처방 작물코드 ${rx.crop_code}` : ""} · 받은 시각 {time(standard.fetched_at)}</p>
      </div>
    </details>}

    <RegionalSoil farmId={farmId} farmName={farmName} />

    <p className={styles.source}>{data.notice}{shown ? ` 출처: ${shown.source} · 값 그대로` : ""}</p>
  </section>;
}

function soilTitle(data: Fertilizer) {
  const latest = data.soil_test?.exams[0];
  if (!data.parcel) return "내 밭 흙 검사 · 처방 받기";
  if (latest) return `내 밭 흙 검사 · ${examDay(latest.Exam_Day)}`;
  return "내 밭 흙 검사";
}

function soilPeek(data: Fertilizer, canWrite: boolean) {
  const test = data.soil_test;
  const latest = test?.exams[0];
  if (!data.parcel) return canWrite ? "지번 찾기" : "연결 전";
  if (!test) return "조회 전";
  if (!latest) return "기록 없음";
  const [name, field] = Object.entries(test.fields)[0] ?? [];
  return name && latest[name] ? `${field.label.replace(/\(.*\)/, "")} ${latest[name]}` : "검정 값";
}

function BigAmounts({ amounts, size, unit }: { amounts: AmountsType; size: number; unit: AreaUnit }) {
  return <div className={styles.big} role="table" aria-label="내 밭 면적에 줄 성분량 kg">
    <div role="row" className={styles.bigRow}><span role="columnheader" className={styles.bigLab}><span className="visually-hidden">시기</span></span>
      {NUTRIENTS.map(([, name]) => <small key={name} role="columnheader">{name}</small>)}</div>
    {([["pre", "밑거름", "심기 전"], ["post", "웃거름", "자랄 때"]] as const).map(([when, name, help]) =>
      <div role="row" key={when} className={styles.bigRow}>
        <span role="rowheader" className={styles.bigLab}>{name}<small>{help}</small></span>
        {NUTRIENTS.map(([k]) => <b role="cell" key={k}>{kg(forArea(amounts[`${when}_Fert_${k}`], size, unit))}</b>)}
      </div>)}
  </div>;
}

function Amounts({ caption, amounts }: { caption: string; amounts: AmountsType }) {
  return <div className={styles.scroll}><table className={styles.table}>
    <caption>{caption}</caption>
    <thead><tr><th scope="col">시기</th>{NUTRIENTS.map(([, name]) => <th key={name} scope="col">{name}</th>)}</tr></thead>
    <tbody>
      <tr><th scope="row">밑거름</th>{NUTRIENTS.map(([k]) => <td key={k}>{amounts[`pre_Fert_${k}`] || "—"}</td>)}</tr>
      <tr><th scope="row">웃거름</th>{NUTRIENTS.map(([k]) => <td key={k}>{amounts[`post_Fert_${k}`] || "—"}</td>)}</tr>
    </tbody>
  </table></div>;
}

function Compost({ rx, size, unit }: { rx: Prescription; size: number; unit: AreaUnit }) {
  const given = COMPOST.filter(([key]) => rx.compost[key]);
  if (!given.length) return null;
  const [firstKey, firstName] = given[0];
  return <details className={styles.fold}>
    <summary><span>퇴비(밑거름) · 한 가지만</span><span className={styles.peek}>{firstName.replace(" 퇴비", "")} {kg(forArea(rx.compost[firstKey], size, unit))} kg</span></summary>
    <div className={styles.foldBody}>
      <p className="hint">쓰는 퇴비 한 종류의 양만 보세요. 여러 종류를 더하지 않아요.</p>
      <ul className={styles.sum}>{given.map(([key, name]) => <li key={key}><span>{name}</span>
        <b>{kg(forArea(rx.compost[key], size, unit))} kg <small className="hint">(10a당 {rx.compost[key]})</small></b></li>)}</ul>
    </div>
  </details>;
}

const kg = (value: number | null) => value === null ? "—" : value.toLocaleString("ko-KR");

function Parcel({ data, canWrite, busy, onFetch, onForget }: {
  data: Fertilizer; canWrite: boolean; busy: boolean; onFetch: () => void; onForget: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const test = data.soil_test;
  const latest = test?.exams[0];
  return <>
    <p>밭 지번: <b>{data.parcel!.jibun}</b><br /><span className="hint">동의한 시각 {time(data.parcel!.consented_at)}</span></p>
    {canWrite && <div className={styles.actions}>
      <button type="button" disabled={busy} onClick={onFetch}>{test ? "흙 검사 다시 조회" : "흙 검사 결과 조회"}</button>
      {asking ? <span className={styles.confirm}>지번과 받아 둔 흙 검사 결과를 지울까요?
        <button type="button" className={styles.secondary} disabled={busy} onClick={() => { setAsking(false); onForget(); }}>지우기</button>
        <button type="button" className={styles.secondary} onClick={() => setAsking(false)}>그대로 두기</button></span>
        : <button type="button" className={styles.secondary} disabled={busy} onClick={() => setAsking(true)}>지번 지우기</button>}
    </div>}
    {!test ? <p className="hint">아직 조회하지 않았어요.</p>
      : !latest ? <p className="hint">이 필지에는 흙 검사(토양검정) 기록이 없어요({time(test.fetched_at)} 조회). 시군 농업기술센터에 흙을 맡기면 무료로 검정하고 비료사용처방서를 받을 수 있어요.</p>
        : <>
          <div className={styles.scroll}><table className={styles.table}>
            <caption>{examDay(latest.Exam_Day)} 검사 · 측정값 그대로</caption>
            <tbody>{Object.entries(test.fields).map(([name, field]) =>
              <tr key={name}><th scope="row">{field.label}</th><td>{latest[name] || "—"}{latest[name] && field.unit ? ` ${field.unit}` : ""}</td></tr>)}</tbody>
          </table></div>
          {test.exams.length > 1 && <p className="hint">이전 검사 {test.exams.length - 1}건: {test.exams.slice(1).map((exam) => examDay(exam.Exam_Day)).join(", ")}</p>}
          <p className="hint">적정 범위 판정은 하지 않아요(검증된 기준 연결 전). {test.prescription ? "위 ‘내 밭에 줄 양’이 이 검사의 비료사용처방이에요. " : ""}출처: {test.source} · 조회 {time(test.fetched_at)}</p>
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
    <p className="hint">밭 지번(예: ○○면 ○○리 123-4)으로 농촌진흥청 흙 검사 기록을 찾으면, 위 양이 내 밭 처방으로 바뀌어요. 농업기술센터에서 흙을 검사한 밭만 결과가 있어요.</p>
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
