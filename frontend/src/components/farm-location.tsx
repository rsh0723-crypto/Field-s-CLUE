"use client";

import { type FormEvent, useEffect, useId, useRef, useState } from "react";
import { api, apiRequest } from "@/lib/api";
import { useCanWrite } from "@/components/demo-access";
import styles from "./farm-location.module.css";

type Location = { grid_nx: number; grid_ny: number; version: number };
type AddressCandidate = {
  selection_token: string; address: string; address_type: "REGION_ADDR" | "ROAD_ADDR";
  grid_nx: number; grid_ny: number;
};
type View =
  | { status: "loading" | "error" }
  | { status: "ready"; location: Location | null };

export function FarmLocation({ farmId }: { farmId: string }) {
  const canWrite = useCanWrite();
  const heading = useId();
  const help = useId();
  const endpoint = `/farms/${encodeURIComponent(farmId)}/location`;
  const [view, setView] = useState<View>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState(false);
  const [searching, setSearching] = useState(false);
  const [query, setQuery] = useState("");
  const [candidates, setCandidates] = useState<AddressCandidate[] | null>(null);
  const [selected, setSelected] = useState("");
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
    setCandidates(null);
    setSelected("");
    setAttempt((previous) => previous + 1);
  }

  async function searchAddress(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pendingSave.current) return;
    const request = new AbortController();
    pendingSave.current = request;
    const timer = setTimeout(() => request.abort(), 8000);
    setSearching(true); setError(""); setMessage(""); setCandidates(null); setSelected("");
    try {
      const results = await api<AddressCandidate[]>(`${endpoint}/address-search`, {
        method: "POST", signal: request.signal,
        body: JSON.stringify({ query: query.trim(), confirmed_external_lookup: true }),
      });
      if (pendingSave.current === request) setCandidates(results);
    } catch (error) {
      if (pendingSave.current === request) {
        setError(error instanceof Error && error.name !== "AbortError"
          ? error.message : "검색 응답이 늦어요. 잠시 후 다시 검색해 주세요.");
      }
    } finally {
      clearTimeout(timer);
      if (pendingSave.current === request) {
        pendingSave.current = null;
        setSearching(false);
      }
    }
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
      setError("위도·경도에 예보 격자를 넣으면 안 돼요. 예: 위도 36.6, 경도 128.7. 주소 검색도 사용할 수 있어요.");
      return;
    }
    await persist({ latitude, longitude }, endpoint, form);
  }

  async function saveAddress() {
    if (!selected) return;
    await persist({ selection_token: selected }, `${endpoint}/address`);
  }

  async function persist(body: object, path: string, form?: HTMLFormElement) {
    if (view.status !== "ready" || needsReload || pendingSave.current) return;
    const request = new AbortController();
    pendingSave.current = request;
    const timer = setTimeout(() => request.abort(), 8000);
    setSaving(true);
    setError("");
    try {
      const response = await apiRequest(path, {
        method: path === endpoint ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...body, version: view.location?.version ?? 0 }),
        cache: "no-store",
        signal: request.signal,
      });
      if (pendingSave.current !== request) return;
      if (response.status === 409) {
        setNeedsReload(true);
        setError("밭 위치가 변경됐어요. 최신 격자를 다시 불러온 뒤 저장해 주세요.");
      } else if (response.status === 422) {
        setError("입력한 위치가 기상청 예보 격자 범위에 있는지 확인해 주세요.");
      } else if (response.status === 410) {
        setCandidates(null); setSelected("");
        setError("검색 결과가 만료됐어요. 주소를 다시 검색하고 선택해 주세요.");
      } else if (!response.ok) {
        throw new Error();
      } else {
        const location: Location = await response.json();
        if (pendingSave.current !== request) return;
        form?.reset();
        setCandidates(null); setSelected(""); setQuery("");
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
        <button type="button" onClick={reload} disabled={view.status === "loading" || saving || searching}>
          최신 격자 다시 불러오기
        </button>
      )}
      {view.status === "ready" && !canWrite && <p className="hint">주소와 정확한 좌표 대신 5 km 예보 격자만 표시해요. 밭 실측 기상과는 다를 수 있어요.</p>}
      {view.status === "ready" && canWrite && (
        <>
        <form onSubmit={searchAddress} autoComplete="off" className={styles.form}>
          <fieldset disabled={!canWrite || saving || searching || needsReload}>
            <legend>주소로 밭 위치 찾기</legend>
            <label>도로명 또는 지번주소
              <input name="address" type="search" minLength={5} maxLength={200} required
                placeholder="시·군·읍면동과 도로명·번지 입력" value={query}
                onChange={(event) => {
                  setQuery(event.target.value); setCandidates(null); setSelected("");
                }} />
            </label>
            <p className="hint">밭은 지번주소로도 찾을 수 있어요. 리 이름만 입력하기보다 번지까지 입력해 주세요.</p>
            <label className="checkbox">
              <input type="checkbox" required name="address-consent" />
              주소를 카카오에 전송해 위치를 검색하는 데 동의해요.
            </label>
            <button type="submit">{searching ? "주소 찾는 중" : "주소 검색"}</button>
          </fieldset>
        </form>
        {candidates !== null && (candidates.length === 0 ? (
          <p role="status">건물·지번 단위의 주소를 찾지 못했어요. 도로명과 건물번호 또는 지번을 확인해 주세요.</p>
        ) : (
          <fieldset className={styles.results} disabled={!canWrite || saving || searching || needsReload}>
            <legend>검색 결과에서 밭 주소 선택</legend>
            {candidates.map((candidate) => <label className={styles.choice} key={candidate.selection_token}>
              <input type="radio" name="address-result" value={candidate.selection_token}
                checked={selected === candidate.selection_token}
                onChange={() => setSelected(candidate.selection_token)} />
              <span>{candidate.address}<small>
                {candidate.address_type === "ROAD_ADDR" ? "도로명주소" : "지번주소"}
                {" · 예보 격자 "}{candidate.grid_nx}, {candidate.grid_ny}
              </small></span>
            </label>)}
            <p className="hint">주소 기준점이 밭의 정확한 경계와 다를 수 있어요. 검색 결과는 5분 동안 유효해요.</p>
            <button type="button" disabled={!selected} onClick={() => void saveAddress()}>
              {saving ? "저장하는 중" : "선택한 주소로 밭 위치 저장"}
            </button>
          </fieldset>
        ))}
        <p className="hint">선택한 주소를 위도·경도로 변환해 저장하고, 화면에는 5 km 예보 격자만 표시해요. 주소 검색 제공: Kakao Local.</p>
        <details className={styles.manual}><summary>주소를 찾지 못했나요? 좌표 직접 입력</summary>
        <form method="post" onSubmit={save} autoComplete="off" className={styles.form}>
          <p id={help} className="hint">예보 격자 X·Y가 아닌 위도·경도(WGS84 십진수)를 입력하세요. 안동 부근은 위도 약 36, 경도 약 128이에요.</p>
          <fieldset disabled={!canWrite || saving || searching || needsReload}>
            <legend>{view.location ? "밭 위치 변경" : "밭 위치 등록"}</legend>
            <div className={styles.fields}>
              <label>위도<input name="latitude" type="number" inputMode="decimal" step="any"
                min="-90" max="90" placeholder="예: 36.6" required aria-describedby={help} /></label>
              <label>경도<input name="longitude" type="number" inputMode="decimal" step="any"
                min="-180" max="180" placeholder="예: 128.7" required aria-describedby={help} /></label>
            </div>
            <button type="submit">{saving ? "저장하는 중" : "밭 위치 저장"}</button>
          </fieldset>
        </form>
        </details>
        </>
      )}
    </section>
  );
}
