// 꾸미기 작물 목록. 코드(`pepper` 등)는 밭 구역 API에 그대로 저장된다. 새 작물은 여기에만 추가한다.
// MVP 분석은 고추만 한다(`analyzed`). 나머지는 꾸미기·기록용이다.

export type CropCode = "pepper" | "eggplant" | "napa" | "tomato" | "cucumber" | "lettuce" | "corn"
  | "scallion" | "garlic" | "onion" | "zucchini" | "basil" | "arugula";
export type Crop = { code: CropCode; label: string; analyzed: boolean; color: string };

export const CROPS: Crop[] = [
  { code: "pepper", label: "고추", analyzed: true, color: "#d63b2f" },
  { code: "eggplant", label: "가지", analyzed: false, color: "#5b2d6e" },
  { code: "napa", label: "배추", analyzed: false, color: "#9cc86e" },
  { code: "tomato", label: "토마토", analyzed: false, color: "#e4572e" },
  { code: "cucumber", label: "오이", analyzed: false, color: "#3f8f3a" },
  { code: "lettuce", label: "상추", analyzed: false, color: "#7dbb4f" },
  { code: "corn", label: "옥수수", analyzed: false, color: "#e8b923" },
  { code: "scallion", label: "파", analyzed: false, color: "#5fae4a" },
  { code: "garlic", label: "마늘", analyzed: false, color: "#d9cbb0" },
  { code: "onion", label: "양파", analyzed: false, color: "#b8743a" },
  { code: "zucchini", label: "애호박", analyzed: false, color: "#8cbf4f" },
  { code: "basil", label: "바질", analyzed: false, color: "#3f9a4a" },
  { code: "arugula", label: "루꼴라", analyzed: false, color: "#6c9e3c" },
];
export const CROP_BY_CODE = Object.fromEntries(CROPS.map((crop) => [crop.code, crop])) as Record<string, Crop | undefined>;
export const cropLabel = (code: string) => CROP_BY_CODE[code]?.label ?? "작물";

const SHADOW = <ellipse cx="30" cy="76" rx="22" ry="4" fill="#7a5a3a" opacity=".35" />;

/** Front views (60×80), drawn so each crop is recognisable at a glance. */
const ART: Record<CropCode, React.ReactNode> = {
  pepper: <>{SHADOW}
    <path d="M30 76V30" stroke="#3d7a3a" strokeWidth="3" strokeLinecap="round" />
    <path d="M30 50Q14 44 10 30Q24 30 30 46Z" fill="#4f8f3f" /><path d="M30 42Q46 36 50 22Q36 22 30 38Z" fill="#5c9c48" />
    <path d="M30 32Q22 18 30 8Q38 18 30 32Z" fill="#4f8f3f" />
    <path d="M22 46q-6 4-6 16q0 8 4 12q4-12 4-26z" fill="#d63b2f" /><path d="M20 46h6" stroke="#3d7a3a" strokeWidth="3" strokeLinecap="round" />
    <path d="M40 40q6 4 6 15q0 7-3 10q-4-11-5-24z" fill="#d63b2f" /><path d="M37 40h6" stroke="#3d7a3a" strokeWidth="3" strokeLinecap="round" />
    <path d="M33 54q4 3 3 10q-1 4-3 6q-2-8-2-15z" fill="#4f9a3b" />
  </>,
  eggplant: <>{SHADOW}
    <path d="M30 76V24" stroke="#4b6b3a" strokeWidth="3" strokeLinecap="round" />
    <path d="M30 40Q10 38 6 22Q24 20 30 36Z" fill="#5a8a46" /><path d="M30 32Q50 30 54 14Q36 12 30 28Z" fill="#679a50" />
    <path d="M36 44q14 4 12 22q-2 10-10 8q-8-4-6-18q1-8 4-12z" fill="#5b2d6e" /><path d="M33 42q4-2 8 2l-2 4q-4-3-6-2z" fill="#4b7a3a" />
    <path d="M22 48q-8 4-7 16q1 6 6 5q4-2 4-12q0-6-3-9z" fill="#6a3580" /><path d="M20 46q3-2 6 1l-1 3q-3-2-5-1z" fill="#4b7a3a" />
  </>,
  napa: <>{SHADOW}
    <path d="M30 76C12 74 8 46 16 24C22 34 22 56 30 76Z" fill="#6fa64f" /><path d="M30 76C48 74 52 46 44 24C38 34 38 56 30 76Z" fill="#6fa64f" />
    <path d="M30 76C18 72 16 40 22 16C26 10 34 10 38 16C44 40 42 72 30 76Z" fill="#eef3c8" />
    <path d="M22 20C24 8 36 8 38 20C36 26 24 26 22 20Z" fill="#9cc86e" />
    <path d="M30 74V26M30 50L24 40M30 56L36 46M30 64L25 56" stroke="#d6e1a8" strokeWidth="1.6" fill="none" strokeLinecap="round" />
  </>,
  tomato: <>{SHADOW}
    <path d="M30 76V14" stroke="#3d7a3a" strokeWidth="3" strokeLinecap="round" />
    <path d="M30 34Q14 30 10 18Q24 18 30 30Z" fill="#4f8f3f" /><path d="M30 26Q46 22 50 10Q36 10 30 22Z" fill="#5c9c48" />
    <circle cx="20" cy="50" r="8" fill="#e4572e" /><circle cx="40" cy="46" r="7" fill="#e4572e" /><circle cx="33" cy="62" r="6" fill="#f08a4b" />
    <path d="M17 42l3 3 3-3M37 39l3 3 3-3" stroke="#3d7a3a" strokeWidth="2" fill="none" strokeLinecap="round" />
  </>,
  cucumber: <>{SHADOW}
    <path d="M14 76V10M46 76V10" stroke="#a8835a" strokeWidth="2" /><path d="M14 22H46M14 44H46" stroke="#a8835a" strokeWidth="1.5" />
    <path d="M30 76Q22 50 30 14" stroke="#3d7a3a" strokeWidth="2.5" fill="none" />
    <path d="M30 30q-14-4-12-14q12 0 12 14z" fill="#5c9c48" /><path d="M28 50q14-4 14-14q-12 0-14 14z" fill="#4f8f3f" />
    <rect x="34" y="50" width="7" height="22" rx="3.5" fill="#3f8f3a" /><rect x="18" y="34" width="6" height="18" rx="3" fill="#4f9a3b" />
  </>,
  lettuce: <>{SHADOW}
    <path d="M30 76C10 76 6 58 14 48C10 40 20 34 24 40C24 30 36 30 36 40C40 34 50 40 46 48C54 58 50 76 30 76Z" fill="#7dbb4f" />
    <path d="M30 76C18 74 16 60 22 54C24 48 36 48 38 54C44 60 42 74 30 76Z" fill="#b9dc7a" />
    <path d="M30 74V54M30 64L24 58M30 66L36 60" stroke="#e6f3c4" strokeWidth="1.6" fill="none" strokeLinecap="round" />
  </>,
  corn: <>{SHADOW}
    <path d="M30 76V6" stroke="#5c9c48" strokeWidth="4" strokeLinecap="round" />
    <path d="M30 60Q12 50 8 30Q22 40 30 54Z" fill="#6fae52" /><path d="M30 46Q48 36 52 16Q38 26 30 40Z" fill="#6fae52" />
    <path d="M33 30q8 2 8 14q0 10-6 12q-4-2-4-12q0-10 2-14z" fill="#e8b923" />
    <path d="M32 30q2 12 8 24" stroke="#8fc46a" strokeWidth="3" fill="none" />
    <path d="M28 6l-4-4M30 6V0M32 6l4-4" stroke="#c9a14a" strokeWidth="1.5" strokeLinecap="round" />
  </>,
  scallion: <>{SHADOW}
    <path d="M22 74V22M30 74V12M38 74V20" stroke="#5fae4a" strokeWidth="6" strokeLinecap="round" />
    <path d="M22 74V58M30 74V58M38 74V58" stroke="#eef3df" strokeWidth="6" strokeLinecap="round" />
    <path d="M20 76h20" stroke="#e7e0c8" strokeWidth="3" strokeLinecap="round" />
    <circle cx="30" cy="11" r="2.4" fill="#8fd06a" />
  </>,
  garlic: <>{SHADOW}
    <path d="M30 50V10" stroke="#6aa64a" strokeWidth="3" strokeLinecap="round" /><path d="M30 34Q20 24 18 12M30 30Q40 22 42 10" stroke="#7cb85a" strokeWidth="2.6" fill="none" strokeLinecap="round" />
    <path d="M30 46C18 50 14 60 18 68C22 75 38 75 42 68C46 60 42 50 30 46Z" fill="#f4efe2" />
    <path d="M30 48C26 56 26 66 30 73M30 48C34 56 34 66 30 73" stroke="#d9cbb0" strokeWidth="1.6" fill="none" />
    <circle cx="25" cy="64" r="1.6" fill="#2a2a2a" /><circle cx="35" cy="64" r="1.6" fill="#2a2a2a" /><path d="M28 68q2 1.6 4 0" stroke="#7a3b2e" strokeWidth="1.2" fill="none" strokeLinecap="round" />
  </>,
  onion: <>{SHADOW}
    <path d="M27 46V12M33 46V16" stroke="#6aa64a" strokeWidth="4" strokeLinecap="round" />
    <path d="M30 42C16 44 12 56 16 66C20 75 40 75 44 66C48 56 44 44 30 42Z" fill="#c98a4b" />
    <path d="M30 44C24 52 24 64 30 74M30 44C36 52 36 64 30 74" stroke="#a86a30" strokeWidth="1.4" fill="none" />
    <circle cx="24" cy="60" r="1.6" fill="#2a2a2a" /><circle cx="36" cy="60" r="1.6" fill="#2a2a2a" /><ellipse cx="21.5" cy="64" rx="2" ry="1.2" fill="#f2a7a0" opacity=".8" /><ellipse cx="38.5" cy="64" rx="2" ry="1.2" fill="#f2a7a0" opacity=".8" />
  </>,
  zucchini: <>{SHADOW}
    <path d="M30 76Q26 52 30 30" stroke="#3d7a3a" strokeWidth="2.5" fill="none" />
    <path d="M30 40Q8 40 8 22Q22 16 30 34Z" fill="#5c9c48" /><path d="M30 34Q52 32 52 14Q36 10 30 28Z" fill="#4f8f3f" />
    <circle cx="36" cy="26" r="4" fill="#f4c542" />
    <rect x="14" y="56" width="32" height="12" rx="6" fill="#7fb54a" transform="rotate(-12 30 62)" />
    <path d="M18 62h22" stroke="#b9dc7a" strokeWidth="1.4" strokeDasharray="3 3" transform="rotate(-12 30 62)" />
  </>,
  basil: <>{SHADOW}
    <path d="M30 76V24" stroke="#3d7a3a" strokeWidth="3" strokeLinecap="round" />
    <ellipse cx="20" cy="62" rx="10" ry="6" fill="#3f9a4a" transform="rotate(-20 20 62)" /><ellipse cx="40" cy="62" rx="10" ry="6" fill="#47a552" transform="rotate(20 40 62)" />
    <ellipse cx="21" cy="46" rx="9" ry="5.5" fill="#47a552" transform="rotate(-24 21 46)" /><ellipse cx="39" cy="46" rx="9" ry="5.5" fill="#3f9a4a" transform="rotate(24 39 46)" />
    <ellipse cx="30" cy="22" rx="6" ry="9" fill="#5cbb5e" />
    <path d="M20 62h-6M40 62h6" stroke="#2f7a38" strokeWidth="1" />
  </>,
  arugula: <>{SHADOW}
    <path d="M30 76Q18 60 12 34q6 2 6 8q4-4 6 2q2-6 4 0q2 10 2 32Z" fill="#6c9e3c" />
    <path d="M30 76Q42 60 48 34q-6 2-6 8q-4-4-6 2q-2-6-4 0q-2 10-2 32Z" fill="#5c8f32" />
    <path d="M30 76Q28 50 30 18q6 6 4 14q4-2 2 8q4 0 0 10Z" fill="#7cb04a" />
    <path d="M30 74V24" stroke="#b9dc7a" strokeWidth="1.4" />
  </>,
};

/** One hidden <svg> with a <symbol> and a 21×25 <pattern> per crop, used by the scene and the zone map.
 * The tile is about 30% tighter than the first 30×36 one, so a zone reads as a planted bed. */
export function CropDefs() {
  return <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true" focusable="false">
    <defs>
      {CROPS.map((crop) => <symbol key={crop.code} id={`crop-${crop.code}`} viewBox="0 0 60 80">{ART[crop.code]}</symbol>)}
      {CROPS.map((crop) => <pattern key={crop.code} id={`crop-pattern-${crop.code}`} width="21" height="25" patternUnits="userSpaceOnUse">
        <rect width="21" height="25" fill="#b98d62" /><use href={`#crop-${crop.code}`} x="1.5" y="0.5" width="18" height="24" />
      </pattern>)}
    </defs>
  </svg>;
}

export function CropIcon({ code, size = 36 }: { code: string; size?: number }) {
  return <svg width={size} height={size * 4 / 3} viewBox="0 0 60 80" aria-hidden="true" focusable="false">
    <use href={`#crop-${CROP_BY_CODE[code] ? code : "pepper"}`} />
  </svg>;
}
