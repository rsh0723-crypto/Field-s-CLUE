"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { useCanWrite } from "@/components/demo-access";
import { api } from "@/lib/api";
import styles from "./editors.module.css";

type Settings = { own_record_alerts: boolean; version: number };
const PUSH_KEY = "fields-clue-push-preference";
const noop = () => () => {};

function readPush(): boolean {
  try { return window.localStorage.getItem(PUSH_KEY) === "on"; } catch { return false; }
}

/** Alert settings in steps: what the inbox collects, and (not yet live) phone pop-ups. */
export function AlertSettings({ farmId }: { farmId: string }) {
  const canWrite = useCanWrite();
  const endpoint = `/farms/${encodeURIComponent(farmId)}/alerts/settings`;
  const [settings, setSettings] = useState<Settings | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const storedPush = useSyncExternalStore(noop, readPush, () => false);
  const [push, setPush] = useState<boolean | null>(null);
  const pushOn = push ?? storedPush;

  useEffect(() => {
    let active = true;
    api<Settings>(endpoint).then((value) => { if (active) setSettings(value); },
      (failure: Error) => { if (active) setError(failure.message); });
    return () => { active = false; };
  }, [endpoint]);

  const toggleOwn = useCallback(async () => {
    if (!settings) return;
    setError(""); setMessage("");
    try {
      const next = await api<Settings>(endpoint, { method: "PATCH", body: JSON.stringify({
        own_record_alerts: !settings.own_record_alerts, version: settings.version,
      }) });
      setSettings(next);
      setMessage(next.own_record_alerts ? "우리 밭 기록 알림을 켰어요." : "우리 밭 기록 알림을 껐어요.");
    } catch (failure) { setError((failure as Error).message); }
  }, [endpoint, settings]);

  function togglePush() {
    const next = !pushOn;
    setPush(next);
    try { window.localStorage.setItem(PUSH_KEY, next ? "on" : "off"); } catch { /* preference only */ }
  }

  return <div className={styles.editor}>
    <ul className={styles.settingList}>
      <li><div><b>지역·시기 안내</b><p className="hint">새 단기예보가 오면 알려요. 공식 예측이 아니에요.</p></div>
        <span className="chip chip-synthetic">기본 켜짐</span></li>
      <li><div><b>강우 사건 점검</b><p className="hint">비 예보 전후로 밭을 살펴보도록 알려요.</p></div>
        <span className="chip chip-synthetic">기본 켜짐</span></li>
      <li><div><b>우리 밭 기록 알림</b><p className="hint">내가 남긴 사례 기록을 바탕으로 다음 점검을 알려요.</p></div>
        <button type="button" role="switch" aria-checked={Boolean(settings?.own_record_alerts)}
          disabled={!settings || !canWrite} onClick={() => void toggleOwn()} className={styles.switch}>
          {settings?.own_record_alerts ? "켜짐" : "꺼짐"}
        </button></li>
      <li><div><b>휴대폰 팝업 알림</b><p className="hint">준비 중이에요. 지금은 앱을 열었을 때 알림함에서만 보여요. 켜 두면 기능이 열릴 때 이 설정을 사용해요.</p></div>
        <button type="button" role="switch" aria-checked={pushOn} onClick={togglePush} className={styles.switch}>
          {pushOn ? "켜짐 · 준비 중" : "꺼짐"}
        </button></li>
    </ul>
    {!canWrite && <p className="hint">체험 계정은 우리 밭 기록 알림을 바꿀 수 없어요.</p>}
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
  </div>;
}
