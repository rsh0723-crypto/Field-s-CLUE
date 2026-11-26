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
      <li><div><b>우리 밭 기록 알림</b><p className="hint">내가 남긴 증상 기록 때와 비슷한 날씨(비·기온·습도)가 다시 예보되면 알려요. 공식 예측이 아니에요.</p></div>
        <button type="button" role="switch" aria-checked={Boolean(settings?.own_record_alerts)}
          disabled={!settings || !canWrite} onClick={() => void toggleOwn()} className={styles.switch}>
          {settings?.own_record_alerts ? "켜짐" : "꺼짐"}
        </button></li>
      <li><div><b>휴대폰 팝업 알림</b><p className="hint">준비 중이에요. 지금은 앱을 열었을 때 알림함에서만 보여요. 켜 두면 기능이 열릴 때 이 설정을 사용해요.</p></div>
        <button type="button" role="switch" aria-checked={pushOn} onClick={togglePush} className={styles.switch}>
          {pushOn ? "켜짐 · 준비 중" : "꺼짐"}
        </button></li>
    </ul>
    {canWrite && <PatternCheck farmId={farmId} />}
    {!canWrite && <p className="hint">공용 예시 밭에서는 알림 설정을 바꿀 수 없어요.</p>}
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
  </div>;
}

type Check = { status: string; message: string; delivered: number; alerts_enabled: boolean;
  matches: { message: string }[]; forecast?: { rain_hours: number; mean_temp: number; mean_humidity: number } };

/** Compare the next 3 days of forecast with this farm's symptom records now (rules, no model). */
function PatternCheck({ farmId }: { farmId: string }) {
  const [result, setResult] = useState<Check | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async () => {
    setBusy(true); setError("");
    try { setResult(await api<Check>(`/farms/${encodeURIComponent(farmId)}/alerts/pattern-check`, { method: "POST" })); }
    catch (failure) { setError((failure as Error).message); }
    finally { setBusy(false); }
  };
  return <div className={styles.patternCheck}>
    <b>지난 증상 기록과 비슷한 날씨</b>
    <p className="hint">앞으로 3일 기상청 예보를 내 밭의 증상 기록 때 날씨와 비교해요. 비가 있었던 기록은 비 시간을, 기온은 ±3℃, 습도는 ±10%를 기준으로 봐요(검증 전 기준). 매일 아침 자동으로도 비교해 알림함에 넣어요.</p>
    <button type="button" disabled={busy} onClick={() => void run()}>{busy ? "비교하는 중" : "지금 비교하기"}</button>
    {error && <p role="alert">{error}</p>}
    {result && <div role="status">
      {result.forecast && <p className="hint">앞으로 3일 예보: 비 {result.forecast.rain_hours}시간 · 평균 {result.forecast.mean_temp}℃ · 습도 {result.forecast.mean_humidity}%</p>}
      {result.matches.map((match, index) => <p key={index}>{match.message}</p>)}
      {result.message && <p className="hint">{result.message}</p>}
      {result.delivered > 0 && <p className="hint">알림함에 {result.delivered}건 보냈어요.</p>}
    </div>}
  </div>;
}
