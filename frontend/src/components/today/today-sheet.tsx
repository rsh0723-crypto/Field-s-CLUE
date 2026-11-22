"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, type ReactNode, useState } from "react";
import { NeedFarm } from "@/components/app/app-shell";
import { MicButton } from "@/components/clue/mic-button";
import { useCanWrite } from "@/components/demo-access";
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
      <MicButton onText={setText} onFinal={ask} />
      <button type="submit" className={styles.send} aria-label="Clue에 물어보기">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
      </button>
    </form>
    <div className={styles.chips}>{QUICK.map((item) => <button type="button" key={item} onClick={() => ask(item)}>{item}</button>)}</div>
  </>;
}

function ReviewerGuide() {
  return <nav className={styles.guide} aria-label="데모 체험 순서">
    <h2>이 순서로 살펴보세요</h2>
    <p className="hint">저장된 자료를 둘러보는 체험이에요. 기록과 점검 응답은 바뀌지 않아요.</p>
    <ol>
      <li><a href="#today-alerts">1. Today · 우리 밭 알림 내역</a></li>
      <li><Link href="/clue">2. Clue · 질문하고 근거 확인</Link></li>
      <li><Link href="/record">3. Record · 기록과 합성 사례</Link></li>
      <li><Link href="/inbox">4. Inbox · 점검 근거와 응답 이력</Link></li>
      <li><Link href="/farm">5. My Farm · 지역 토양(밭 실측 아님)</Link></li>
    </ol>
  </nav>;
}

export function TodaySheet({ scene }: { scene?: ReactNode }) {
  const canWrite = useCanWrite();
  const [open, setOpen] = useState(true);
  return <div className={styles.today}>
    <div className={`${styles.scene} ${open ? styles.blurred : ""}`} aria-hidden="true">{scene}</div>
    {open ? <section className={styles.sheet} aria-labelledby="today-title">
      <div className={styles.handle} />
      <div className={styles.head}>
        <div>
          <p className={styles.date}>{todayLabel()}</p>
          <h1 id="today-title" className={styles.title}>오늘은 무엇이<br />궁금하세요?</h1>
        </div>
        <button type="button" className={styles.iconButton} aria-label="팝업 내리고 밭 둘러보기" onClick={() => setOpen(false)}>
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
        </button>
      </div>
      <AskBox />
      {!canWrite && <ReviewerGuide />}
      <div id="today-alerts" tabIndex={-1} className={styles.checks}>
        <NeedFarm>{(farmId) => <FarmAlertInbox key={farmId} farmId={farmId} />}</NeedFarm>
      </div>
    </section> : <button type="button" className={styles.peek} onClick={() => setOpen(true)}>무엇이 궁금하세요?</button>}
  </div>;
}
