// 말로 적기: Android 앱은 기기 음성 인식(Capacitor 플러그인), 웹은 브라우저 음성 인식.
// 음성 원본은 받지도 저장하지도 않는다. 인식된 글자만 화면 입력칸으로 돌려준다.
import { Capacitor } from "@capacitor/core";

export type SpeechHandlers = {
  onText: (text: string) => void;
  onEnd: (finalText: string) => void;
  onError: (message: string) => void;
};

type BrowserRecognition = {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
  start: () => void; stop: () => void;
};
type RecognitionConstructor = new () => BrowserRecognition;

function browserRecognition(): RecognitionConstructor | null {
  if (typeof window === "undefined") return null;
  const scope = window as unknown as { SpeechRecognition?: RecognitionConstructor; webkitSpeechRecognition?: RecognitionConstructor };
  return scope.SpeechRecognition || scope.webkitSpeechRecognition || null;
}

export function speechSupported(): boolean {
  return Capacitor.isNativePlatform() ? Capacitor.isPluginAvailable("SpeechRecognition") : browserRecognition() !== null;
}

const BLOCKED = "마이크 권한이 없어요. 기기 설정에서 마이크를 허용하거나 글자로 적어 주세요.";
const FAILED = "말을 알아듣지 못했어요. 다시 말하거나 글자로 적어 주세요.";

/** Starts listening in Korean and returns a stop function. */
export async function startSpeech(handlers: SpeechHandlers): Promise<() => void> {
  if (Capacitor.isNativePlatform()) {
    const { SpeechRecognition } = await import("@capacitor-community/speech-recognition");
    const { available } = await SpeechRecognition.available();
    if (!available) throw new Error("이 기기에서는 음성 인식을 쓸 수 없어요. 글자로 적어 주세요.");
    let permission = await SpeechRecognition.checkPermissions();
    if (permission.speechRecognition !== "granted") permission = await SpeechRecognition.requestPermissions();
    if (permission.speechRecognition !== "granted") throw new Error(BLOCKED);
    let latest = "";
    let ended = false;
    const finish = () => {
      if (ended) return;
      ended = true;
      void SpeechRecognition.removeAllListeners();
      handlers.onEnd(latest);
    };
    await SpeechRecognition.addListener("partialResults", ({ matches }) => {
      latest = matches?.[0] || latest; handlers.onText(latest);
    });
    await SpeechRecognition.addListener("listeningState", ({ status }) => { if (status === "stopped") finish(); });
    void SpeechRecognition.start({ language: "ko-KR", maxResults: 1, partialResults: true, popup: false })
      .catch(() => { if (!latest) handlers.onError(FAILED); finish(); });
    return () => { void SpeechRecognition.stop().finally(finish); };
  }

  const Recognition = browserRecognition();
  if (!Recognition) throw new Error("이 브라우저는 음성 인식을 지원하지 않아요. 글자로 적어 주세요.");
  const recognition = new Recognition();
  recognition.lang = "ko-KR"; recognition.interimResults = true; recognition.continuous = false;
  let latest = "";
  recognition.onresult = (event) => {
    latest = Array.from(event.results).map((result) => result[0]?.transcript || "").join("");
    handlers.onText(latest);
  };
  recognition.onerror = (event) => {
    handlers.onError(event.error === "not-allowed" || event.error === "service-not-allowed" ? BLOCKED : FAILED);
  };
  recognition.onend = () => handlers.onEnd(latest);
  recognition.start();
  return () => recognition.stop();
}
