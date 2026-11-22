"use client";

import { useEffect, useId, useState } from "react";
import { api } from "@/lib/api";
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

function summary(alert: FarmAlert): string {
  const { payload } = alert;
  if (alert.type === "regional") {
    const rain = Array.isArray(payload.rain_times) ? payload.rain_times.length : 0;
    return rain ? `예보 범위에 비 예보 ${rain}회` : "새 단기예보 안내";
  }
  if (alert.type === "event") {
    if (payload.status === "cancelled") return "강우 예보가 취소됐어요";
    if (payload.status === "passed") return "강우 예보 시간이 지났어요";
    const start = formatTime(payload.start_at);
    return start ? `${start}부터 비 예보` : "비 예보 전후 점검";
  }
  return typeof payload.message === "string" ? payload.message.slice(0, 40) : "우리 밭 사례 기록 알림";
}

/** Alerts as a short list; tapping one shows its details. Colour marks the three alert types. */
export function FarmAlertInbox({ farmId, limit }: { farmId: string; limit?: number }) {
  const titleId = useId();
  const [state, setState] = useState<InboxState>({ status: "loading" });
  const [requestVersion, setRequestVersion] = useState(0);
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
    setRequestVersion((version) => version + 1);
  }

  const shown = state.status === "ready" ? state.alerts.slice(0, limit ?? state.alerts.length) : [];
  return (
    <section className={styles.inbox} aria-labelledby={titleId}>
      <div className={styles.header}>
        <h3 id={titleId}>알림함</h3>
        <button type="button" className={styles.reload} onClick={reload} disabled={state.status === "loading"}>
          {state.status === "error" ? "다시 불러오기" : "새로고침"}
        </button>
      </div>
      <p className={styles.legend} aria-label="알림 종류">
        {(Object.keys(categories) as FarmAlert["type"][]).map((type) =>
          <span key={type} className={`${styles.dot} ${styles[type]}`}>{categories[type]}</span>)}
      </p>
      {state.status === "loading" && <p role="status">알림을 불러오는 중이에요.</p>}
      {state.status === "error" && <p role="alert">알림을 불러오지 못했어요.</p>}
      {state.status === "ready" && (shown.length ? (
        <ul className={styles.list}>
          {shown.map((alert) => {
            const delivered = formatTime(alert.delivered_at);
            return <li key={alert.id}>
              <details className={`${styles.card} ${styles[alert.type]}`}>
                <summary>
                  <span className={styles.kind}>{categories[alert.type]}</span>
                  <span className={styles.line}>{summary(alert)}</span>
                  {delivered && <time className={styles.time} dateTime={alert.delivered_at}>{delivered}</time>}
                </summary>
                <div className={styles.body}>
                  <p className={styles.source}>
                    {sources[alert.basis]}
                    {alert.official_prediction === false && " · 공식 예측 아님"}
                  </p>
                  {detail(alert)}
                </div>
              </details>
            </li>;
          })}
        </ul>
      ) : <p>이 밭에 받은 알림이 없어요.</p>)}
      {state.status === "ready" && limit !== undefined && state.alerts.length > limit &&
        <a className={styles.more} href="/inbox">알림 {state.alerts.length}개 모두 보기</a>}
    </section>
  );
}
