"use client";

import { createContext, type FormEvent, type ReactNode, useContext, useEffect, useState } from "react";
import { api, apiRequest, setDemoToken } from "@/lib/api";

type Session = {
  enabled: boolean; configured: boolean; role: "admin" | "reviewer" | null; expires_at: string | null;
  public_review_enabled?: boolean; reviewer_login_enabled?: boolean;
};
type Login = { access_token: string; role: "admin" | "reviewer"; expires_at: string };
const WriteContext = createContext(true);
export function useCanWrite() { return useContext(WriteContext); }
export function DemoWriteAccess({ children }: { children: ReactNode }) {
  return useCanWrite() ? children : null;
}

export function DemoAccess({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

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
      form.reset();
    } catch (error) { setError((error as Error).message); }
    finally { setBusy(false); }
  }

  async function review() {
    setBusy(true); setError("");
    try {
      const result = await api<Login>("/auth/review", { method: "POST" });
      setDemoToken(result.access_token);
      setSession((value) => value ? { ...value, role: result.role, expires_at: result.expires_at } : null);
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
      {session?.reviewer_login_enabled && <option value="reviewer">심사자 · 읽기 전용</option>}
      <option value="admin">관리자</option>
    </select></label>
    <label>비밀번호<input name="password" type="password" required maxLength={256}
      autoComplete="current-password" /></label>
    <button type="submit">{busy ? "로그인 중" : "로그인"}</button>
  </fieldset></form>;

  if (!session) return <section id="demo-access" aria-label="데모 로그인">
    {error ? <><p role="alert">{error}</p><button onClick={() => {
      setError(""); setAttempt((value) => value + 1);
    }}>로그인 연결 다시 확인</button></> : <p role="status">로그인 상태를 확인하는 중이에요.</p>}
  </section>;

  if (!session.enabled) return <div id="demo-access"><WriteContext.Provider value={true}>{children}</WriteContext.Provider></div>;

  return <>
    <section id="demo-access" aria-label="데모 로그인" className="demo-access">
      {error && <p role="alert">{error}</p>}
      {session.role ? <>
        <p><strong>{session.role === "admin" ? "관리자" : "심사자 · 읽기 전용"}</strong>으로 접속했어요.</p>
        {session.role === "reviewer" && <p>공용 데모의 기록·점검·근거를 둘러볼 수 있어요. 수정과 외부 API 호출은 관리자만 할 수 있어요.</p>}
        <button type="button" disabled={busy} onClick={() => void logout()}>로그아웃</button>
      </> : !session.configured ? <p>제출용 로그인을 준비 중이에요. 관리자 설정이 완료되면 이용할 수 있어요.</p> : <>
        <h2>밭의단서 데모 로그인</h2>
        {session.public_review_enabled ? <>
          <p>로그인 비밀번호 없이 합성 데모의 기록과 점검 근거를 둘러보세요. 자료 수정과 외부 API 호출은 제한돼요.</p>
          <button type="button" disabled={busy} onClick={() => void review()}>
            {busy ? "접속 중" : "읽기 전용으로 체험하기"}
          </button>
        </> : <p>전달받은 심사용 비밀번호로 로그인하세요. 심사자 계정은 읽기 전용입니다.</p>}
        {session.public_review_enabled ? <details className="demo-extra"><summary>관리자 로그인</summary>{loginForm}</details> : loginForm}
      </>}
    </section>
    {session.role && <WriteContext.Provider value={session.role === "admin"}>{children}</WriteContext.Provider>}
  </>;
}
