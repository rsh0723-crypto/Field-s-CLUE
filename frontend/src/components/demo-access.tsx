"use client";

import { useRouter } from "next/navigation";
import { createContext, type FormEvent, type ReactNode, useContext, useEffect, useState } from "react";
import { Wordmark } from "@/components/brand/logo";
import { InstallApp } from "@/components/install-app";
import { api, apiRequest, setDemoToken } from "@/lib/api";

type Role = "admin" | "reviewer" | "visitor";
type Session = {
  enabled: boolean; configured: boolean; role: Role | null; expires_at: string | null;
  nickname?: string | null;
  public_review_enabled?: boolean; reviewer_login_enabled?: boolean; visitor_enabled?: boolean;
};
type Login = { access_token: string; role: Role; expires_at: string; nickname?: string | null };
/** Whether the selected farm may be changed. FarmProvider narrows it per farm. */
const WriteContext = createContext(true);
/** Whether this account may create its own farms (admin, visitor, local development). */
const CreateContext = createContext(true);
type Account = { enabled: boolean; role: Session["role"]; nickname: string | null; busy: boolean; logout: () => void };
const AccountContext = createContext<Account>({ enabled: false, role: null, nickname: null, busy: false, logout: () => {} });
export function useCanWrite() { return useContext(WriteContext); }
export function useCanCreateFarm() { return useContext(CreateContext); }
export function useDemoAccount() { return useContext(AccountContext); }

/** Narrows writing to the selected farm: a visitor writes only in farms it created. */
export function FarmWriteScope({ editable, children }: { editable: boolean; children: ReactNode }) {
  const base = useContext(WriteContext);
  return <WriteContext.Provider value={base && editable}>{children}</WriteContext.Provider>;
}

/** Role and logout, shown on My Farm instead of above every tab. */
export function DemoAccountPanel() {
  const account = useDemoAccount();
  if (!account.enabled || !account.role) return null;
  return <div className="demo-account">
    <p><strong>{account.role === "admin" ? "관리자" : account.role === "visitor" ? `${account.nickname ?? "방문자"} 농부님` : "둘러보기 · 읽기 전용"}</strong>으로 접속했어요.</p>
    {account.role === "reviewer" && <p className="hint">공용 예시 밭의 기록·점검·근거를 둘러볼 수 있어요. 수정은 관리자만 할 수 있어요.</p>}
    {account.role === "visitor" && <p className="hint">다음에도 같은 별명과 숫자 4자리로 들어오면 내 밭이 그대로 있어요.</p>}
    <button type="button" disabled={account.busy} onClick={account.logout}>로그아웃</button>
    <InstallApp />
  </div>;
}

function Welcome({ children }: { children: ReactNode }) {
  return <div className="welcome">
    <Wordmark size={44} />
    <h1>내 밭을 걸으며,<br />궁금한 걸 단서로 남겨요.</h1>
    <p className="description">기록과 날씨를 함께 돌아보고, 다음에 확인할 일을 챙깁니다.</p>
    {children}
    <InstallApp />
  </div>;
}
export function DemoWriteAccess({ children }: { children: ReactNode }) {
  return useCanWrite() ? children : null;
}

export function DemoAccess({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const router = useRouter();
  // Every entry starts on Today, whatever tab was open before logging in.
  const home = () => router.replace("/");

  useEffect(() => {
    let active = true;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 8000);
    void api<Session>("/auth/session", { signal: controller.signal }).then(
      (value) => { if (active) { setSession(value); if (!value.role) setDemoToken(""); } },
      () => { if (active) setError("로그인 서버에 연결하지 못했어요. 다시 시도해 주세요."); },
    ).finally(() => clearTimeout(timeout));
    const expired = () => {
      setDemoToken(""); setSession((value) => value ? { ...value, role: null } : null);
      setError("로그인이 만료됐어요. 다시 로그인해 주세요.");
    };
    window.addEventListener("fields-clue-login-required", expired);
    return () => {
      active = false; controller.abort(); clearTimeout(timeout);
      window.removeEventListener("fields-clue-login-required", expired);
    };
  }, [attempt]);

  useEffect(() => {
    if (!session?.enabled || !session.role || !session.expires_at) return;
    const timer = setTimeout(() => {
      setDemoToken(""); setSession((value) => value ? { ...value, role: null } : null);
      setError("로그인이 만료됐어요. 다시 로그인해 주세요.");
    }, Math.max(0, new Date(session.expires_at).getTime() - Date.now()));
    return () => clearTimeout(timer);
  }, [session]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    setBusy(true); setError("");
    try {
      const result = await api<Login>("/auth/login", {
        method: "POST", body: JSON.stringify({ role: data.get("role"), password: data.get("password") }),
      });
      setDemoToken(result.access_token);
      setSession((value) => value ? { ...value, role: result.role, expires_at: result.expires_at } : null);
      form.reset(); home();
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }

  async function visit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const nickname = String(form.get("nickname") || "").trim();
    const pin = String(form.get("pin") || "").trim();
    setBusy(true); setError("");
    try {
      const result = await api<Login>("/auth/visit", { method: "POST", body: JSON.stringify({ nickname, pin }) });
      setDemoToken(result.access_token);
      setSession((value) => value ? { ...value, role: result.role, expires_at: result.expires_at, nickname: result.nickname } : null);
      home();
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }

  async function review() {
    setBusy(true); setError("");
    try {
      const result = await api<Login>("/auth/review", { method: "POST" });
      setDemoToken(result.access_token);
      setSession((value) => value ? { ...value, role: result.role, expires_at: result.expires_at } : null);
      home();
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }

  async function logout() {
    setBusy(true); setError("");
    try {
      const response = await apiRequest("/auth/logout", { method: "POST" });
      if (!response.ok) throw new Error();
    } catch { setError("서버 로그아웃을 확인하지 못했어요. 현재 탭의 로그인 정보는 지웠어요."); }
    finally {
      setDemoToken(""); setSession((value) => value ? { ...value, role: null } : null); setBusy(false);
    }
  }

  const loginForm = <form onSubmit={login}><fieldset disabled={busy}><legend>접속 계정</legend>
    <label>계정 종류<select name="role" defaultValue={session?.reviewer_login_enabled ? "reviewer" : "admin"}>
      {session?.reviewer_login_enabled && <option value="reviewer">둘러보기 · 읽기 전용</option>}
      <option value="admin">관리자</option>
    </select></label>
    <label>비밀번호<input name="password" type="password" required maxLength={256}
      autoComplete="current-password" /></label>
    <button type="submit">{busy ? "로그인 중" : "로그인"}</button>
  </fieldset></form>;

  if (!session) return <Welcome><section id="demo-access" aria-label="로그인">
    {error ? <><p role="alert">{error}</p><button onClick={() => {
      setError(""); setAttempt((value) => value + 1);
    }}>로그인 연결 다시 확인</button></> : <p role="status">로그인 상태를 확인하는 중이에요.</p>}
  </section></Welcome>;

  const account: Account = {
    enabled: session.enabled, role: session.role, nickname: session.nickname ?? null, busy, logout: () => void logout(),
  };
  if (!session.enabled) return <AccountContext.Provider value={account}>
    <WriteContext.Provider value={true}>{children}</WriteContext.Provider>
  </AccountContext.Provider>;

  if (session.role) {
    const writer = session.role === "admin" || session.role === "visitor";
    return <AccountContext.Provider value={account}>
      {error && <p role="alert">{error}</p>}
      <CreateContext.Provider value={writer}>
        <WriteContext.Provider value={writer}>{children}</WriteContext.Provider>
      </CreateContext.Provider>
    </AccountContext.Provider>;
  }

  return <Welcome>
    <section id="demo-access" aria-label="시작하기" className="demo-access start">
      {error && <p role="alert">{error}</p>}
      {!session.configured ? <p>로그인을 준비 중이에요. 잠시 후 다시 열어 주세요.</p> : <>
        {session.visitor_enabled ? <form onSubmit={visit} className="visit-form">
          <fieldset disabled={busy}><legend>내 밭으로 들어가기</legend>
            <p className="hint">처음이면 이 별명과 숫자로 등록돼요. 다음에 같은 별명과 숫자로 들어오면 내 밭과 기록이 그대로 있어요. 실제 이름이나 연락처는 쓰지 마세요.</p>
            <label>별명<input name="nickname" required maxLength={24} placeholder="예: 텃밭농부" autoComplete="username" /></label>
            <label>숫자 4자리<input name="pin" type="password" inputMode="numeric" required minLength={4} maxLength={4}
              pattern="[0-9]{4}" placeholder="예: 1234" autoComplete="current-password" title="숫자 4자리" /></label>
            <button type="submit">{busy ? "들어가는 중" : "들어가기"}</button>
          </fieldset>
        </form> : session.public_review_enabled ? <button type="button" disabled={busy} onClick={() => void review()}>
          {busy ? "접속 중" : "둘러보기"}
        </button> : loginForm}
      </>}
    </section>
    {session.configured && (session.visitor_enabled || session.public_review_enabled) &&
      <details className="admin-login"><summary>관리자 로그인</summary>{loginForm}</details>}
  </Welcome>;
}
