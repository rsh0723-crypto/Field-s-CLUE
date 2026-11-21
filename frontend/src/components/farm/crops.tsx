// 꾸미기 작물 목록. 코드(`pepper` 등)는 밭 구역 API에 그대로 저장된다. 새 작물은 여기에만 추가한다.
// MVP 분석은 고추만 한다(`analyzed`). 나머지는 꾸미기·기록용이다.

export type CropCode = "pepper" | "eggplant" | "napa" | "tomato" | "cucumber" | "lettuce" | "corn";
export type Crop = { code: CropCode; label: string; analyzed: boolean; color: string };

export const CROPS: Crop[] = [
  { code: "pepper", label: "고추", analyzed: true, color: "#d63b2f" },
  { code: "eggplant", label: "가지", analyzed: false, color: "#5b2d6e" },
  { code: "napa", label: "배추", analyzed: false, color: "#9cc86e" },
  { code: "tomato", label: "토마토", analyzed: false, color: "#e4572e" },
  { code: "cucumber", label: "오이", analyzed: false, color: "#3f8f3a" },
  { code: "lettuce", label: "상추", analyzed: false, color: "#7dbb4f" },
  { code: "corn", label: "옥수수", analyzed: false, color: "#e8b923" },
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
};

/** One hidden <svg> with a <symbol> and a 30×36 <pattern> per crop, used by the scene and the zone map. */
export function CropDefs() {
  return <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true" focusable="false">
    <defs>
      {CROPS.map((crop) => <symbol key={crop.code} id={`crop-${crop.code}`} viewBox="0 0 60 80">{ART[crop.code]}</symbol>)}
      {CROPS.map((crop) => <pattern key={crop.code} id={`crop-pattern-${crop.code}`} width="30" height="36" patternUnits="userSpaceOnUse">
        <rect width="30" height="36" fill="#b98d62" /><use href={`#crop-${crop.code}`} x="2" y="0" width="26" height="35" />
      </pattern>)}
    </defs>
  </svg>;
}

export function CropIcon({ code, size = 36 }: { code: string; size?: number }) {
  return <svg width={size} height={size * 4 / 3} viewBox="0 0 60 80" aria-hidden="true" focusable="false">
    <use href={`#crop-${CROP_BY_CODE[code] ? code : "pepper"}`} />
  </svg>;
}
