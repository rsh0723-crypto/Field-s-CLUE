"use client";

export type DemoFixture = {
  farm_id: string; farm_name: string; seed_key: string; synthetic: true; modified_rows: number;
  warning: string;
  cases: { id: string; season: string; status: string;
    candidates: { label: string; decision: string; reason: string }[];
    confirmations: { grade: string; note: string }[];
    actions: { label: string; status: string }[];
  }[];
  sources: { id: string; title: string; publisher: string; license: string;
    passages: { locator: string; text: string }[] }[];
};

export function DemoCases({ fixture }: { fixture: DemoFixture }) {
  if (fixture.synthetic !== true) return null;
  const status: Record<string, string> = { done: "했어요", later: "나중에", unsure: "모르겠어요" };
  return <section className="demo-cases" aria-label="합성 예시 사례">
    <h3>지난 시즌과 이번 시즌 · 합성 사례</h3>
    <p className="notice"><strong>합성 시연 자료</strong> · {fixture.warning}</p>
    {fixture.modified_rows > 0 && <p className="hint">일부 응답이나 자료는 처음 준비한 뒤 바뀐 상태예요.</p>}
    {fixture.cases.map((item) => <details key={item.id} className="case-row">
      <summary><span className="case-season">{item.season}</span><strong>합성 사례</strong>
        <span className="case-sub">{item.candidates.map((c) => c.label).join(", ")} · {item.candidates.some((c) => c.decision === "held") ? "판단 보류" : "후보 표시"}</span>
        <span className={`chip ${item.status === "closed" ? "" : "chip-forecast"}`}>{item.status === "closed" ? "기록 종료" : "추가 확인 중"}</span>
      </summary>
      <p>사례 상태: {item.status === "closed" ? "기록 종료" : "추가 확인 중"}</p>
      {item.candidates.map((candidate, index) => <div key={index}>
        <p>시스템 후보: {candidate.label} · {candidate.decision === "held" ? "판단 보류" : "후보 표시"}</p>
        <p className="hint">{candidate.reason}</p>
      </div>)}
      <p>확인 기록: {item.confirmations.length ? "합성 외부 확인 예시 있음 · 실제 기관 확인 아님" : "없음 · 시스템 후보를 확인 결과로 저장하지 않아요."}</p>
      {item.confirmations.map((confirmation, index) => <p className="hint" key={index}>{confirmation.note}</p>)}
      <ul>{item.actions.map((action, index) => <li key={index}>{action.label}: {status[action.status] || "미확인"}</li>)}</ul>
    </details>)}
    <details><summary>합성 설명 문단과 출처 구분</summary>
      {fixture.sources.map((source) => <article key={source.id}>
        <h4>{source.title}</h4><p className="hint">{source.publisher} · {source.license}</p>
        {source.passages.map((passage) => <div key={passage.locator}>
          <p className="hint">{passage.locator}</p><blockquote>{passage.text}</blockquote>
        </div>)}
      </article>)}
      <p className="hint">위 문단은 실제 방제 지침이 아니며, 검토된 공식 지침 적재는 별도 단계예요.</p>
    </details>
  </section>;
}
