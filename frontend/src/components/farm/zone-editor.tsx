"use client";

import { type PointerEvent, useRef, useState } from "react";
import { CROP_BY_CODE, CROPS, CropIcon, cropLabel } from "@/components/farm/crops";
import { FIELD, type Zone } from "@/components/farm/use-layout";
import { firstOverlap, hasOverlap } from "@/lib/zones";
import styles from "./editors.module.css";

const CELL = 10;
const W = FIELD.columns * CELL;
const H = FIELD.rows * CELL;

type Point = { x: number; y: number };

/**
 * Draw rectangles on one rectangular field and choose a crop for each. Changes stay local until
 * "구역 저장", which appends a new layout version on the server.
 */
export function ZoneEditor({ initial, readOnly, onSave }: {
  initial: Zone[]; readOnly: boolean; onSave: (zones: Zone[]) => Promise<unknown>;
}) {
  const [zones, setZones] = useState<Zone[]>(initial);
  const [pick, setPick] = useState("pepper");
  const [selected, setSelected] = useState(-1);
  const [draft, setDraft] = useState<{ a: Point; b: Point } | null>(null);
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const svgRef = useRef<SVGSVGElement>(null);

  function cell(event: PointerEvent): Point {
    const box = svgRef.current!.getBoundingClientRect();
    const clamp = (value: number, max: number) => Math.max(0, Math.min(max, value));
    return {
      x: clamp(Math.round((event.clientX - box.left) / box.width * FIELD.columns), FIELD.columns),
      y: clamp(Math.round((event.clientY - box.top) / box.height * FIELD.rows), FIELD.rows),
    };
  }
  function change(next: Zone[]) { setZones(next); setDirty(true); setMessage(""); }

  function up(event: PointerEvent) {
    if (!draft) return;
    const end = cell(event);
    const x = Math.min(draft.a.x, end.x), y = Math.min(draft.a.y, end.y);
    const w = Math.abs(end.x - draft.a.x), h = Math.abs(end.y - draft.a.y);
    setDraft(null);
    if (w >= 2 && h >= 2) {
      if (zones.length >= 40) { setError("구역은 40개까지 그릴 수 있어요."); return; }
      const hit = firstOverlap(zones, { x, y, w, h });
      if (hit !== -1) { setError(`${cropLabel(zones[hit].crop)} 구역과 겹쳐요. 빈 곳에 그려 주세요.`); setSelected(hit); return; }
      setError("");
      change([...zones, { crop: pick, x, y, w, h }]); setSelected(zones.length);
      return;
    }
    // A tap selects the top-most zone under the finger.
    const tapX = draft.a.x + .5, tapY = draft.a.y + .5;
    let hit = -1;
    zones.forEach((zone, index) => { if (tapX >= zone.x && tapX <= zone.x + zone.w && tapY >= zone.y && tapY <= zone.y + zone.h) hit = index; });
    setSelected(hit);
  }

  const overlapping = hasOverlap(zones);
  async function save() {
    if (overlapping) { setError("겹친 구역이 있어요. 겹친 구역을 지우고 다시 그려 주세요."); return; }
    setBusy(true); setError(""); setMessage("");
    try { await onSave(zones); setDirty(false); setMessage("밭 구역을 저장했어요. 이전 구조도 이력으로 남아요."); }
    catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  }

  const area: Record<string, number> = {};
  zones.forEach((zone) => { area[zone.crop] = (area[zone.crop] || 0) + zone.w * zone.h; });
  const full = FIELD.columns * FIELD.rows;
  const rect = draft && {
    x: Math.min(draft.a.x, draft.b.x) * CELL, y: Math.min(draft.a.y, draft.b.y) * CELL,
    w: Math.abs(draft.b.x - draft.a.x) * CELL, h: Math.abs(draft.b.y - draft.a.y) * CELL,
  };

  return <div className={styles.editor}>
    {!readOnly && <>
      <div className={styles.crops} role="group" aria-label="그릴 작물">
        {CROPS.map((crop) => <button type="button" key={crop.code} aria-pressed={pick === crop.code} onClick={() => { setPick(crop.code); setSelected(-1); }}>
          <CropIcon code={crop.code} size={26} />{crop.label}
        </button>)}
      </div>
      <p className="hint">밭 위를 끌어서 <b>{cropLabel(pick)}</b> 구역을 그려요. 그린 구역을 누르면 바꾸거나 지울 수 있어요.</p>
    </>}
    <svg ref={svgRef} className={styles.map} viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`내 밭 구역 지도, 구역 ${zones.length}개`}
      onPointerDown={readOnly ? undefined : (event) => { const at = cell(event); svgRef.current?.setPointerCapture(event.pointerId); setDraft({ a: at, b: at }); }}
      onPointerMove={readOnly ? undefined : (event) => { if (draft) setDraft({ ...draft, b: cell(event) }); }}
      onPointerUp={readOnly ? undefined : up}>
      <rect width={W} height={H} fill="#9a6f49" />
      {Array.from({ length: FIELD.rows / 2 - 1 }, (_, index) => <line key={index} x1="0" x2={W} y1={(index + 1) * 20} y2={(index + 1) * 20} stroke="#7a5536" strokeWidth="2" />)}
      {zones.map((zone, index) => <g key={index}>
        <rect x={zone.x * CELL} y={zone.y * CELL} width={zone.w * CELL} height={zone.h * CELL} rx="8" fill={`url(#crop-pattern-${CROP_BY_CODE[zone.crop] ? zone.crop : "pepper"})`} />
        <rect x={zone.x * CELL} y={zone.y * CELL} width={zone.w * CELL} height={zone.h * CELL} rx="8" fill="none"
          stroke={index === selected ? "#f4d35e" : "rgba(255,255,255,.35)"} strokeWidth={index === selected ? 3 : 1.5} strokeDasharray={index === selected ? "6 4" : undefined} />
        <rect x={zone.x * CELL + 4} y={zone.y * CELL + 4} width={cropLabel(zone.crop).length * 8 + 10} height="13" rx="6.5" fill="rgba(255,255,255,.6)" />
        <text x={zone.x * CELL + 9} y={zone.y * CELL + 13.6} fontSize="8" fontWeight="700" fill="#1f3324">{cropLabel(zone.crop)}</text>
      </g>)}
      {rect && <rect x={rect.x} y={rect.y} width={rect.w} height={rect.h} rx="8" fill="rgba(244,211,94,.35)" stroke="#f4d35e" strokeWidth="2" strokeDasharray="6 4" />}
    </svg>
    {!readOnly && selected >= 0 && zones[selected] && <div className={styles.zbar}>
      <b>선택한 구역</b>
      {CROPS.map((crop) => <button type="button" key={crop.code} aria-pressed={zones[selected].crop === crop.code}
        onClick={() => change(zones.map((zone, index) => index === selected ? { ...zone, crop: crop.code } : zone))}>{crop.label}</button>)}
      <button type="button" className={styles.delete} onClick={() => { change(zones.filter((_, index) => index !== selected)); setSelected(-1); }}>지우기</button>
    </div>}
    <div className={styles.mix} aria-hidden="true">{Object.entries(area).map(([crop, value]) =>
      <div key={crop} style={{ width: `${value / full * 100}%`, background: CROP_BY_CODE[crop]?.color || "#999" }} />)}</div>
    <p className="hint">{Object.entries(area).map(([crop, value]) => `${cropLabel(crop)} ${Math.round(value / full * 100)}%`).join(" · ") || "아직 심은 구역이 없어요"}
      {" "}· 구역은 서로 겹치지 않게 그려요. 꾸미기 그림이며 실제 면적이 아니에요.</p>
    {overlapping && <p className="hint">이전에 저장한 구역 중 겹친 곳이 있어요. 겹친 구역을 지우고 다시 그려 주세요.</p>}
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
    {!readOnly && <button type="button" disabled={busy || !dirty} onClick={() => void save()}>{busy ? "저장 중" : "구역 저장"}</button>}
    {readOnly && <p className="hint">체험 계정은 구역을 볼 수만 있어요.</p>}
  </div>;
}
