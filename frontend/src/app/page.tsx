import { FarmJournal } from "@/components/farm-journal";
import Link from "next/link";
import { Wordmark } from "@/components/brand/logo";
import { ConnectionStatus } from "@/components/connection-status";
import { AndroidCamera } from "@/components/android-camera";
import { DemoAccess, DemoWriteAccess } from "@/components/demo-access";

export default function Home() {
  return (
    <main>
      <header><Link href="/" className="brand" aria-label="밭의단서 처음 화면"><Wordmark size={36} /></Link><span className="tag">고추 농가를 위한 첫걸음</span></header>
      <section className="intro">
        <p className="eyebrow">오늘의 기록, 다음 계절의 준비</p>
        <h1>내 밭을 이해하는<br />작은 단서를 모아요.</h1>
        <p className="description">지난 작업과 날씨를 함께 돌아보고,<br />다음에 확인할 일을 차근차근 챙깁니다.</p>
        <a className="demo-start" href="#demo-access">데모 체험 시작</a>
        <div className="notice">기록 → 점검 근거 → 지역 토양 정보를 순서대로 둘러보세요.<br />기상 기반 자체 점검이며, 병의 확정 진단이나 농약 처방을 제공하지 않아요.</div>
      </section>
      <section aria-labelledby="journey-title" className="journey">
        <h2 id="journey-title">밭의단서와 함께할 일</h2>
        <ol>
          <li><span className="number">01</span><div><h3>내 밭 알기</h3><p>작물과 재배 환경을 기록해요.</p></div></li>
          <li><span className="number">02</span><div><h3>함께 돌아보기</h3><p>날씨와 작업에서 겹친 조건을 찾아요.</p></div></li>
          <li><span className="number">03</span><div><h3>다음 계절 준비하기</h3><p>확인한 일과 남은 일을 이어서 챙겨요.</p></div></li>
        </ol>
      </section>
      <DemoAccess>
        <FarmJournal />
        <DemoWriteAccess><AndroidCamera /></DemoWriteAccess>
      </DemoAccess>
      <ConnectionStatus />
      <footer>노지 고추 · 탄저병 점검부터 시작합니다.</footer>
    </main>
  );
}
