"use client";

import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";
import { NeedFarm } from "@/components/app/app-shell";
import { MicButton } from "@/components/clue/mic-button";
import { PhotoButton } from "@/components/clue/photo-button";
import { setPendingPhoto } from "@/lib/pending-photo";
import Link from "next/link";
import { useFarms } from "@/components/app/farm-context";
import { useDemoAccount } from "@/components/demo-access";
import { FarmAlertInbox } from "@/components/farm-alert-inbox";
import styles from "./today-sheet.module.css";

const QUICK = ["잎에 점이 생겼어요", "열매가 물러져요", "오늘 한 일을 기록할래요"];

function todayLabel() {
  return new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", weekday: "long" })
    .format(new Date());
}

/** Starts a Clue conversation; the question travels in the URL, never in storage or logs. */
export function AskBox({ placeholder = "예: 잎에 검은 점이 생겼어요" }: { placeholder?: string }) {
  const router = useRouter();
  const [text, setText] = useState("");
  function ask(value: string) {
    const question = value.trim();
    if (question) router.push(`/clue?q=${encodeURIComponent(question.slice(0, 500))}`);
  }
  return <>
    <form className={styles.ask} onSubmit={(event: FormEvent) => { event.preventDefault(); ask(text); }}>
      <label className="visually-hidden" htmlFor="today-ask">궁금한 점</label>
      <input id="today-ask" value={text} maxLength={500} placeholder={placeholder}
        onChange={(event) => setText(event.target.value)} />
      <PhotoButton className={styles.send} onPick={(file) => { setPendingPhoto(file); router.push("/clue?photo=1"); }} />
      <MicButton onText={setText} onFinal={ask} />
      <button type="submit" className={styles.send} aria-label="Clue에 물어보기">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
      </button>
    </form>
    <div className={styles.chips}>{QUICK.map((item) => <button type="button" key={item} onClick={() => ask(item)}>{item}</button>)}</div>
  </>;
}

export function TodaySheet({ scene }: { scene?: ReactNode }) {
  const [open, setOpen] = useState(true);
  return <div className={styles.today}>
    <div className={`${styles.scene} ${open ? styles.blurred : ""}`} aria-hidden="true">{scene}</div>
    {open ? <section className={styles.sheet} aria-labelledby="today-title">
      <div className={styles.handle} />
      <div className={styles.head}>
        <div>
          <p className={styles.date}>{todayLabel()}</p>
          <Greeting />
        </div>
        <button type="button" className={styles.iconButton} aria-label="팝업 내리고 밭 둘러보기" onClick={() => setOpen(false)}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
        </button>
      </div>
      <AskBox />
      <VisitorHint />
      <div id="today-alerts" tabIndex={-1} className={styles.checks}>
        <NeedFarm>{(farmId) => <FarmAlertInbox key={farmId} farmId={farmId} limit={3} />}</NeedFarm>
      </div>
    </section> : <button type="button" className={styles.peek} onClick={() => setOpen(true)}>무엇이 궁금하세요?</button>}
  </div>;
}

/** "○○ 농부님," for visitors; the nickname is shown as text only. */
function Greeting() {
  const { role, nickname } = useDemoAccount();
  const name = role === "visitor" && nickname ? nickname : "";
  return <h1 id="today-title" className={styles.title}>
    {name ? <><span className={styles.name}>{name} 농부님,</span><br />오늘은 무엇이 궁금하세요?</> : <>오늘은 무엇이<br />궁금하세요?</>}
  </h1>;
}

/** A visitor without an own farm yet is guided to My Farm to make and decorate one. */
function VisitorHint() {
  const { role } = useDemoAccount();
  const { farms, loading } = useFarms();
  if (role !== "visitor" || loading || farms.some((farm) => farm.shared === false && farm.editable)) return null;
  return <div className={styles.welcomeHint}>
    <b>오늘 처음 오셨나요?</b>
    <span>My Farm에서 내 밭을 만들고 꾸며 보세요. 지금은 공용 예시 밭을 보고 있어요.</span>
    <Link href="/farm?panel=character" className={styles.welcomeLink}>내 밭 꾸미러 가기</Link>
  </div>;
}
