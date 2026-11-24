"use client";

import { useSyncExternalStore } from "react";

// 자체 디자인 캐릭터(둥근 얼굴·모자·상의·멜빵바지). 색은 기기에만 저장하고 이력은 남기지 않는다.
export type Part = "cap" | "shirt" | "overall";
export type Look = Record<Part, string>;
export const PARTS: { key: Part; label: string }[] = [
  { key: "cap", label: "모자" }, { key: "shirt", label: "상의" }, { key: "overall", label: "멜빵바지" },
];
export const PALETTE: { name: string; value: string }[] = [
  { name: "잎 초록", value: "#2f5a35" }, { name: "양배추 연두", value: "#9cc86e" }, { name: "작업복 파랑", value: "#3b5fa0" },
  { name: "흙 갈색", value: "#6b4a2f" }, { name: "단서 노랑", value: "#e8b923" }, { name: "고추 빨강", value: "#c2412f" },
  { name: "크림", value: "#efe6cf" },
];
const DEFAULT_LOOK: Look = { cap: "#2f5a35", shirt: "#3b5fa0", overall: "#6b4a2f" };
const KEY = "fields-clue-look";
const listeners = new Set<() => void>();
let cached: { raw: string | null; look: Look } = { raw: null, look: DEFAULT_LOOK };

function read(): Look {
  let raw: string | null = null;
  try { raw = localStorage.getItem(KEY); } catch { return cached.look; }
  if (raw === cached.raw) return cached.look;
  let look = DEFAULT_LOOK;
  try {
    const parsed = JSON.parse(raw || "null") as Partial<Look> | null;
    const allowed = new Set(PALETTE.map((item) => item.value));
    if (parsed) look = Object.fromEntries(PARTS.map(({ key }) => [key, allowed.has(parsed[key] || "") ? parsed[key] : DEFAULT_LOOK[key]])) as Look;
  } catch { /* Keep defaults for unreadable values. */ }
  cached = { raw, look };
  return look;
}

export function saveLook(look: Look) {
  try { localStorage.setItem(KEY, JSON.stringify(look)); } catch { cached = { raw: cached.raw, look }; }
  listeners.forEach((listener) => listener());
}

export function hasSavedLook() {
  try { return localStorage.getItem(KEY) !== null; } catch { return false; }
}

export function useLook(): Look {
  return useSyncExternalStore((listener) => { listeners.add(listener); return () => listeners.delete(listener); },
    read, () => DEFAULT_LOOK);
}

export type Action = "walk" | "water" | "harvest" | "idle";

/** The farmer. `action` drives CSS classes defined by the parent (walk, water, harvest). */
export function Farmer({ look, width = 120, className, highlight, viewBox = "-14 0 88 96", harvest }: {
  look: Look; width?: number; className?: string; highlight?: Part; viewBox?: string; harvest?: string;
}) {
  const fill = (part: Part) => ({ fill: look[part], stroke: highlight === part ? "#f4d35e" : undefined, strokeWidth: highlight === part ? 2.2 : undefined });
  return <svg viewBox={viewBox} width={width} className={className} aria-hidden="true" focusable="false">
    <g data-part="basket"><path d="M-10 78h20l-3 12h-14z" fill="#c8964f" /><path d="M-10 78q10-10 20 0" stroke="#a8763a" strokeWidth="2" fill="none" /><path d="M-6 79q2-6 5 0M1 79q2-6 5 0" fill="#d63b2f" /></g>
    <g data-part="pop">{harvest && harvest !== "pepper"
      ? <use href={`#crop-${harvest}`} x="5" y="60" width="16" height="22" />
      : <path d="M14 70q-3 2-3 8q0 4 2 6q2-6 2-13z" fill="#d63b2f" />}</g>
    <g data-part="body">
      <g data-part="leg-l"><rect x="21" y="62" width="9" height="22" rx="4" style={fill("overall")} /><rect x="19" y="80" width="12" height="8" rx="4" fill="#3a2a1e" /></g>
      <g data-part="leg-r"><rect x="30" y="62" width="9" height="22" rx="4" style={fill("overall")} /><rect x="29" y="80" width="12" height="8" rx="4" fill="#3a2a1e" /></g>
      <g data-part="arm-l"><rect x="11" y="40" width="8" height="20" rx="4" style={fill("shirt")} /><circle cx="15" cy="61" r="4" fill="#f1c7a1" /></g>
      <rect x="16" y="38" width="28" height="28" rx="9" style={fill("shirt")} />
      <rect x="20" y="47" width="20" height="21" rx="4" style={fill("overall")} />
      <path d="M21 48L18 39M39 48L42 39" strokeWidth="3" strokeLinecap="round" style={{ stroke: look.overall }} />
      <circle cx="30" cy="55" r="4" fill="#fff" /><path d="M28 57q0-4 4-5q0 4-4 5z" fill="#2f5a35" />
      <g data-part="arm-r"><rect x="41" y="40" width="8" height="20" rx="4" style={fill("shirt")} /><circle cx="45" cy="61" r="4" fill="#f1c7a1" />
        <g data-part="can"><path d="M40 62h12v9a3 3 0 0 1-3 3h-6a3 3 0 0 1-3-3z" fill="#7fa7c9" /><path d="M52 64l9-6" stroke="#7fa7c9" strokeWidth="3" strokeLinecap="round" /><circle cx="62" cy="57.5" r="2.4" fill="#5f88ad" /></g>
        <g data-part="drops"><circle cx="64" cy="61" r="1.4" fill="#5fa8e0" /><circle cx="66" cy="60" r="1.4" fill="#5fa8e0" /><circle cx="62" cy="62" r="1.4" fill="#5fa8e0" /></g>
      </g>
      <circle cx="30" cy="25" r="13" fill="#f6d3b0" />
      <circle cx="25.5" cy="26" r="1.6" fill="#2a2a2a" /><circle cx="34.5" cy="26" r="1.6" fill="#2a2a2a" />
      <ellipse cx="22.5" cy="30" rx="2.4" ry="1.4" fill="#f2a7a0" opacity=".8" /><ellipse cx="37.5" cy="30" rx="2.4" ry="1.4" fill="#f2a7a0" opacity=".8" />
      <path d="M27 31q3 2.5 6 0" stroke="#7a3b2e" strokeWidth="1.4" fill="none" strokeLinecap="round" />
      <path d="M16.5 22Q17 9 30 9Q43 9 43.5 22Z" style={fill("cap")} />
      <path d="M38 21Q48 20 52 23Q46 25.5 38 24.5Z" style={fill("cap")} />
      <path d="M16.5 22H43.5" stroke="rgba(0,0,0,.18)" strokeWidth="1.4" />
    </g>
  </svg>;
}
