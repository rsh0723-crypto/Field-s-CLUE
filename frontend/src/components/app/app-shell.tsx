"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, Suspense, createContext, useCallback, useContext, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { FarmProvider, useFarms } from "@/components/app/farm-context";
import { LogoMark } from "@/components/brand/logo";
import { CropDefs } from "@/components/farm/crops";
import { ClueChat } from "@/components/clue/clue-chat";
import { FarmSetup } from "@/components/farm/farm-setup";
import { DemoAccess, useDemoAccount } from "@/components/demo-access";
import styles from "./app-shell.module.css";

const TABS = [
  { href: "/", label: "Today", ko: "오늘", icon: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></> },
  { href: "/record", label: "Record", ko: "기록", icon: <><path d="M6 3h12v18H6z" /><path d="M9 8h6M9 12h6M9 16h4" /></> },
  { href: "/clue", label: "Clue", ko: "단서 대화", icon: <><circle cx="11" cy="11" r="6" /><path d="M16 16l4 4" /></>, center: true },
  { href: "/inbox", label: "Inbox", ko: "알림함", icon: <><path d="M3 13l3-8h12l3 8v6H3z" /><path d="M3 13h5l1 3h6l1-3h5" /></> },
  { href: "/farm", label: "My Farm", ko: "내 밭", icon: <path d="M3 20h18M5 16c3-2 11-2 14 0M7 12c2.5-1.5 7.5-1.5 10 0M12 4v5M9.5 6.5L12 4l2.5 2.5" /> },
];

function active(pathname: string, href: string) {
  const path = pathname.replace(/\/$/, "") || "/";
  return href === "/" ? path === "/" : path === href || path.startsWith(`${href}/`);
}

function TopBar() {
  const { farms, selected, selectFarm, loading } = useFarms();
  const { role } = useDemoAccount();
  return <header className={styles.topbar}>
    <Link href="/" className={styles.home} aria-label="밭의단서 Today"><LogoMark size={34} /></Link>
    <label className={styles.farmPicker}>
      <span className="visually-hidden">볼 밭</span>
      <select value={selected} disabled={loading} onChange={(event) => selectFarm(event.target.value)}>
        <option value="">{loading ? "밭 목록을 불러오는 중이에요" : farms.length ? "밭을 선택해 주세요" : "등록한 밭이 없어요"}</option>
        {farms.map((farm) => <option key={farm.id} value={farm.id}>
          {farm.name}{role === "visitor" ? (farm.editable ? " · 내 밭" : " · 공용") : ""}
        </option>)}
      </select>
    </label>
    {role === "reviewer" && <span className={`chip chip-synthetic ${styles.role}`}>읽기 전용</span>}
    {role === "visitor" && <span className={`chip chip-synthetic ${styles.role}`}>{farms.find((farm) => farm.id === selected)?.editable ? "내 밭" : "공용 · 읽기"}</span>}
  </header>;
}

function TabBar() {
  const pathname = usePathname() || "/";
  return <nav className={styles.tabbar} aria-label="주요 메뉴">
    {TABS.map((tab) => {
      const current = active(pathname, tab.href);
      const icon = <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth={current ? 2.3 : 2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{tab.icon}</svg>;
      return <Link key={tab.href} href={tab.href} aria-current={current ? "page" : undefined}
        aria-label={`${tab.label} · ${tab.ko}`} className={`${styles.tab} ${tab.center ? styles.center : ""}`}>
        {tab.center ? <span className={styles.dot}>{icon}</span> : icon}
        <span>{tab.label}</span>
      </Link>;
    })}
  </nav>;
}

function Shell({ children }: { children: ReactNode }) {
  const { role, nickname } = useDemoAccount();
  const { farms, selected, loading } = useFarms();
  const owned = farms.filter((farm) => farm.shared === false && farm.editable);
  const choose = role === "visitor" && !loading && !selected && owned.length > 1;
  return <div className={styles.shell}>
    <CropDefs />
    <TopBar />
    <main className={styles.main}>{choose ? <FarmChooser name={nickname} /> : children}</main>
    <TabBar />
  </div>;
}

export function AppShell({ children }: { children: ReactNode }) {
  // The story animation (/story) is a full-screen film for the guide video: no sign-in, no tabs.
  const pathname = usePathname();
  if (pathname?.startsWith("/story")) return <><CropDefs />{children}</>;
  return <DemoAccess><FarmProvider><ClueHost><Shell>{children}</Shell></ClueHost></FarmProvider></DemoAccess>;
}

const ClueSlotContext = createContext<(node: HTMLDivElement | null) => void>(() => {});
const noop = () => () => {};

/**
 * Keeps one Clue conversation alive while the person is signed in. The chat renders into a
 * detached element that the Clue tab attaches where it should appear; other tabs detach it, so
 * moving between tabs keeps the conversation. Signing out unmounts this host and clears it.
 */
function ClueHost({ children }: { children: ReactNode }) {
  const client = useSyncExternalStore(noop, () => true, () => false);
  const [container] = useState<HTMLDivElement | null>(() => typeof document === "undefined" ? null : document.createElement("div"));
  const attach = useCallback((slot: HTMLDivElement | null) => {
    if (!container) return;
    if (slot) slot.appendChild(container); else container.remove();
  }, [container]);
  return <ClueSlotContext.Provider value={attach}>
    {children}
    {client && container && createPortal(<Suspense fallback={<p role="status">대화를 준비하는 중이에요.</p>}>
      <NeedFarm>{(farmId) => <ClueChat key={farmId} farmId={farmId} />}</NeedFarm>
    </Suspense>, container)}
  </ClueSlotContext.Provider>;
}

/** Where the Clue tab shows the kept conversation. */
export function ClueSlot() {
  return <div ref={useContext(ClueSlotContext)} />;
}

/** Shared empty/loading/error state for tabs that need a selected farm. */
export function NeedFarm({ children }: { children: (farmId: string, farmName: string) => ReactNode }) {
  const { farm, farms, loading, error, reload } = useFarms();
  if (loading) return <p role="status">불러오는 중이에요.</p>;
  if (error) return <div role="alert"><p>{error}</p><button type="button" onClick={reload}>다시 불러오기</button></div>;
  if (!farm) return <div className={styles.empty}>
    <p><strong>{farms.length ? "위에서 밭을 선택해 주세요." : "아직 등록한 밭이 없어요."}</strong></p>
    <Link href="/farm" className={styles.linkButton}>My Farm에서 밭 {farms.length ? "보기" : "등록하기"}</Link>
  </div>;
  return <>{children(farm.id, farm.name)}</>;
}

/** A returning farmer with several farms picks where to go first. */
function FarmChooser({ name }: { name: string | null }) {
  const { farms, fixture, selectFarm } = useFarms();
  const owned = farms.filter((farm) => farm.shared === false && farm.editable);
  return <section className={styles.chooser} aria-labelledby="chooser-title">
    <h1 id="chooser-title" className={styles.chooserTitle}>{name ? `${name} 농부님, ` : ""}어느 밭으로 갈까요?</h1>
    <ul className={styles.chooserList}>{owned.map((farm) => <li key={farm.id}>
      <button type="button" className={styles.chooserCard} onClick={() => selectFarm(farm.id)}>
        <b>{farm.name}</b>
        <span>{[farm.crop, farm.planted_on && `${farm.planted_on} 정식`, farm.repeat_cropping && "연작"].filter(Boolean).join(" · ")}</span>
      </button>
    </li>)}</ul>
    {fixture && <button type="button" className={styles.chooserLink} onClick={() => selectFarm(fixture.farm_id)}>공용 예시 밭 둘러보기</button>}
    <details className={styles.chooserAdd}><summary>새 밭 추가하기</summary><FarmSetup formOnly /></details>
  </section>;
}
