"use client";

import { useCallback, useEffect, useRef, useState } from "react";

type Status = "checking" | "connected" | "unavailable";
const labels: Record<Status, string> = {
  checking: "연결을 확인하고 있어요",
  connected: "서비스 서버와 연결되었어요",
  unavailable: "서비스 서버에 연결하지 못했어요",
};

export function ConnectionStatus() {
  const [status, setStatus] = useState<Status>("checking");
  const controller = useRef<AbortController | null>(null);
  const check = useCallback(async () => {
    controller.current?.abort();
    const request = new AbortController();
    controller.current = request;
    const timer = setTimeout(() => request.abort(), 5000);
    async function fetchHealth() {
      const base = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";
      const response = await fetch(`${base.replace(/\/$/, "")}/health`, { signal: request.signal, cache: "no-store" });
      if (!response.ok) throw new Error("Health request failed");
      const data: unknown = await response.json();
      if (!data || typeof data !== "object" || !("status" in data) || data.status !== "ok" || !("service" in data) || data.service !== "fields-clue-api") {
        throw new Error("Unexpected health response");
      }
    }
    await fetchHealth().then(
      () => { if (controller.current === request) setStatus("connected"); },
      () => { if (controller.current === request) setStatus("unavailable"); },
    ).finally(() => clearTimeout(timer));
  }, []);

  useEffect(() => {
    void check();
    return () => {
      controller.current?.abort();
      controller.current = null;
    };
  }, [check]);

  return (
    <section className="connection" aria-labelledby="connection-title">
      <h2 id="connection-title">서비스 연결</h2>
      <p role="status" aria-live="polite" className={`status ${status}`}><span aria-hidden="true" className="dot" />{labels[status]}</p>
      {status === "unavailable" && <p className="hint">잠시 후 다시 확인해 주세요.</p>}
      <button onClick={() => { setStatus("checking"); void check(); }} disabled={status === "checking"}>다시 확인</button>
    </section>
  );
}
