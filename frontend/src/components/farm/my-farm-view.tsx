"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useFarms } from "@/components/app/farm-context";
import { useCanWrite, useDemoAccount } from "@/components/demo-access";
import { type Action } from "@/components/farm/character";
import { AlertSettings } from "@/components/farm/alert-settings";
import { CharacterEditor } from "@/components/farm/character-editor";
import { cropLabel } from "@/components/farm/crops";
import { FarmScene } from "@/components/farm/farm-scene";
import { FarmSetup } from "@/components/farm/farm-setup";
import { mainCrop, useLayout } from "@/components/farm/use-layout";
import { ZoneEditor } from "@/components/farm/zone-editor";
import styles from "./my-farm-view.module.css";

type Panel = "character" | "zones" | "alerts" | "info";
const PANELS: [Panel, string, string][] = [
  ["character", "나", "나 꾸미기"], ["zones", "밭", "밭 꾸미기"], ["alerts", "알림", "알림 설정"], ["info", "정보", "밭 정보 · 위치 · 토양"],
];
const LOOP: [Action, number][] = [["walk", 3500], ["water", 3000], ["walk", 3500], ["harvest", 3000]];
const isPanel = (value: string | null): value is Panel => PANELS.some(([key]) => key === value);

/**
 * My Farm: the farmer walking the farm comes first. 나·밭·알림·정보 open one panel at a time below it.
 * A visitor without an own farm registers one inside 밭, then lands on decorating that farm.
 */
export function MyFarmView({ farmId, farmName, info }: { farmId: string; farmName: string; info: React.ReactNode }) {
  const canWrite = useCanWrite();
  const { role } = useDemoAccount();
  const { farms } = useFarms();
  const router = useRouter();
  const params = useSearchParams();
  const { layout, loaded, error, save } = useLayout(farmId);
  const [action, setAction] = useState<Action>("walk");
  const [manual, setManualAction] = useState<Action | null>(null);
  // Each press replays the moment, even when the same button is pressed again mid-way.
  const [presses, setPresses] = useState(0);
  const setManual = (next: Action) => { setManualAction(next); setPresses((n) => n + 1); };
  const requested = params.get("panel");
  const [open, setOpen] = useState<Panel | null>(isPanel(requested) ? requested : null);
  // A new ?panel= (e.g. after registering a farm) opens that panel; adjusting state during render.
  const [seen, setSeen] = useState(requested);
  if (requested !== seen) { setSeen(requested); setOpen(isPanel(requested) ? requested : null); }
  const panelRef = useRef<HTMLElement | null>(null);
  const crop = cropLabel(mainCrop(layout?.zones));
  const needsOwnFarm = role === "visitor" && !farms.some((farm) => farm.shared === false && farm.editable);

  // Automatic moments keep playing while the app is open, editors included:
  // walk → water → walk → harvest. A button press plays that moment once. Nothing is recorded.
  useEffect(() => {
    let index = 0;
    let timer: ReturnType<typeof setTimeout>;
    const tick = () => {
      const [next, ms] = manual ? [manual, 3000] as [Action, number] : LOOP[index % LOOP.length];
      setAction(next);
      timer = setTimeout(() => { if (manual) setManualAction(null); else { index += 1; tick(); } }, ms);
    };
    timer = setTimeout(tick, 0);
    return () => clearTimeout(timer);
  }, [manual, presses]);

  // After a farm is registered (?panel=zones), bring the opened panel into view.
  useEffect(() => {
    if (seen !== "zones") return;
    const timer = setTimeout(() => panelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 300);
    return () => clearTimeout(timer);
  }, [seen]);

  function show(panel: Panel | null) {
    setOpen(panel);
    if (panel) requestAnimationFrame(() => panelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }

  // The harvest bubble names the plant next to the farmer; FarmScene picks it.
  const bubble = action === "water" ? "물 주는 중" : undefined;
  const title = PANELS.find(([key]) => key === open)?.[2];

  return <>
    <div className={styles.stage}>
      <FarmScene zones={layout?.zones} action={action} bubble={bubble} moment={presses} />
    </div>
    <section className={styles.hud} aria-label="내 밭">
      <div className={styles.hudHead}>
        <div><strong>{farmName}</strong><p className="hint">{layout?.zones.length ? `${crop} 외 ${new Set(layout.zones.map((zone) => zone.crop)).size - 1}종 · 구역 ${layout.zones.length}개` : "아직 꾸민 구역이 없어요"}</p></div>
      </div>
      <div className={styles.acts}>
        <button type="button" onClick={() => setManual("water")}>물 주기</button>
        <button type="button" className={styles.secondary} onClick={() => setManual("harvest")}>수확하기</button>
      </div>
      <div className={styles.edits} role="group" aria-label="꾸미기와 설정">
        {PANELS.map(([panel, label, full]) =>
          <button type="button" key={panel} className={styles.edit} aria-pressed={open === panel} aria-label={full}
            onClick={() => show(open === panel ? null : panel)}>
            <span className={styles.pen} aria-hidden="true">✎</span>{label}
          </button>)}
      </div>
      <p className="hint">물 주기·수확하기는 캐릭터를 움직이는 놀이예요. 기록으로 남지 않아요.</p>
    </section>

    {open && <section className={styles.panel} ref={panelRef} aria-label={title}>
      <div className={styles.panelHead}>
        <h2>{title}</h2>
        <button type="button" className={styles.close} aria-label="닫기" onClick={() => show(null)}>✕</button>
      </div>
      {open === "character" && <>
        <CharacterEditor />
        <button type="button" onClick={() => show("zones")}>다음: 밭 꾸미기</button>
      </>}
      {open === "zones" && (needsOwnFarm ? <>
        <p className="hint">공용 예시 밭은 둘러보기만 할 수 있어요. 내 밭을 등록하면 바로 꾸밀 수 있어요.</p>
        <FarmSetup formOnly onCreated={() => router.replace("/farm?panel=zones")} />
      </> : error ? <p role="alert">{error}</p> : loaded
        ? <ZoneEditor key={layout?.version ?? 0} initial={layout?.zones ?? []} readOnly={!canWrite} onSave={save} />
        : <p role="status">불러오는 중이에요.</p>)}
      {open === "alerts" && <AlertSettings farmId={farmId} />}
      {open === "info" && info}
    </section>}
  </>;
}
