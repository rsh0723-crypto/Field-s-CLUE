"use client";

import Image from "next/image";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { MicButton } from "@/components/clue/mic-button";
import { useCanWrite } from "@/components/demo-access";
import { seoulToday } from "@/components/record/record-panel";
import { CasePhotoUpload } from "@/components/case-photo-upload";
import { ClueAnswer } from "@/components/clue/clue-answer";
import { PhotoButton } from "@/components/clue/photo-button";
import { api } from "@/lib/api";
import { type AskResponse, looksLikeQuestion } from "@/lib/ask";
import { takePendingPhoto } from "@/lib/pending-photo";
import { preparePhoto } from "@/lib/prepare-photo";
import { PHOTO_UPLOAD_ENABLED } from "@/lib/features";
import styles from "./clue-chat.module.css";

type Kind = "watering" | "fertilizing" | "spraying" | "symptom" | "other";
type DraftResponse = {
  status: "ready" | "needs_input";
  question: string | null;
  question_kind: "date" | "kind" | null;
  kind_options: { value: Kind; label: string }[];
  date: { reference_date: string; assumed_year: boolean };
  draft: { recorded_on: string; kind: Kind; kind_label: string; notes: string; status: string } | null;
  draft_token: string | null;
};
type Pending = { text: string; kind?: Kind; recorded_on?: string };
type Message = { id: number; from: "me" | "bot"; body: ReactNode };

type Mode = "ask" | "record";
const GREETING: Record<Mode, string> = {
  ask: "안녕하세요! 고추 탄저병에 대해 궁금한 점을 물어보세요. 공식 원문·검토된 지식·저장된 예보에서 근거를 찾아 답해요.",
  record: "언제 무엇을 봤는지 말해 주면 기록 초안으로 정리해 드려요. 저장은 확인한 뒤에만 해요.",
};
const PLACEHOLDER: Record<Mode, string> = {
  ask: "예: 탄저병은 비가 오면 왜 잘 번지나요?",
  record: "예: 그제 비 온 뒤 열매에 둥근 점이 생겼어",
};

function dateLabel(value: string) {
  const [year, month, day] = value.split("-").map(Number);
  const weekday = "일월화수목금토"[new Date(Date.UTC(year, month - 1, day)).getUTCDay()];
  return `${month}월 ${day}일 (${weekday})`;
}

/** WP14 conversation: sentence → one question at a time → confirmed record. Never a diagnosis. */
export function ClueChat({ farmId }: { farmId: string }) {
  const canWrite = useCanWrite();
  const params = useSearchParams();
  // A sentence passed from Today opens in the matching mode: questions are answered, notes drafted.
  const [mode, setMode] = useState<Mode>(() => {
    const first = params.get("q");
    return first && !looksLikeQuestion(first) ? "record" : "ask";
  });
  const [messages, setMessages] = useState<Message[]>(() => [{ id: 0, from: "bot", body: GREETING[mode] }]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const listRef = useRef<HTMLDivElement>(null);
  const started = useRef(false);
  // Answer buttons call the latest request without making the callback refer to itself.
  const again = useRef<(pending: Pending) => Promise<void>>(async () => {});

  const push = useCallback((from: Message["from"], body: ReactNode) => {
    setMessages((old) => [...old, { id: nextId.current++, from, body }]);
  }, []);

  useEffect(() => { listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: "smooth" }); }, [messages]);

  const confirm = useCallback(async (token: string, draft: NonNullable<DraftResponse["draft"]>) => {
    setBusy(true);
    try {
      await api(`/farms/${farmId}/record-drafts/confirm`, { method: "POST", body: JSON.stringify({ draft_token: token, confirmed: true }) });
      push("me", "기록에 저장해 줘");
      push("bot", <>{dateLabel(draft.recorded_on)} <b>{draft.kind_label}</b> 기록을 저장했어요. <Link href="/record">Record에서 보기</Link></>);
    } catch (failure) {
      push("bot", (failure as Error).message);
    } finally { setBusy(false); }
  }, [farmId, push]);

  const draftCard = useCallback((data: DraftResponse) => {
    const draft = data.draft!;
    const token = data.draft_token!;
    const symptom = draft.kind === "symptom";
    return <div className={styles.note}>
      <b>{symptom ? "단서 노트" : "기록 초안"} · {dateLabel(draft.recorded_on)}</b>
      <div className={styles.fact}><span className={styles.label}>관측한 사실 · 내가 말한 것</span>{draft.notes}</div>
      <p className={styles.meta}>작업 종류: <b>{draft.kind_label}</b>{data.date.assumed_year ? " · 연도는 올해로 가정했어요" : ""}</p>
      {symptom && <>
        <div className={styles.cond}><span className={styles.label}>겹친 조건 · 가능성</span>
          예보와 관리 기록에서 겹친 조건은 <Link href="/farm">My Farm 밭 정보의 점검표</Link>에서 근거와 함께 확인해요.
          <span className="chip chip-forecast">공식 예측 아님</span></div>
        <div className={styles.unknown}><span className={styles.label}>아직 모르는 것</span>
          {PHOTO_UPLOAD_ENABLED ? "사진을 남기면 다음에 같은 부위를 비교할 수 있어요."
            : "며칠 뒤 같은 부위를 다시 살펴보고 말로 남기면 변화를 비교할 수 있어요."}</div>
      </>}
      <div className={styles.actions}>
        <button type="button" className={styles.secondary} onClick={() => push("bot", "다시 말하거나 적어 주세요. 고친 문장으로 새 초안을 만들게요.")}>고칠게요</button>
        <button type="button" disabled={busy} onClick={() => void confirm(token, draft)}>기록에 저장</button>
      </div>
      <p className={styles.caution}>병명을 확정하지 않아요. 약제는 공식 등록 정보에서 확인하세요.</p>
    </div>;
  }, [busy, confirm, push]);

  const request = useCallback(async (pending: Pending) => {
    setBusy(true);
    try {
      const data = await api<DraftResponse>(`/farms/${farmId}/record-drafts`, { method: "POST", body: JSON.stringify(pending) });
      if (data.status === "ready" && data.draft && data.draft_token) {
        push("bot", "이렇게 정리했어요. 맞으면 저장해 주세요.");
        push("bot", draftCard(data));
      } else if (data.question_kind === "kind") {
        push("bot", <>{data.question}<div className={styles.options}>{data.kind_options.map((option) =>
          <button type="button" key={option.value} className={styles.option} onClick={() => {
            push("me", option.label); void again.current({ ...pending, kind: option.value });
          }}>{option.label}</button>)}</div></>);
      } else {
        push("bot", <DatePick question={data.question || "언제였나요?"} onPick={(value) => {
          push("me", dateLabel(value)); void again.current({ ...pending, recorded_on: value });
        }} />);
      }
    } catch (failure) {
      push("bot", (failure as Error).message);
    } finally { setBusy(false); }
  }, [draftCard, farmId, push]);
  useEffect(() => { again.current = request; }, [request]);

  const askQuestion = useCallback(async (question: string) => {
    setBusy(true);
    try {
      // Admins get model routing (counted against the AI limit); reviewers get rule routing.
      const data = canWrite
        ? await api<AskResponse>(`/farms/${farmId}/ask`, { method: "POST", body: JSON.stringify({ question }) })
        : await api<AskResponse>(`/farms/${farmId}/ask?q=${encodeURIComponent(question)}`);
      push("bot", <ClueAnswer data={data} />);
    } catch (failure) {
      push("bot", (failure as Error).message);
    } finally { setBusy(false); }
  }, [canWrite, farmId, push]);

  const attachPhoto = useCallback(async (file: File) => {
    if (!PHOTO_UPLOAD_ENABLED) { push("bot", "이 환경에서는 사진 첨부가 꺼져 있어요."); return; }
    let prepared;
    try { prepared = await preparePhoto(file); }
    catch { push("bot", "사진을 읽지 못했어요. JPEG나 PNG 사진으로 다시 골라 주세요."); return; }
    const url = URL.createObjectURL(prepared.bytes);
    push("me", <Image unoptimized src={url} width={prepared.width} height={prepared.height} alt="첨부한 사진" className={styles.photo} />);
    if (!canWrite) {
      push("bot", "체험 계정은 사진을 저장하지 않아요. 사진은 이 화면에서만 보여요. 본 것을 말로 물어보면 근거를 찾아 답해 드려요.");
      return;
    }
    push("bot", <div className={styles.note}>
      <b>어느 사례·부위의 사진인가요?</b>
      <CasePhotoUpload farmId={farmId} bytes={prepared.bytes} uploadId={crypto.randomUUID()} onUploading={setBusy} />
      <p className={styles.caution}>위치 정보(EXIF)를 지우고 저장해요. 사진으로 병명을 판정하지 않아요. 본 것을 말로 남기면 기록 초안으로 정리해요.</p>
    </div>);
  }, [canWrite, farmId, push]);

  const switchMode = useCallback((next: Mode) => {
    if (next === mode) return;
    setMode(next);
    push("bot", GREETING[next]);
  }, [mode, push]);

  const send = useCallback((value: string, as: Mode = mode) => {
    const sentence = value.trim().slice(0, as === "ask" ? 300 : 500);
    if (!sentence) return;
    push("me", sentence);
    setText("");
    if (as === "ask") { void askQuestion(sentence); return; }
    if (!canWrite) {
      push("bot", "체험 계정은 읽기 전용이라 기록 초안을 만들지 않아요. ‘질문하기’로 바꾸면 근거를 찾아 답해 드려요.");
      return;
    }
    void request({ text: sentence });
  }, [askQuestion, canWrite, mode, push, request]);

  // A question or photo handed over from Today is handled once, after the first render.
  useEffect(() => {
    const timer = setTimeout(() => {
      if (started.current) return;
      started.current = true;
      const photo = takePendingPhoto();
      if (photo) void attachPhoto(photo);
      const question = params.get("q");
      if (question) send(question);
    }, 0);
    return () => clearTimeout(timer);
  }, [attachPhoto, params, send]);

  return <section className={styles.chat} aria-label="Clue 대화">
    <div className={styles.modes} role="group" aria-label="대화 방식">
      <button type="button" aria-pressed={mode === "ask"} onClick={() => switchMode("ask")}>질문하기</button>
      <button type="button" aria-pressed={mode === "record"} onClick={() => switchMode("record")}>기록하기</button>
    </div>
    <div ref={listRef} className={styles.list} aria-live="polite">
      {messages.map((message) => <div key={message.id} className={message.from === "me" ? styles.me : styles.bot}>{message.body}</div>)}
      {busy && <div className={styles.bot} role="status">{mode === "ask" ? "근거를 찾는 중이에요…" : "정리하는 중이에요…"}</div>}
    </div>
    <form className={styles.ask} onSubmit={(event: FormEvent) => { event.preventDefault(); send(text); }}>
      <label className="visually-hidden" htmlFor="clue-input">말하거나 적기</label>
      <input id="clue-input" value={text} maxLength={mode === "ask" ? 300 : 500} placeholder={PLACEHOLDER[mode]}
        onChange={(event) => setText(event.target.value)} />
      <PhotoButton onPick={(file) => void attachPhoto(file)} className={styles.send} disabled={busy} />
      <MicButton onText={setText} onFinal={send} />
      <button type="submit" className={styles.send} disabled={busy} aria-label="보내기">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.4" aria-hidden="true"><path d="M5 12h14M13 6l6 6-6 6" /></svg>
      </button>
    </form>
  </section>;
}

function DatePick({ question, onPick }: { question: string; onPick: (value: string) => void }) {
  const [value, setValue] = useState(seoulToday());
  const [done, setDone] = useState(false);
  return <>{question}
    {!done && <div className={styles.options}>
      <label className="visually-hidden" htmlFor={`date-${question.length}`}>날짜</label>
      <input type="date" id={`date-${question.length}`} value={value} max={seoulToday()} onChange={(event) => setValue(event.target.value)} />
      <button type="button" className={styles.option} onClick={() => { setDone(true); onPick(value); }}>이 날짜로</button>
    </div>}
  </>;
}
