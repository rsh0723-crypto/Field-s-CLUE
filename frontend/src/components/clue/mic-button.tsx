"use client";

import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { speechSupported, startSpeech } from "@/lib/speech";
import styles from "./mic-button.module.css";

const NOTICE_KEY = "fields-clue-voice-notice";
const subscribe = () => () => {};

function noticeAccepted() {
  try { return localStorage.getItem(NOTICE_KEY) === "1"; } catch { return false; }
}

/**
 * 말로 적기 button. The first use explains where speech is processed; the audio itself is never
 * stored by the app, only the recognised text is handed back.
 */
export function MicButton({ onText, onFinal, label = "말로 적기" }: {
  onText: (text: string) => void; onFinal: (text: string) => void; label?: string;
}) {
  const supported = useSyncExternalStore(subscribe, speechSupported, () => false);
  const [listening, setListening] = useState(false);
  const [notice, setNotice] = useState(false);
  const [error, setError] = useState("");
  const stopRef = useRef<(() => void) | null>(null);

  useEffect(() => () => stopRef.current?.(), []);
  if (!supported) return null;

  async function begin() {
    setError("");
    try {
      setListening(true);
      stopRef.current = await startSpeech({
        onText,
        onEnd: (text) => { setListening(false); stopRef.current = null; if (text.trim()) onFinal(text.trim()); },
        onError: (message) => { setError(message); setListening(false); },
      });
    } catch (failure) {
      setListening(false); setError((failure as Error).message);
    }
  }

  function press() {
    if (listening) { stopRef.current?.(); return; }
    if (!noticeAccepted()) { setNotice(true); return; }
    void begin();
  }

  return <>
    <button type="button" className={`${styles.mic} ${listening ? styles.listening : ""}`} onClick={press}
      aria-label={listening ? "듣기 멈추기" : label} aria-pressed={listening}>
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
        {listening ? <rect x="7" y="7" width="10" height="10" rx="2" /> : <><rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></>}
      </svg>
    </button>
    {/* 2026-12-05: no visible '듣고 있어요' label; the button turning red shows it. Screen readers still hear it. */}
    {listening && <span className="visually-hidden" role="status">듣고 있어요</span>}
    {error && <span className={styles.error} role="alert">{error}</span>}
    {notice && <div className={styles.notice} role="dialog" aria-modal="false" aria-labelledby="voice-notice-title">
      <strong id="voice-notice-title">말로 적기 안내</strong>
      <p>말한 내용은 휴대폰(또는 브라우저)의 음성 인식으로 글자로 바뀌어요. 이 과정에서 음성이 <b>구글 서버에서 처리될 수 있어요.</b></p>
      <p>밭의단서 앱은 음성 원본을 저장하지 않아요. 이름·전화번호 같은 개인정보는 말하지 말아 주세요.</p>
      <div className={styles.noticeActions}>
        <button type="button" className={styles.secondary} onClick={() => setNotice(false)}>글자로 적을게요</button>
        <button type="button" onClick={() => {
          try { localStorage.setItem(NOTICE_KEY, "1"); } catch { /* Ask again next time. */ }
          setNotice(false); void begin();
        }}>알겠어요, 말할게요</button>
      </div>
    </div>}
  </>;
}
