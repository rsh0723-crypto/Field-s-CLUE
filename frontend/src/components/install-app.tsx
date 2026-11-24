"use client";

import { useEffect, useState } from "react";

type InstallEvent = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };
type Where = "installed" | "kakao" | "inapp" | "ios" | "other";

function where(): Where {
  const nav = window.navigator as Navigator & { standalone?: boolean };
  if (window.matchMedia("(display-mode: standalone)").matches || nav.standalone) return "installed";
  const ua = nav.userAgent;
  if (/KAKAOTALK/i.test(ua)) return "kakao";
  if (/NAVER|Instagram|FBAN|FBAV|Line\//i.test(ua)) return "inapp";
  if (/iPhone|iPad|iPod/i.test(ua)) return "ios";
  return "other";
}

/** Offers "홈 화면에 앱으로 추가": the install prompt where the browser allows it, otherwise the steps. */
export function InstallApp() {
  const [place, setPlace] = useState<Where | null>(null);
  const [prompt, setPrompt] = useState<InstallEvent | null>(null);
  const [done, setDone] = useState(false);

  useEffect(() => {
    // Reading the browser only after mount keeps the server and first client render identical.
    const timer = window.setTimeout(() => setPlace(where()), 0);
    const ready = (event: Event) => { event.preventDefault(); setPrompt(event as InstallEvent); };
    const installed = () => setDone(true);
    window.addEventListener("beforeinstallprompt", ready);
    window.addEventListener("appinstalled", installed);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("beforeinstallprompt", ready);
      window.removeEventListener("appinstalled", installed);
    };
  }, []);

  if (!place || place === "installed") return null;
  if (done) return <p className="install-app hint" role="status">홈 화면에 밭의단서를 추가했어요.</p>;

  const install = async () => {
    if (!prompt) return;
    await prompt.prompt();
    const choice = await prompt.userChoice;
    if (choice.outcome === "accepted") setDone(true);
    setPrompt(null);
  };
  const url = typeof window === "undefined" ? "" : window.location.href;

  return <div className="install-app">
    <strong>앱처럼 쓰기</strong>
    {place === "kakao" ? <>
      <p>카카오톡 안에서는 홈 화면에 추가할 수 없어요. 휴대폰 기본 브라우저로 열어 주세요.</p>
      <a className="install-app-button" href={`kakaotalk://web/openExternal?url=${encodeURIComponent(url)}`}>다른 브라우저로 열기</a>
    </> : place === "inapp" ? (
      <p>이 앱 안의 브라우저에서는 추가할 수 없어요. 오른쪽 위 메뉴에서 ‘다른 브라우저로 열기’를 눌러 주세요.</p>
    ) : prompt ? <>
      <p>홈 화면에 아이콘을 만들면 앱처럼 전체 화면으로 열려요.</p>
      <button type="button" className="install-app-button" onClick={install}>홈 화면에 앱 추가</button>
    </> : place === "ios" ? (
      <p>Safari 아래쪽 <b>공유</b> 버튼 → <b>홈 화면에 추가</b>를 누르면 앱처럼 열려요.</p>
    ) : (
      <p>브라우저 메뉴(⋮)에서 <b>홈 화면에 추가</b> 또는 <b>앱 설치</b>를 누르면 앱처럼 열려요.</p>
    )}
  </div>;
}
