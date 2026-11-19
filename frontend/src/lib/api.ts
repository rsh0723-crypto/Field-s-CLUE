export function apiBaseUrl(): string {
  return (process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
    signal: options.signal ?? AbortSignal.timeout(8000),
    cache: "no-store",
  });
  if (!response.ok) {
    if (response.status === 409) throw new Error("다른 작업에서 자료가 변경되었어요. 새로고침하거나 밭을 다시 선택해 주세요.");
    const detail = await response.json().catch(() => null);
    if (typeof detail?.detail === "string") throw new Error(detail.detail);
    throw new Error("저장하거나 불러오지 못했어요. 연결 상태와 서버의 DB 초기화를 확인해 주세요.");
  }
  return response.json();
}
