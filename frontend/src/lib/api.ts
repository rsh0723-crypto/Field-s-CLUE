export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";
  const response = await fetch(`${base.replace(/\/$/, "")}${path}`, {
    ...options,
    headers: { "Content-Type": "application/json", ...options.headers },
    signal: AbortSignal.timeout(8000),
    cache: "no-store",
  });
  if (!response.ok) {
    if (response.status === 409) throw new Error("다른 작업에서 기록이 변경되었어요. 밭 선택을 다시 해서 최신 기록을 불러와 주세요.");
    throw new Error("저장하거나 불러오지 못했어요. 연결 상태와 서버의 DB 초기화를 확인해 주세요.");
  }
  return response.json();
}
