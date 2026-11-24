"use client";

import { useSearchParams } from "next/navigation";
import { type ReactNode, Suspense, useEffect, useState } from "react";
import { LogoMark } from "@/components/brand/logo";
import { type Action } from "@/components/farm/character";
import { FarmScene } from "@/components/farm/farm-scene";
import styles from "./story.module.css";

// The guide video's animated parts, told by the young farmer 똬니 (a made-up character).
// Built from the app's own farm scene and farmer. Nothing here is a record or a forecast.
// /story?s=intro | spray | recover | prevent — each plays once, then sets data-story-done on <body>.

type Beat = {
  ms: number; action?: Action; say?: string; caption?: string;
  title?: [string, string?]; lines?: string[]; stay?: boolean; layer?: "spot" | "worry" | "phone" | "spray" | "heal" | "rain" | "inspect" | "sparkle";
};
const ZONES = ["pepper", "scallion", "basil", "onion", "eggplant", "pepper"].map((crop, index) => ({ crop, x: index * 5, y: 0, w: 5, h: 20 }));

const SCENES: Record<string, Beat[]> = {
  intro: [
    { ms: 3600, title: ["밭의단서", "처음 농사짓는 사람을 위한 밭 기록 · 증상 단서"] },
    { ms: 5200, action: "walk", say: "오늘도 텃밭 한 바퀴~", caption: "청년 농부 똬니의 작은 텃밭. 고추, 파, 바질, 양파, 가지가 자라요." },
    { ms: 5200, action: "idle", say: "어? 고추에 이게 뭐지?", caption: "그러던 어느 날, 고추에 움푹 들어간 반점이 보여요.", layer: "spot" },
    { ms: 5200, action: "idle", say: "무슨 병이지…? 어떻게 해야 하지 ㅠㅠ", caption: "처음 겪는 일. 무슨 증상인지도, 어떻게 해야 할지도 모르겠어요.", layer: "worry" },
    { ms: 4800, action: "idle", say: "그래, 밭의단서에 물어보자!", caption: "그렇게 찾은 앱, 밭의단서!", layer: "phone" },
  ],
  spray: [
    { ms: 7000, action: "idle", say: "라벨 확인하고, 꼼꼼히!", caption: "등록된 약제를 제품 라벨대로. 같은 계통만 계속 쓰지 않기.", layer: "spray" },
    { ms: 3200, action: "idle", say: "다 했다!", caption: "방제 끝. 이제 기록을 확인해 볼까요?" },
  ],
  recover: [
    { ms: 5400, action: "idle", say: "고추가 다시 건강해졌어!", caption: "며칠 뒤, 반점이 더 번지지 않고 새 열매가 잘 자라요.", layer: "heal" },
    { ms: 3800, title: ["1년 뒤", "다시 장마철이 다가와요"] },
  ],
  prevent: [
    { ms: 4600, action: "idle", say: "작년이랑 비슷한 날씨라고? 미리 챙기자!", caption: "앱이 알려 준 대로, 비가 오기 전에 미리 준비해요.", layer: "rain" },
    { ms: 5000, action: "idle", say: "열매부터 꼼꼼히 살펴보고~", caption: "작년에 반점이 생겼던 고추부터 살펴봐요.", layer: "inspect" },
    { ms: 5200, action: "idle", say: "비 오기 전에 미리 대처!", caption: "발생 초기 관리는 등록 약제를 라벨대로.", layer: "spray" },
    { ms: 4200, action: "walk", say: "올해는 무사히!", caption: "기록이 다음 계절의 단서가 됐어요.", layer: "sparkle" },
    { ms: 4600, action: "walk", say: "처음 하는 농사도 이젠 든든해!", caption: "똬니처럼, 누구나 내 밭의 단서를 찾을 수 있어요.", layer: "sparkle" },
    { ms: 8500, stay: true, title: ["밭의단서", "내 밭의 기록에서 찾는 다음 계절의 단서"], lines: [
      "본 모습을 말하면, 단서를 찾아 주고",
      "오늘 한 일을 남기면, 다음 계절을 미리 알려 줘요",
      "처음 짓는 농사, 밭의단서와 함께",
    ] },
  ],
};

function Pepper({ healing }: { healing?: boolean }) {
  return <svg viewBox="0 0 120 160" className={styles.pepper} aria-hidden="true">
    <path d="M52 16q8-12 20-6" stroke="#3d7a3a" strokeWidth="6" fill="none" strokeLinecap="round" />
    <path d="M44 22h32q6 0 4 8l-4 6H44l-4-6q-2-8 4-8z" fill="#4f8f3f" />
    <path d="M42 34q-12 30 2 80q8 30 18 40q6 4 8-4q8-34 12-72q2-30-6-44z" fill="#d63b2f" />
    <path d="M50 44q-6 30 2 60" stroke="#f08a7a" strokeWidth="4" fill="none" strokeLinecap="round" opacity=".6" />
    <g className={healing ? styles.spotsFade : undefined}>
      <circle cx="64" cy="70" r="11" fill="#7a2418" /><circle cx="64" cy="70" r="6" fill="#4a120c" />
      <circle cx="60" cy="104" r="8" fill="#7a2418" /><circle cx="60" cy="104" r="4" fill="#4a120c" />
    </g>
  </svg>;
}

function Layer({ kind }: { kind: Beat["layer"] }) {
  if (kind === "spot" || kind === "heal") return <div className={styles.closeup}><Pepper healing={kind === "heal"} />
    {kind === "heal" && <><span className={styles.spark} style={{ left: "20%", top: "18%" }}>✦</span><span className={styles.spark} style={{ right: "18%", top: "38%", animationDelay: ".5s" }}>✦</span></>}
  </div>;
  if (kind === "worry") return <div className={styles.worry}><span>?</span><span>?</span><span>!</span><i /></div>;
  if (kind === "phone") return <div className={styles.phone}><LogoMark size={64} /><b>밭의단서</b><small>내 밭의 단서를 찾아요</small></div>;
  if (kind === "spray") return <div className={styles.sprayer}>
    <svg viewBox="0 0 60 60" width="56" height="56" aria-hidden="true"><rect x="6" y="24" width="22" height="30" rx="5" fill="#9cc86e" /><path d="M11 24v-8h12v8" fill="#5c9c48" /><path d="M23 16h14l4 6" stroke="#4b6b3a" strokeWidth="3.5" fill="none" strokeLinecap="round" /></svg>
    {Array.from({ length: 9 }, (_, i) => <span key={i} className={styles.mist} style={{ animationDelay: `${i * 0.13}s`, top: `${10 + (i % 3) * 8}px` }} />)}
  </div>;
  if (kind === "rain") return <div className={styles.rain}><span className={styles.cloud} /><span className={styles.cloud} style={{ left: "55%", animationDelay: "-2s" }} />
    <div className={styles.alertCard}><LogoMark size={28} /><p><b>작년 증상 기록과 비슷한 날씨</b><small>내 기록 기반 비교 · 공식 예측 아님</small></p></div></div>;
  if (kind === "inspect") return <div className={styles.closeup}><Pepper healing /><span className={styles.lens}>🔍</span></div>;
  if (kind === "sparkle") return <div className={styles.sparkles}>{Array.from({ length: 7 }, (_, i) =>
    <span key={i} className={styles.spark} style={{ left: `${10 + i * 12}%`, top: `${30 + (i % 3) * 12}%`, animationDelay: `${i * 0.2}s` }}>✦</span>)}</div>;
  return null;
}

function Film({ name }: { name: string }) {
  const beats = SCENES[name] ?? SCENES.intro;
  const [index, setIndex] = useState(0);
  useEffect(() => {
    document.body.removeAttribute("data-story-done");
    // The recorder reads when each line was said, to place its voice in the video.
    const log: { at: number; say?: string }[] = [];
    (window as unknown as { __storyLog: typeof log }).__storyLog = log;
    let at = 0;
    const timers = beats.map((beat, i) => {
      const t = setTimeout(() => { setIndex(i); log.push({ at: Date.now(), say: beat.say }); }, at);
      at += beat.ms; return t;
    });
    timers.push(setTimeout(() => document.body.setAttribute("data-story-done", name), at));
    return () => timers.forEach(clearTimeout);
  }, [beats, name]);
  const beat = beats[index];
  let body: ReactNode;
  if (beat.title) body = <div className={`${styles.title} ${beat.stay ? styles.stay : ""}`} key={`t${index}`}>
    <LogoMark size={72} /><h1>{beat.title[0]}</h1>{beat.title[1] && <p>{beat.title[1]}</p>}
    {beat.lines && <ul className={styles.lines}>{beat.lines.map((line, i) =>
      <li key={line} style={{ animationDelay: `${1.2 + i * 1.3}s` }}>{line}</li>)}</ul>}
  </div>;
  else body = <>
    <div className={styles.stage}><FarmScene zones={ZONES} action={beat.action ?? "idle"} bubble={beat.say} /></div>
    <div className={styles.below} key={`b${index}`}>
      <Layer kind={beat.layer} />
      {beat.caption && <p className={styles.caption}><b>똬니</b>{beat.caption}</p>}
    </div>
  </>;
  return <main className={styles.film} aria-label="밭의단서 이야기 애니메이션">{body}</main>;
}

export default function StoryPage() {
  return <Suspense><StoryFromQuery /></Suspense>;
}

function StoryFromQuery() {
  const name = useSearchParams().get("s") || "intro";
  return <Film key={name} name={name} />;
}
