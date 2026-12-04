"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { useFarms } from "@/components/app/farm-context";
import { api } from "@/lib/api";
import { groupBySource, type ReferenceSearch, type ReferenceSource } from "@/lib/references";

const acquisitions: Record<ReferenceSource["acquisition"], string> = {
  saved_copy: "이전에 확보한 본문",
  web_capture: "웹 원문 저장본",
  file_download: "공식 파일 내려받기",
  api_response: "기관 API 응답",
};
const time = (value: string) => new Date(value).toLocaleString("ko-KR", { timeZone: "Asia/Seoul" });

export function OfficialReferences() {
  const { farm } = useFarms();
  const [data, setData] = useState<ReferenceSearch | null>(null);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const search = useCallback(async (q: string) => {
    setLoading(true); setError("");
    try { setData(await api<ReferenceSearch>(`/knowledge/references?q=${encodeURIComponent(q)}`)); }
    catch (e) { setError((e as Error).message); setData(null); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => {
    let active = true;
    api<ReferenceSearch>("/knowledge/references").then(
      (next) => { if (active) setData(next); },
      (e: Error) => { if (active) setError(e.message); },
    ).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void search(query.trim());
  }

  return <section className="official-references" aria-labelledby="official-references-title">
    <h3 id="official-references-title">공식 원문 참고 · {farm?.crop ?? "작물"} 병</h3>
    <p className="notice"><strong>원문 참고 열람 · 전문가 검토 전</strong> · 위 점검표의 판단 근거와 별개예요. 병명 확정·위험 판단·약제 선택에 사용하지 않아요.</p>
    <form onSubmit={submit} role="search">
      <label>원문에서 찾을 말<input value={query} maxLength={200} onChange={(e) => setQuery(e.target.value)} placeholder="예: 잔재물, 과실, 비" /></label>
      <button type="submit" disabled={loading}>원문 찾기</button>
    </form>
    {loading && <p>불러오는 중이에요.</p>}
    {error && <div role="alert"><p>{error}</p><button type="button" onClick={() => void search(query.trim())}>다시 불러오기</button></div>}
    {!loading && !error && data && data.status !== "found" && <p role="status">{data.message}</p>}
    {!loading && !error && data?.status === "found" && <>
      <p className="hint">{data.query ? `‘${data.query}’ 관련 문단 ${data.total}개 (일치하는 단어 수 순)` : `적재된 문단 ${data.total}개`}{data.total > data.results.length ? ` 중 ${data.results.length}개 표시` : ""}</p>
      {groupBySource(data.results).map(({ source, passages }) => <article key={source.id} className="reference-source">
        <h4>{source.title}</h4>
        <dl className="reference-meta">
          <dt>제공기관</dt><dd>{source.publisher}</dd>
          <dt>출처</dt><dd>{source.browsable
            ? <a href={source.url} target="_blank" rel="noreferrer">{source.url}</a>
            : <>{source.url}<br /><span className="hint">기관 API 서비스 주소예요. 키 없이 브라우저로 열면 오류가 표시돼요. 본문 출처를 식별하는 주소로 보관해요.</span></>}</dd>
          <dt>확보 방식</dt><dd>{acquisitions[source.acquisition]} · {source.acquisition_note}</dd>
          <dt>원문 수집 시각</dt><dd>{source.collected_at ? `${time(source.collected_at)} (한국 시각)` : "확인되지 않음"}</dd>
          <dt>원자료 기준일</dt><dd>{source.source_date ?? "확인되지 않음"}</dd>
          <dt>DB 적재 시각</dt><dd>{time(source.loaded_at)} (한국 시각) · 최신 수집을 뜻하지 않아요</dd>
          <dt>이용 조건</dt><dd>{source.license}{source.license_status === "unconfirmed" ? " · 확인 필요" : ""}</dd>
        </dl>
        {passages.map((item) => <div key={item.passage_id} className="reference-passage">
          <p className="hint">{item.locator}</p>
          <blockquote cite={source.browsable ? source.url : undefined}>{item.text}</blockquote>
        </div>)}
      </article>)}
    </>}
    {data && <p className="hint">{data.notice} <a href={data.pesticide_lookup_url} target="_blank" rel="noreferrer">농약안전정보시스템에서 등록 정보 확인</a></p>}
  </section>;
}
