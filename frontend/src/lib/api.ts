export function apiBaseUrl(): string {
  return (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
}

let memoryToken = "";
const sessionKey = "fields-clue-demo-session";

export function demoToken(): string {
  if (typeof window === "undefined") return "";
  try { return window.sessionStorage.getItem(sessionKey) || memoryToken; }
  catch { return memoryToken; }
}

export function setDemoToken(token: string) {
  memoryToken = token;
  if (typeof window === "undefined") return;
  try {
    if (token) window.sessionStorage.setItem(sessionKey, token);
    else window.sessionStorage.removeItem(sessionKey);
  } catch { /* Private browsing may disable session storage; memory still works. */ }
}

export async function apiRequest(path: string, options: RequestInit = {}): Promise<Response> {
  const headers = new Headers(options.headers);
  const token = demoToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${apiBaseUrl()}${path}`, {
    ...options,
    headers,
    signal: options.signal ?? AbortSignal.timeout(8000),
    cache: "no-store",
  });
  if (response.status === 401 && !path.startsWith("/auth/") && demoToken() === token) {
    setDemoToken("");
    if (typeof window !== "undefined") window.dispatchEvent(new Event("fields-clue-login-required"));
  }
  return response;
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const response = await apiRequest(path, { ...options, headers });
  if (!response.ok) {
    if (response.status === 409) throw new Error("다른 작업에서 자료가 변경되었어요. 새로고침하거나 밭을 다시 선택해 주세요.");
    const detail = await response.json().catch(() => null);
    if (typeof detail?.detail === "string") throw new Error(detail.detail);
    throw new Error("저장하거나 불러오지 못했어요. 연결 상태와 서버의 DB 초기화를 확인해 주세요.");
  }
  return response.json();
}
