// Small friendly pictures for each kind of farm work and each record state (own drawings).

const KIND_ART: Record<string, React.ReactNode> = {
  // watering can with drops
  watering: <><path d="M6 13h11v6a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2z" fill="#7fa7c9" /><path d="M17 15l4-4" stroke="#7fa7c9" strokeWidth="2.2" strokeLinecap="round" />
    <path d="M8 13a3.5 3.5 0 0 1 7 0" stroke="#5f88ad" strokeWidth="1.6" fill="none" /><circle cx="21.5" cy="14" r="1" fill="#5fa8e0" /><circle cx="22.5" cy="17" r="1" fill="#5fa8e0" /><circle cx="20" cy="17.5" r="1" fill="#5fa8e0" /></>,
  // fertilizer bag with a sprout
  fertilizing: <><path d="M6 9h12l-1 12H7z" fill="#c8964f" /><path d="M6 9l2-3h8l2 3" fill="#a8763a" /><path d="M12 18v-5" stroke="#3d7a3a" strokeWidth="1.6" strokeLinecap="round" />
    <path d="M12 14q-3 0-3.5-3q3 0 3.5 3zM12 13q3 0 3.5-3q-3 0-3.5 3z" fill="#7fb05a" /></>,
  // hand sprayer with mist
  spraying: <><rect x="7" y="11" width="9" height="10" rx="2" fill="#9cc86e" /><path d="M9 11V8h5v3" fill="#5c9c48" /><path d="M14 8h4l1 2" stroke="#4b6b3a" strokeWidth="1.6" fill="none" strokeLinecap="round" />
    <circle cx="21" cy="9" r=".9" fill="#7fa7c9" /><circle cx="22" cy="12" r=".9" fill="#7fa7c9" /><circle cx="20" cy="6.5" r=".9" fill="#7fa7c9" /></>,
  // leaf under a magnifier
  symptom: <><path d="M4 18Q4 8 14 6Q14 16 4 18Z" fill="#7fb05a" /><circle cx="9" cy="12" r="1.3" fill="#a8763a" />
    <circle cx="15.5" cy="14.5" r="4" fill="rgba(255,255,255,.6)" stroke="#e8b923" strokeWidth="2" /><path d="M18.5 17.5l3 3" stroke="#e8b923" strokeWidth="2.4" strokeLinecap="round" /></>,
  // notebook with a pencil
  other: <><rect x="5" y="5" width="11" height="15" rx="2" fill="#efe6cf" stroke="#a8763a" strokeWidth="1.2" /><path d="M8 9h5M8 12h5M8 15h3" stroke="#a8763a" strokeWidth="1.2" strokeLinecap="round" />
    <path d="M14 19l6-8 2 1.5-6 8-2.6 1z" fill="#e8b923" /></>,
};

export function KindIcon({ kind, size = 24 }: { kind: string; size?: number }) {
  return <svg width={size} height={size} viewBox="0 0 26 26" aria-hidden="true" focusable="false">{KIND_ART[kind] ?? KIND_ART.other}</svg>;
}

/** ✓ 했어요, △ 덜 했어요(나중에), ✕ 모르겠어요 — drawn so they read the same on every phone. */
export function StateMark({ status, size = 18 }: { status: string; size?: number }) {
  const common = { fill: "none", strokeWidth: 2.6, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  return <svg width={size} height={size} viewBox="0 0 20 20" aria-hidden="true" focusable="false">
    {status === "done" ? <path d="M4 10.5l4 4 8-9" stroke="#2f5a35" {...common} />
      : status === "later" ? <path d="M10 4l6.5 11.5h-13z" stroke="#b07a10" {...common} />
        : <path d="M5 5l10 10M15 5L5 15" stroke="#6b7280" {...common} />}
  </svg>;
}
