"use client";

import { FormEvent, useEffect, useState } from "react";
import { api } from "@/lib/api";

type Source = {
  id: string; title: string; source_url: string; publisher: string; source_kind: string;
  crop: string; disease: string; published_on: string | null; imported_at: string;
  rights_note: string; active: boolean; revision: string; passage_count: number;
};
type Hit = { passage_id: string; ordinal: number; section: string; locator: string; text: string; document: Source };
type Result = { status: string; message: string; hits: Hit[]; searched_passages: number; generated_answer: false };

export function GuidelineSearch({ farmId }: { farmId: string }) {
  const [sources, setSources] = useState<Source[]>([]);
  const [result, setResult] = useState<Result | null>(null);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState("guideline");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [confirmed, setConfirmed] = useState(false);

  useEffect(() => {
    let active = true;
    api<Source[]>("/knowledge/documents").then(
      (next) => { if (active) setSources(next); },
      (e: Error) => { if (active) setError(e.message); },
    ).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  async function refreshSources() {
    const next = await api<Source[]>("/knowledge/documents");
    setSources(next); setResult(null);
  }

  async function search(value: string) {
    if (!value.trim()) return;
    setQuery(value); setBusy(true); setError(""); setMessage(""); setResult(null);
    try { setResult(await api<Result>("/knowledge/search", { method: "POST", body: JSON.stringify({ query: value, crop: "고추", disease: "탄저병", limit: 5 }) })); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function reuse() {
    setBusy(true); setError(""); setMessage("");
    try {
      await api<Source>("/knowledge/from-checklist", { method: "POST", body: JSON.stringify({ farm_id: farmId, confirmed_rights: confirmed }) });
      await refreshSources(); setConfirmed(false);
      setMessage("점검함의 NCPMS 근거를 검색 자료로 가져왔어요. 방제방법이 없다면 아래에서 지침 또는 상세 JSON을 추가해 주세요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  async function importSource(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    setBusy(true); setError(""); setMessage("");
    try {
      const file = values.get("file");
      let content = String(values.get("content") || "");
      let ncpms = null;
      if (file instanceof File && file.size) {
        if (file.size > 1000000) throw new Error("파일은 1MB 이하여야 해요.");
        if (kind === "guideline" && !/\.(txt|md)$/i.test(file.name)) throw new Error("지침 본문은 TXT 또는 MD 파일로 선택해 주세요.");
        if (kind === "ncpms_detail" && !/\.json$/i.test(file.name)) throw new Error("NCPMS 상세 JSON 파일을 선택해 주세요.");
        const text = (await file.text()).replace(/^\uFEFF/, "");
        if (kind === "ncpms_detail") {
          try { ncpms = JSON.parse(text); } catch { throw new Error("NCPMS 상세 JSON 형식을 확인해 주세요."); }
        } else {
          if (content.trim()) throw new Error("본문 입력과 텍스트 파일 중 하나만 사용해 주세요.");
          content = text;
        }
      }
      if (kind === "ncpms_detail" && !ncpms) throw new Error("NCPMS 상세 JSON 파일을 선택해 주세요.");
      const payload = {
        kind, title: kind === "ncpms_detail" ? "고추 탄저병 · NCPMS 상세 원문" : values.get("title"),
        source_url: kind === "ncpms_detail" ? "https://ncpms.rda.go.kr/" : values.get("source_url"),
        publisher: kind === "ncpms_detail" ? "농촌진흥청 NCPMS" : values.get("publisher"),
        crop: "고추", disease: "탄저병", published_on: values.get("published_on") || null,
        rights_note: values.get("rights_note"), confirmed_rights: values.get("rights") === "on",
        confirmed_scope: values.get("rights") === "on", content, ncpms,
      };
      const body = JSON.stringify(payload);
      if (new Blob([body]).size > 1200000) throw new Error("전송할 자료는 1.2MB 이하여야 해요.");
      const imported = await api<Source>("/knowledge/documents", { method: "POST", body });
      await refreshSources(); form.reset(); setKind("guideline");
      setMessage(imported.active ? `자료를 ${imported.passage_count}개 문단으로 저장했어요. 검색해 보세요.` : "이전 판본으로 보관했어요. 현재 검색 판본은 그대로 유지했어요.");
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <section className="guideline-search" aria-labelledby="guideline-title">
    <h3 id="guideline-title">고추 탄저병 · 근거 찾아보기</h3>
    <p className="hint">등록한 자료의 원문 문단을 찾아요. AI가 답을 생성하거나 병 진단·위험도·약제를 결정하지 않아요.</p>
    <p role="status" aria-live="polite">{message}</p>
    {error && <p role="alert">{error}</p>}
    <form onSubmit={(e) => { e.preventDefault(); void search(query); }}>
      <fieldset disabled={busy || loading}><legend>궁금한 내용 검색</legend>
        <label>고추 탄저병 질문<input value={query} onChange={(e) => setQuery(e.target.value)} maxLength={200} required placeholder="예: 비가 오면 어떻게 퍼지나요?" /></label>
        <button type="submit">근거 검색</button>
      </fieldset>
    </form>
    <div className="status-buttons">{["탄저병 증상", "비가 오면 어떻게 퍼지나요", "예방 방법"].map((example) => <button type="button" key={example} disabled={busy || loading} onClick={() => void search(example)}>{example}</button>)}</div>
    {busy && <p>처리 중이에요.</p>}
    {result && <div className="search-results"><p role="status">{result.message}</p>
      <ul className="records">{result.hits.map((hit, index) => <li key={hit.passage_id}><article>
        <h4>[{index + 1}] {hit.document.title} · {hit.section}</h4>
        <blockquote className="record-note">{hit.text}</blockquote>
        <p className="hint">출처: {hit.document.publisher} · <a href={hit.document.source_url} target="_blank" rel="noreferrer">{hit.document.source_kind === "ncpms_detail" ? "NCPMS 제공처 열기" : "원문 열기"}</a><br />발행일: {hit.document.published_on || "제공되지 않음"}<br />가져온 시각: {new Date(hit.document.imported_at).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" })} (한국 시각)<br />문단 {hit.ordinal} · {hit.locator}<br />판본 {hit.document.revision} · 근거 ID {hit.passage_id}</p>
        <details><summary>자료 이용 조건 메모</summary><p className="record-note">{hit.document.rights_note}</p></details>
      </article></li>)}</ul>
    </div>}
    <details className="sources"><summary>검색 자료 {sources.length}개 확인·추가</summary>
      <p className="hint">고추 탄저병 자료만 등록해 주세요. 이 기기의 시험밭들이 검색 자료를 공유합니다. 다른 작물이나 다른 병의 문단은 별도로 분리해 주세요.</p>
      {!!sources.length && <ul>{sources.map((source) => <li key={source.id}>{source.title} · {source.passage_count}문단 · {source.revision}</li>)}</ul>}
      <button type="button" disabled={busy || loading} onClick={() => { setBusy(true); setError(""); void refreshSources().catch((e: Error) => setError(e.message)).finally(() => setBusy(false)); }}>자료 목록 새로고침</button>
      <fieldset disabled={busy || loading}><legend>기존 점검함 근거로 시작</legend>
        <p className="hint">파일 없이 저장된 NCPMS 근거를 가져올 수 있어요. 증상·발생생태만 있다면 예방·방제 질문에는 근거가 없을 수 있어요.</p>
        <label className="checkbox"><input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />점검함 자료를 검색에 재사용할 수 있음을 확인했어요.</label>
        <button type="button" disabled={!confirmed || busy || loading} onClick={() => void reuse()}>점검함 근거 가져오기</button>
      </fieldset>
      <form onSubmit={importSource}><fieldset disabled={busy || loading}><legend>방제 지침 또는 NCPMS 상세 추가</legend>
        <label>자료 종류<select aria-label="자료 종류" value={kind} onChange={(e) => setKind(e.target.value)}><option value="guideline">방제 지침 텍스트</option><option value="ncpms_detail">NCPMS 상세 JSON</option></select></label>
        {kind === "guideline" && <>
          <label>문서 제목<input name="title" required maxLength={200} placeholder="고추 탄저병 방제 지침" /></label>
          <label>공식 원문 URL<input name="source_url" type="url" required maxLength={2048} placeholder="https://www.rda.go.kr/..." /></label>
          <label>발행 기관<input name="publisher" required maxLength={120} placeholder="원문에 적힌 기관명" /></label>
          <label>고추 탄저병 본문<textarea name="content" rows={6} maxLength={200000} placeholder="원문에서 고추 탄저병 제목과 해당 내용만 복사하세요. 또는 아래에서 UTF-8 텍스트 파일을 선택하세요." /></label>
        </>}
        <label>{kind === "guideline" ? "본문 파일 (선택, TXT·MD)" : "NCPMS 상세 JSON 파일"}<input name="file" type="file" accept={kind === "guideline" ? ".txt,.md" : ".json"} required={kind === "ncpms_detail"} /></label>
        <label>원자료 발행일 (알 때만)<input name="published_on" type="date" /></label>
        <label>자료 이용 조건·출처 확인 메모<textarea name="rights_note" required minLength={3} maxLength={1000} rows={2} placeholder="원문에서 확인한 이용 조건이나 허락 근거를 적어 주세요." /></label>
        <label className="checkbox"><input name="rights" type="checkbox" required />이 자료의 이용 조건과 고추 탄저병 범위를 직접 확인했어요.</label>
        <p className="hint">API 키·.env·농가 개인정보는 넣지 마세요. 파일 전체 CSV·PDF·HWP 자동 추출은 아직 지원하지 않아요. 원문 URL을 입력해도 자동으로 웹을 수집하지 않아요.</p>
        <button type="submit">문단으로 나누어 저장</button>
      </fieldset></form>
    </details>
  </section>;
}
