"use client";

import { useEffect, useId, useState } from "react";
import { api } from "@/lib/api";
import { useCanWrite } from "@/components/demo-access";
import styles from "./farm-alert-inbox.module.css";

type AlertResponse = "needed" | "not_needed" | null;
type FarmAlert = {
  id: string;
  type: "regional" | "event" | "farm";
  basis: "forecast" | "confirmed_case" | "own_record";
  delivered_at: string;
  official_prediction: boolean;
  response: AlertResponse;
  payload: Record<string, unknown>;
};
type InboxState =
  | { status: "loading" }
  | { status: "error" }
  | { status: "ready"; alerts: FarmAlert[] };

const categories: Record<FarmAlert["type"], string> = {
  regional: "지역·시기 안내",
  event: "강우 사건 점검",
  farm: "우리 밭 알림",
};
const sources: Record<FarmAlert["basis"], string> = {
  forecast: "기상청 예보",
  confirmed_case: "외부 확인 사례 기반",
  own_record: "내 기록 기반",
};
const choices: { value: AlertResponse; label: string }[] = [
  { value: "needed", label: "필요해요" },
  { value: "not_needed", label: "필요 없어요" },
  { value: null, label: "미응답으로 변경" },
];
const dateTime = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul",
  dateStyle: "medium",
  timeStyle: "short",
});

function formatTime(value: unknown): string | null {
  if (typeof value !== "string") return null;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? null : dateTime.format(date);
}

function period(payload: FarmAlert["payload"], startKey: string, endKey: string) {
  const start = formatTime(payload[startKey]);
  const end = formatTime(payload[endKey]);
  if (start && end && start !== end) return `${start} ~ ${end}`;
  return start ?? end;
}

function detail(alert: FarmAlert) {
  const { payload } = alert;
  if (alert.type === "regional") {
    const issued = formatTime(payload.issued_at);
    const range = period(payload, "first_at", "last_at");
    const rainCount = Array.isArray(payload.rain_times) ? payload.rain_times.length : null;
    return <>
      {issued && <p>예보 발표 {issued}</p>}
      {range && <p>예보 범위 {range}</p>}
      {rainCount !== null && <p>예보 범위 내 강우 시각 {rainCount}건</p>}
    </>;
  }
  if (alert.type === "event") {
    const range = period(payload, "start_at", "end_at");
    if (payload.status === "cancelled") return <p>이 강우 사건 예보는 취소됐어요.</p>;
    if (payload.status === "passed") return <p>예보 시간이 지났어요.</p>;
    return range ? <p>강우 예보 시간 {range}</p> : null;
  }
  return <p>{typeof payload.message === "string" ? payload.message : "이 밭에 저장한 사례 기록을 확인해 주세요."}</p>;
}

export function FarmAlertInbox({ farmId }: { farmId: string }) {
  const canWrite = useCanWrite();
  const titleId = useId();
  const [state, setState] = useState<InboxState>({ status: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
  const [saving, setSaving] = useState<string | null>(null);
  const [saveError, setSaveError] = useState("");
  const [message, setMessage] = useState("");
  const endpoint = `/farms/${encodeURIComponent(farmId)}/alerts`;

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 8000);
    let mounted = true;
    void api<FarmAlert[]>(endpoint, { signal: controller.signal }).then(
      (alerts) => { if (mounted) setState({ status: "ready", alerts }); },
      () => { if (mounted) setState({ status: "error" }); },
    ).finally(() => clearTimeout(timer));
    return () => {
      mounted = false;
      clearTimeout(timer);
      controller.abort();
    };
  }, [endpoint, requestVersion]);

  function reload() {
    setState({ status: "loading" });
    setSaveError("");
    setMessage("");
    setRequestVersion((version) => version + 1);
  }

  async function saveResponse(alertId: string, response: AlertResponse) {
    setSaving(alertId);
    setSaveError("");
    setMessage("");
    try {
      const saved = await api<{ response: AlertResponse }>(
        `${endpoint}/${encodeURIComponent(alertId)}/response`,
        { method: "PATCH", body: JSON.stringify({ response }) },
      );
      setState((current) => current.status === "ready"
        ? { status: "ready", alerts: current.alerts.map((alert) => alert.id === alertId
          ? { ...alert, response: saved.response } : alert) }
        : current);
      setMessage("알림 응답을 저장했어요.");
    } catch {
      setSaveError("알림 응답을 저장하지 못했어요. 다시 선택해 주세요.");
    } finally {
      setSaving(null);
    }
  }

  return (
    <section className={styles.inbox} aria-labelledby={titleId}>
      <div className={styles.header}>
        <h3 id={titleId}>알림함</h3>
        <button type="button" onClick={reload} disabled={state.status === "loading" || saving !== null}>
          {state.status === "error" ? "다시 불러오기" : "새로고침"}
        </button>
      </div>
      {state.status === "loading" && <p role="status">알림을 불러오는 중이에요.</p>}
      {state.status === "error" && <p role="alert">알림을 불러오지 못했어요.</p>}
      {saveError && <p role="alert">{saveError}</p>}
      {message && <p role="status">{message}</p>}
      {state.status === "ready" && (state.alerts.length ? (
        <ul className={styles.list}>
          {state.alerts.map((alert) => {
            const delivered = formatTime(alert.delivered_at);
            return <li key={alert.id} className={styles.card}>
              <article>
                <h4>{categories[alert.type]}</h4>
                <p className={styles.source}>
                  {sources[alert.basis]}
                  {alert.official_prediction === false && " · 공식 예측 아님"}
                </p>
                {detail(alert)}
                {delivered && <p className={styles.source}>
                  받은 시각 <time dateTime={alert.delivered_at}>{delivered}</time> (한국 시각)
                </p>}
                <div className={styles.actions} role="group" aria-label="알림 필요 여부">
                  {choices.map(({ value, label }) => (
                    <button
                      key={label}
                      type="button"
                      onClick={() => void saveResponse(alert.id, value)}
                      aria-pressed={alert.response === value}
                      disabled={!canWrite || saving !== null || alert.response === value}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                {saving === alert.id && <p role="status">응답을 저장하는 중이에요.</p>}
              </article>
            </li>;
          })}
        </ul>
      ) : <p>이 밭에 받은 알림이 없어요.</p>)}
    </section>
  );
}
