"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

type Farm = { id: string; name: string };
type CaseOption = { id: string; opened_at: string };
type Options = {
  cases: CaseOption[];
  parts: { id: string; label: string }[];
  more_cases: boolean;
  more_parts: boolean;
};
type Load<T> = { data: T; error?: never } | { error: string; data?: never };
const PAGE_SIZE = 50;

function useOptions<T>(path: string) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ path: string; attempt: number; value: Load<T> }>();
  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    api<T>(path, { signal: controller.signal }).then(
      (data) => { if (active) setResult({ path, attempt, value: { data } }); },
      () => {
        if (active) setResult({ path, attempt, value: { error: "목록을 불러오지 못했어요." } });
      },
    ).finally(() => clearTimeout(timeout));
    return () => { active = false; clearTimeout(timeout); controller.abort(); };
  }, [path, attempt]);
  return {
    value: result?.path === path && result.attempt === attempt ? result.value : undefined,
    retry: () => setAttempt((value) => value + 1),
  };
}

const openedDate = new Intl.DateTimeFormat("ko-KR", {
  dateStyle: "short", timeStyle: "short", timeZone: "Asia/Seoul",
});

export function CasePhotoUpload({ bytes, uploadId, onUploading, farmId: fixedFarm, initialCase }: {
  bytes: Blob; uploadId: string; onUploading: (value: boolean) => void;
  /** A case just created on this screen (symptom check), selected first. */
  initialCase?: CaseOption;
  /** When the screen already has a selected farm (Clue, Today), skip the farm picker. */
  farmId?: string;
}) {
  const farms = useOptions<Farm[]>("/farms");
  const [farmId, setFarmId] = useState(fixedFarm ?? "");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  function updateSaving(value: boolean) {
    setSaving(value);
    onUploading(value);
  }
  return (
    <div>
      <h3>사례에 사진 첨부</h3>
      {!farms.value && <p role="status">밭 목록을 불러오고 있어요.</p>}
      {farms.value?.error && (
        <div role="alert"><p>{farms.value.error}</p>
          <button type="button" onClick={farms.retry}>밭 목록 다시 불러오기</button>
        </div>
      )}
      {farms.value?.data?.length === 0 && <p>등록된 밭이 없어요.</p>}
      {!fixedFarm && !!farms.value?.data?.length && (
        <label>사진을 첨부할 밭
          <select value={farmId} onChange={(event) => setFarmId(event.target.value)} disabled={saving || saved}>
            <option value="">밭 선택</option>
            {farms.value.data.map((farm) => <option key={farm.id} value={farm.id}>{farm.name}</option>)}
          </select>
        </label>
      )}
      {farmId && (
        <UploadForm key={farmId} farmId={farmId} bytes={bytes} uploadId={uploadId}
          initialCase={farmId === fixedFarm ? initialCase : undefined}
          saving={saving} saved={saved} onSaving={updateSaving} onSaved={() => setSaved(true)} />
      )}
    </div>
  );
}

function UploadForm({ farmId, bytes, uploadId, initialCase, saving, saved, onSaving, onSaved }: {
  farmId: string; bytes: Blob; uploadId: string; initialCase?: CaseOption; saving: boolean; saved: boolean;
  onSaving: (value: boolean) => void; onSaved: () => void;
}) {
  const [caseOffset, setCaseOffset] = useState(0);
  const [partOffset, setPartOffset] = useState(0);
  const [caseId, setCaseId] = useState(initialCase?.id ?? "");
  const [partId, setPartId] = useState("");
  const [quality, setQuality] = useState("");
  const [message, setMessage] = useState("");
  const [registering, setRegistering] = useState(false);
  const [registeredCase, setRegisteredCase] = useState<CaseOption | undefined>(initialCase);
  const inFlight = useRef(false);
  const base = `/farms/${encodeURIComponent(farmId)}/cases`;
  const options = useOptions<Options>(`${base}/photo-options?case_offset=${caseOffset}&part_offset=${partOffset}`);
  const data = options.value?.data;
  const caseOptions = data && caseOffset === 0 && registeredCase
    ? [registeredCase, ...data.cases.filter((item) => item.id !== registeredCase.id)]
    : data?.cases;

  async function upload() {
    if (!data || !caseId || !partId || !quality || saving || saved || registering || inFlight.current) return;
    inFlight.current = true;
    onSaving(true);
    setMessage("");
    try {
      const query = new URLSearchParams({ part_entity_id: partId, quality, upload_id: uploadId });
      await api<unknown>(`${base}/${encodeURIComponent(caseId)}/photos?${query}`, {
        method: "POST", headers: { "Content-Type": "image/jpeg" }, body: bytes,
        signal: AbortSignal.timeout(30000),
      });
      onSaved();
      setMessage("사례에 사진을 저장했어요.");
    } catch (error) {
      if (error instanceof Error && !(error instanceof TypeError) && !(error instanceof DOMException)) {
        setMessage(error.message);
      } else {
        setMessage("연결을 확인하고 같은 사례·부위·품질로 다시 저장해 주세요. 같은 요청은 한 번만 저장돼요.");
      }
    } finally {
      inFlight.current = false;
      onSaving(false);
    }
  }

  if (!options.value) return <p role="status">사례와 부위를 불러오고 있어요.</p>;
  if (!data) return (
    <div role="alert"><p>{options.value.error}</p>
      <button type="button" onClick={options.retry}>다시 불러오기</button>
    </div>
  );
  return (
    <>
      {!saved && (registering ? (
        <RegisterCase base={base} saving={saving} onSaving={onSaving} onCancel={() => {
          setRegistering(false);
          options.retry();
        }} onRegistered={(created) => {
          setRegisteredCase(created);
          setCaseOffset(0);
          setCaseId(created.id);
          setRegistering(false);
          setMessage("새 사례를 등록했어요. 사진 부위와 품질을 선택해 주세요.");
          options.retry();
        }} />
      ) : (
        <button type="button" onClick={() => setRegistering(true)} disabled={saving}>새 사례 등록</button>
      ))}
      <form onSubmit={(event) => { event.preventDefault(); void upload(); }}>
      <fieldset disabled={saving || saved || registering}>
        <legend>첨부 정보</legend>
        <label>사례
          <select value={caseId} onChange={(event) => setCaseId(event.target.value)} required>
            <option value="">{caseOptions?.length ? "사례 선택" : "등록된 사례 없음"}</option>
            {caseOptions?.map((item) => (
              <option key={item.id} value={item.id}>
                {openedDate.format(new Date(item.opened_at))} · {item.id.slice(0, 8)}
              </option>
            ))}
          </select>
        </label>
        <PageButtons label="사례" offset={caseOffset} more={data.more_cases}
          onPage={(offset) => { setCaseId(""); setCaseOffset(offset); }} />
        <label>사진 부위
          <select value={partId} onChange={(event) => setPartId(event.target.value)} required>
            <option value="">{data.parts.length ? "부위 선택" : "등록된 부위 없음"}</option>
            {data.parts.map((part) => <option key={part.id} value={part.id}>{part.label}</option>)}
          </select>
        </label>
        <PageButtons label="부위" offset={partOffset} more={data.more_parts}
          onPage={(offset) => { setPartId(""); setPartOffset(offset); }} />
        <label>사진 품질
          <select value={quality} onChange={(event) => setQuality(event.target.value)} required>
            <option value="">품질 선택</option>
            <option value="ok">확인할 수 있어요</option>
            <option value="retake">다시 찍어야 해요</option>
            <option value="unreadable">판독하기 어려워요</option>
          </select>
        </label>
        <button type="submit" disabled={!caseId || !partId || !quality || saving || saved}>
          {saving ? "사진 저장 중" : "사례에 사진 저장"}
        </button>
      </fieldset>
      {message && <p role="status">{message}</p>}
      </form>
    </>
  );
}

function RegisterCase({ base, saving, onSaving, onCancel, onRegistered }: {
  base: string; saving: boolean; onSaving: (value: boolean) => void;
  onCancel: () => void; onRegistered: (created: CaseOption) => void;
}) {
  const [season, setSeason] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState("");
  const requestId = useRef<string | null>(null);
  const inFlight = useRef(false);

  async function register() {
    const label = season.trim();
    if (inFlight.current || !label) return;
    inFlight.current = true;
    requestId.current ??= crypto.randomUUID();
    setSubmitted(true);
    setError("");
    onSaving(true);
    try {
      const created = await api<CaseOption>(base, {
        method: "POST", body: JSON.stringify({ registration_id: requestId.current, season: label }),
      });
      onRegistered(created);
    } catch {
      setError("사례 등록을 확인하지 못했어요. 같은 내용으로 다시 시도할 수 있어요.");
    } finally {
      inFlight.current = false;
      onSaving(false);
    }
  }

  return (
    <form onSubmit={(event) => { event.preventDefault(); void register(); }}>
      <fieldset disabled={saving}>
        <legend>새 사례 등록</legend>
        <label>작기 이름
          <input value={season} onChange={(event) => setSeason(event.target.value)}
            maxLength={32} required readOnly={submitted} placeholder="예: 2026 봄" />
        </label>
        <button type="submit" disabled={!season.trim()}>{saving ? "등록 중" : "사례 등록"}</button>
        <button type="button" onClick={onCancel}>닫기</button>
      </fieldset>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}

function PageButtons({ label, offset, more, onPage }: {
  label: string; offset: number; more: boolean; onPage: (offset: number) => void;
}) {
  return (
    <>
      {offset > 0 && <button type="button" onClick={() => onPage(offset - PAGE_SIZE)}>이전 {label}</button>}
      {more && <button type="button" onClick={() => onPage(offset + PAGE_SIZE)}>다음 {label}</button>}
    </>
  );
}
