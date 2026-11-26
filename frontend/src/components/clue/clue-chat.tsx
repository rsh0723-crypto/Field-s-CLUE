"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { DoctorAvatar, MeAvatar } from "@/components/clue/avatars";
import { MicButton } from "@/components/clue/mic-button";
import { useCanWrite, useDemoAccount } from "@/components/demo-access";
import { seoulToday } from "@/components/record/record-panel";
import { ClueAnswer } from "@/components/clue/clue-answer";
import { PhotoButton } from "@/components/clue/photo-button";
import { SymptomCheck } from "@/components/clue/symptom-check";
import { api } from "@/lib/api";
import { type AskResponse, type ClueRoute, routeClue } from "@/lib/ask";
import { takePendingPhoto } from "@/lib/pending-photo";
import { preparePhoto } from "@/lib/prepare-photo";
import { type SuggestResponse, blobToBase64 } from "@/lib/symptoms";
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

const PLACEHOLDER = "예: 열매에 움푹 들어간 반점이 생겼어요";
const BUSY_TEXT: Record<ClueRoute, string> = {
  ask: "근거를 찾는 중이에요…", symptom: "증상을 살펴보는 중이에요…", record: "정리하는 중이에요…",
};

function greeting(name: string | null) {
  return `${name ? `${name} 농부님, ` : ""}어떤 일로 오셨나요? 본 증상이나 궁금한 점, 오늘 한 일을 말해 주세요. 사진도 함께 올릴 수 있어요.`;
}

function dateLabel(value: string) {
  const [year, month, day] = value.split("-").map(Number);
  const weekday = "일월화수목금토"[new Date(Date.UTC(year, month - 1, day)).getUTCDay()];
  return `${month}월 ${day}일 (${weekday})`;
}

/**
 * One Clue conversation, like a doctor's first question. Each sentence is routed (routeClue):
 * a description of the plant → symptom check, a question → cited answer, work done → record draft.
 * A photo always goes with the next description to the symptom check.
 */
export function ClueChat({ farmId }: { farmId: string }) {
  const canWrite = useCanWrite();
  const { role, nickname } = useDemoAccount();
  const params = useSearchParams();
  const [route, setRoute] = useState<ClueRoute>("ask");
  // After "증상 확인 시작" or a photo, the next sentence is checked as a symptom whatever it says.
  const nextIsSymptom = useRef(false);
  const [messages, setMessages] = useState<Message[]>(() => [{ id: 0, from: "bot", body: greeting(role === "visitor" ? nickname : null) }]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const nextId = useRef(1);
  const listRef = useRef<HTMLDivElement>(null);
  const handled = useRef<string | null>(null);
  const pathname = usePathname();
  // Answer buttons call the latest request without making the callback refer to itself.
  const again = useRef<(pending: Pending) => Promise<void>>(async () => {});
  // A photo goes with the next description to the symptom check (and can be saved to the case).
  const symptomPhoto = useRef<Blob | null>(null);

  const push = useCallback((from: Message["from"], body: ReactNode) => {
    setMessages((old) => [...old, { id: nextId.current++, from, body }]);
  }, []);

  // My message: show the bottom. An answer: show its top, so a long card is read from the start.
  useEffect(() => {
    const list = listRef.current;
    const last = list?.lastElementChild as HTMLElement | null;
    if (!list || !last) return;
    const answer = messages.at(-1)?.from === "bot";
    const top = answer ? list.scrollTop + last.getBoundingClientRect().top - list.getBoundingClientRect().top - 8 : list.scrollHeight;
    list.scrollTo({ top, behavior: "smooth" });
  }, [messages]);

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
      <p className={styles.caution}>약제는 공식 등록 정보에서 확인하세요.</p>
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

  const startSymptoms = useCallback(() => {
    nextIsSymptom.current = true;
    push("bot", "어디에 어떤 모습이 보이는지 한 문장으로 적어 주세요. 사진을 함께 올리면 더 잘 살펴볼 수 있어요.");
  }, [push]);

  const askQuestion = useCallback(async (question: string) => {
    setBusy(true);
    try {
      // Admins get model routing (counted against the AI limit); reviewers get rule routing.
      const data = canWrite
        ? await api<AskResponse>(`/farms/${farmId}/ask`, { method: "POST", body: JSON.stringify({ question }) })
        : await api<AskResponse>(`/farms/${farmId}/ask?q=${encodeURIComponent(question)}`);
      push("bot", <ClueAnswer data={data} farmId={farmId} onStartSymptoms={data.intent === "diagnosis_request" ? startSymptoms : undefined} />);
    } catch (failure) {
      push("bot", (failure as Error).message);
    } finally { setBusy(false); }
  }, [canWrite, farmId, push, startSymptoms]);

  const checkSymptoms = useCallback(async (sentence: string) => {
    setBusy(true);
    const photo = symptomPhoto.current;
    symptomPhoto.current = null;
    try {
      // Admins and visitors in their own farm may use the model (counted against the AI limit).
      const data = canWrite
        ? await api<SuggestResponse>(`/farms/${farmId}/symptoms/suggest`, { method: "POST", body: JSON.stringify({
          text: sentence, image_jpeg_b64: photo ? await blobToBase64(photo) : null }),
          // A photo check can take ~10 s with a larger vision model; the server gives up at 45 s.
          signal: AbortSignal.timeout(photo ? 60000 : 20000) })
        : await api<SuggestResponse>(`/farms/${farmId}/symptoms/suggest?text=${encodeURIComponent(sentence)}`);
      push("bot", <SymptomCheck farmId={farmId} text={sentence} data={data} canWrite={canWrite} photo={photo} />);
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
      nextIsSymptom.current = true;
      push("bot", "공용 예시 밭에서는 사진을 분석·저장하지 않아요. 본 증상을 문장으로 적어 주세요.");
      return;
    }
    // The photo is checked right away; the AI only says what it sees and which reviewed signs
    // it may show. The person confirms each sign and the rules decide.
    symptomPhoto.current = prepared.bytes;
    push("bot", "사진을 받았어요. 사진에 보이는 단서를 자세히 살펴볼게요. 10초쯤 걸릴 수 있어요.");
    await checkSymptoms("");
  }, [canWrite, push, checkSymptoms]);

  const send = useCallback((value: string) => {
    const sentence = value.trim().slice(0, 500);
    if (!sentence) return;
    const as: ClueRoute = nextIsSymptom.current ? "symptom" : routeClue(sentence);
    nextIsSymptom.current = false;
    setRoute(as);
    push("me", sentence);
    setText("");
    if (as === "ask") { void askQuestion(sentence.slice(0, 300)); return; }
    if (as === "symptom") { void checkSymptoms(sentence.slice(0, 300)); return; }
    if (!canWrite) {
      push("bot", "공용 예시 밭에는 기록을 남기지 않아요. 내 밭을 만들면 오늘 한 일을 기록할 수 있어요. 본 증상이나 궁금한 점은 여기서 바로 물어보세요.");
      return;
    }
    void request({ text: sentence });
  }, [askQuestion, canWrite, checkSymptoms, push, request]);

  // The chat stays mounted across tabs; a question or photo handed over from Today is handled
  // when the Clue tab opens with it, each question once.
  useEffect(() => {
    if (pathname !== "/clue") return;
    const timer = setTimeout(() => {
      const photo = takePendingPhoto();
      if (photo) void attachPhoto(photo);
      const question = params.get("q");
      if (question && question !== handled.current) { handled.current = question; send(question); }
    }, 0);
    return () => clearTimeout(timer);
  }, [attachPhoto, params, pathname, send]);

  return <section className={styles.chat} aria-label="Clue 대화">
    <div ref={listRef} className={styles.list} aria-live="polite">
      {messages.map((message) => <div key={message.id} className={message.from === "me" ? styles.rowMe : styles.rowBot}>
        {message.from === "me" ? <MeAvatar size={32} /> : <DoctorAvatar size={32} />}
        <div className={message.from === "me" ? styles.me : styles.bot}>{message.body}</div>
      </div>)}
      {busy && <div className={styles.rowBot}><DoctorAvatar size={32} /><div className={styles.bot} role="status">{BUSY_TEXT[route]}</div></div>}
    </div>
    <form className={styles.ask} onSubmit={(event: FormEvent) => { event.preventDefault(); send(text); }}>
      <label className="visually-hidden" htmlFor="clue-input">말하거나 적기</label>
      <input id="clue-input" value={text} maxLength={500} placeholder={PLACEHOLDER}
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
