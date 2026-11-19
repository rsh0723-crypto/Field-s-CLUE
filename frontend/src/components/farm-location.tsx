"use client";

import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { api, apiBaseUrl } from "@/lib/api";
import styles from "./farm-location.module.css";

type Location = { grid_nx: number; grid_ny: number; version: number };
type View =
  | { status: "loading" | "error" }
  | { status: "ready"; location: Location | null };

export function FarmLocation({ farmId }: { farmId: string }) {
  const heading = useId();
  const help = useId();
  const endpoint = `/farms/${encodeURIComponent(farmId)}/location`;
  const [view, setView] = useState<View>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [needsReload, setNeedsReload] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const pendingSave = useRef<AbortController | null>(null);

  useEffect(() => {
    const request = new AbortController();
    const timer = setTimeout(() => request.abort(), 8000);
    let active = true;
    void api<Location | null>(endpoint, { signal: request.signal }).then(
      (location) => {
        if (active) {
          setView({ status: "ready", location });
          setNeedsReload(false);
        }
      },
      () => { if (active) setView({ status: "error" }); },
    ).finally(() => clearTimeout(timer));
    return () => {
      active = false;
      clearTimeout(timer);
      request.abort();
      pendingSave.current?.abort();
      pendingSave.current = null;
    };
  }, [endpoint, attempt]);

  function reload() {
    setView({ status: "loading" });
    setError("");
    setMessage("");
    setAttempt((previous) => previous + 1);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (view.status !== "ready" || needsReload || pendingSave.current) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    const rawLatitude = String(data.get("latitude") ?? "").trim();
    const rawLongitude = String(data.get("longitude") ?? "").trim();
    const latitude = Number(rawLatitude);
    const longitude = Number(rawLongitude);
    setMessage("");
    if (
      !rawLatitude || !rawLongitude || !Number.isFinite(latitude) ||
      !Number.isFinite(longitude) || Math.abs(latitude) >= 90 || Math.abs(longitude) > 180
    ) {
      setError("위도와 경도를 범위에 맞는 십진수로 입력해 주세요.");
      return;
    }

    const request = new AbortController();
    pendingSave.current = request;
    const timer = setTimeout(() => request.abort(), 8000);
    setSaving(true);
    setError("");
    try {
      const response = await fetch(`${apiBaseUrl()}${endpoint}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ latitude, longitude, version: view.location?.version ?? 0 }),
        cache: "no-store",
        signal: request.signal,
      });
      if (pendingSave.current !== request) return;
      if (response.status === 409) {
        setNeedsReload(true);
        setError("밭 위치가 변경됐어요. 최신 격자를 다시 불러온 뒤 저장해 주세요.");
      } else if (response.status === 422) {
        setError("입력한 위치가 기상청 예보 격자 범위에 있는지 확인해 주세요.");
      } else if (!response.ok) {
        throw new Error();
      } else {
        const location: Location = await response.json();
        if (pendingSave.current !== request) return;
        form.reset();
        setView({ status: "ready", location });
        setMessage("밭 위치를 저장했어요.");
      }
    } catch {
      if (pendingSave.current !== request) return;
      setNeedsReload(true);
      setError("저장 결과를 확인하지 못했어요. 최신 격자를 다시 불러와 주세요.");
    } finally {
      clearTimeout(timer);
      if (pendingSave.current === request) {
        pendingSave.current = null;
        setSaving(false);
      }
    }
  }

  return (
    <section className={styles.panel} aria-labelledby={heading}>
      <h3 id={heading}>밭 위치</h3>
      {view.status === "loading" && <p role="status">예보 격자를 불러오는 중이에요.</p>}
      {view.status === "error" && <p role="alert">예보 격자를 불러오지 못했어요.</p>}
      {view.status === "ready" && (view.location ? (
        <dl className={styles.grid}>
          <dt>기상청 예보 격자</dt>
          <dd>X {view.location.grid_nx} · Y {view.location.grid_ny}</dd>
          <dt>저장 버전</dt>
          <dd>{view.location.version}</dd>
        </dl>
      ) : <p>등록된 밭 위치가 없어요.</p>)}
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
      {(view.status === "error" || needsReload) && (
        <button type="button" onClick={reload} disabled={view.status === "loading" || saving}>
          최신 격자 다시 불러오기
        </button>
      )}
      {view.status === "ready" && (
        <form method="post" onSubmit={save} autoComplete="off" className={styles.form}>
          <p id={help} className="hint">위도와 경도(WGS84 십진수)를 입력하세요. 저장한 뒤에는 예보 격자만 표시돼요.</p>
          <fieldset disabled={saving || needsReload}>
            <legend>{view.location ? "밭 위치 변경" : "밭 위치 등록"}</legend>
            <div className={styles.fields}>
              <label>위도<input name="latitude" type="number" inputMode="decimal" step="any"
                min="-90" max="90" required aria-describedby={help} /></label>
              <label>경도<input name="longitude" type="number" inputMode="decimal" step="any"
                min="-180" max="180" required aria-describedby={help} /></label>
            </div>
            <button type="submit">{saving ? "저장하는 중" : "밭 위치 저장"}</button>
          </fieldset>
        </form>
      )}
    </section>
  );
}
