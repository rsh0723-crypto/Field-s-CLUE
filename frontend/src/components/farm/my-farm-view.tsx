"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { useCanWrite } from "@/components/demo-access";
import { type Action, hasSavedLook, saveLook, useLook } from "@/components/farm/character";
import { CharacterEditor } from "@/components/farm/character-editor";
import { cropLabel } from "@/components/farm/crops";
import { FarmScene } from "@/components/farm/farm-scene";
import { mainCrop, useLayout } from "@/components/farm/use-layout";
import { ZoneEditor } from "@/components/farm/zone-editor";
import { seoulToday } from "@/components/record/record-panel";
import { api } from "@/lib/api";
import styles from "./my-farm-view.module.css";

type Panel = "character" | "zones" | "info";
const LOOP: [Action, number][] = [["walk", 3500], ["water", 3000], ["walk", 3500], ["harvest", 3000]];
const noop = () => () => {};

/** My Farm: the farmer walks, waters and harvests in the farm the user drew; pencils open editors. */
export function MyFarmView({ farmId, farmName, info }: { farmId: string; farmName: string; info: React.ReactNode }) {
  const canWrite = useCanWrite();
  const look = useLook();
  const lookSaved = useSyncExternalStore(noop, hasSavedLook, () => true);
  const { layout, loaded, error, save } = useLayout(farmId);
  const [action, setAction] = useState<Action>("walk");
  const [manual, setManual] = useState<Action | null>(null);
  const [harvested, setHarvested] = useState(0);
  const [askWater, setAskWater] = useState(false);
  const [note, setNote] = useState("");
  const [open, setOpen] = useState<Panel | null>(null);
  const [step, setStep] = useState(0);
  const [skipped, setSkipped] = useState(false);
  const [draftLook, setDraftLook] = useState(look);
  const panels = useRef<Record<Panel, HTMLElement | null>>({ character: null, zones: null, info: null });
  const crop = cropLabel(mainCrop(layout?.zones));

  // Automatic moments: walk → water → walk → harvest. A button press plays that moment once.
  useEffect(() => {
    if (open) return;
    let index = 0;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      const [next, ms] = manual ? [manual, 3000] as [Action, number] : LOOP[index % LOOP.length];
      setAction(next);
      if (next === "harvest") setHarvested((value) => value + 1);
      if (next === "water" && canWrite) setAskWater(true);
      timer = setTimeout(() => { if (manual) setManual(null); else { index += 1; tick(); } }, ms);
    };
    timer = setTimeout(tick, 0);
    return () => clearTimeout(timer);
  }, [open, manual, canWrite]);

  function edit(panel: Panel) {
    setOpen(panel);
    requestAnimationFrame(() => panels.current[panel]?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }

  async function recordWater() {
    setAskWater(false);
    try {
      await api(`/farms/${farmId}/records`, { method: "POST", body: JSON.stringify({
        recorded_on: seoulToday(), kind: "watering", notes: "My Farm에서 남긴 물주기 기록", status: "done",
      }) });
      setNote("Record에 물주기를 남겼어요.");
    } catch (failure) { setNote((failure as Error).message); }
  }

  const firstVisit = canWrite && loaded && !error && !layout && !lookSaved && !skipped;
  const bubble = action === "water" ? "물 주는 중" : action === "harvest" ? `${crop} 수확!` : note || undefined;

  if (firstVisit) return <section className={styles.onboard} aria-labelledby="onboard-title">
    <div className={styles.steps} aria-hidden="true">{[1, 2].map((value) => <i key={value} className={step >= value - 1 ? styles.on : ""} />)}</div>
    {step === 0 ? <>
      <p className={styles.stepLabel}>1/2 · 나 꾸미기</p>
      <h2 id="onboard-title">밭을 걸어 다닐 나를 꾸며 주세요</h2>
      <CharacterEditor value={draftLook} onChange={setDraftLook} />
      <button type="button" onClick={() => { setStep(1); }}>다음</button>
    </> : <>
      <p className={styles.stepLabel}>2/2 · 밭 꾸미기</p>
      <h2 id="onboard-title">{farmName}에 무엇을 심었나요?</h2>
      <ZoneEditor initial={[]} readOnly={false} onSave={async (zones) => { await save(zones); saveLook(draftLook); setSkipped(true); window.scrollTo({ top: 0 }); }} />
      <button type="button" className={styles.secondary} onClick={() => { saveLook(draftLook); setSkipped(true); window.scrollTo({ top: 0 }); }}>나중에 꾸밀게요</button>
    </>}
    <p className="hint">밭 위치는 아래 &lsquo;밭 정보&rsquo;에서 주소로 찾을 수 있어요.</p>
  </section>;

  return <>
    <div className={styles.stage}>
      <FarmScene zones={layout?.zones} action={open ? "idle" : action} bubble={open ? undefined : bubble} still={Boolean(open)} />
    </div>
    <section className={styles.hud} aria-label="내 밭">
      <div className={styles.hudHead}>
        <div><strong>{farmName}</strong><p className="hint">{layout?.zones.length ? `${crop} 외 ${new Set(layout.zones.map((zone) => zone.crop)).size - 1}종 · 구역 ${layout.zones.length}개` : "아직 꾸민 구역이 없어요"}</p></div>
        <span className="chip chip-synthetic" title="캐릭터 연출이며 실제 수확 기록이 아니에요">오늘 수확 {harvested}</span>
      </div>
      {askWater && <div className={styles.toast}><span>실제로도 물 줬나요?</span>
        <button type="button" onClick={() => void recordWater()}>기록하기</button>
        <button type="button" className={styles.close} aria-label="닫기" onClick={() => setAskWater(false)}>×</button></div>}
      <div className={styles.acts}>
        <button type="button" onClick={() => setManual("water")}>물 주기</button>
        <button type="button" className={styles.secondary} onClick={() => setManual("harvest")}>수확하기</button>
      </div>
      <div className={styles.edits}>
        {([["character", "나"], ["zones", "밭"], ["info", "정보"]] as [Panel, string][]).map(([panel, label]) =>
          <button type="button" key={panel} className={styles.edit} aria-label={`${label} 바꾸기`} onClick={() => edit(panel)}>
            <span className={styles.pen} aria-hidden="true">✎</span>{label}
          </button>)}
      </div>
      <p className="hint">수확·물 주기 장면은 캐릭터 연출이에요. 실제 기록은 &lsquo;기록하기&rsquo;를 눌렀을 때만 남아요.</p>
    </section>

    <details className={styles.panel} open={open === "character"} ref={(node) => { panels.current.character = node; }}
      onToggle={(event) => { if ((event.currentTarget as HTMLDetailsElement).open) setOpen("character"); else if (open === "character") setOpen(null); }}>
      <summary>나 꾸미기</summary><CharacterEditor />
    </details>
    <details className={styles.panel} open={open === "zones"} ref={(node) => { panels.current.zones = node; }}
      onToggle={(event) => { if ((event.currentTarget as HTMLDetailsElement).open) setOpen("zones"); else if (open === "zones") setOpen(null); }}>
      <summary>밭 꾸미기</summary>
      {error ? <p role="alert">{error}</p> : loaded ? <ZoneEditor key={layout?.version ?? 0} initial={layout?.zones ?? []} readOnly={!canWrite} onSave={save} /> : <p role="status">불러오는 중이에요.</p>}
    </details>
    <details className={styles.panel} open={open === "info"} ref={(node) => { panels.current.info = node; }}
      onToggle={(event) => { if ((event.currentTarget as HTMLDetailsElement).open) setOpen("info"); else if (open === "info") setOpen(null); }}>
      <summary>밭 정보 · 위치 · 토양</summary>{info}
    </details>
  </>;
}
