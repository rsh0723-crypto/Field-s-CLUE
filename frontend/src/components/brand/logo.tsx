// 밭의단서 아이콘: 위에서 본 양배추 3×3 밭, 가운데 돋보기, 오른쪽 아래 빈 칸(다른 한 곳).
const CELLS: [number, number][] = [[15, 15], [32, 15], [49, 15], [15, 32], [49, 32], [15, 49], [32, 49]];
const PETALS: [number, number][] = [[0, -5.4], [5.1, -1.7], [3.2, 4.4], [-3.2, 4.4], [-5.1, -1.7]];

function Cabbage({ x, y, detail }: { x: number; y: number; detail: boolean }) {
  const s = 0.73; // 20-unit cabbage drawn into a 14.6-unit cell
  return <g transform={`translate(${x} ${y}) scale(${s})`}>
    {PETALS.map(([px, py], index) => <circle key={index} cx={px} cy={py} r="4.4" fill="#7fb05a" />)}
    <circle r="6.2" fill="#b9d58a" />
    <circle r="3.4" fill="#dcebc0" />
    {detail && <path d="M0 0L0-6M0 0L5.7-1.9M0 0L3.5 4.9M0 0L-3.5 4.9M0 0L-5.7-1.9" stroke="#8fbf66" strokeWidth=".7" fill="none" />}
  </g>;
}

export function LogoMark({ size = 40, title, background = true }: { size?: number; title?: string; background?: boolean }) {
  const detail = size >= 40;
  return <svg width={size} height={size} viewBox="0 0 64 64" role={title ? "img" : undefined}
    aria-label={title} aria-hidden={title ? undefined : true} focusable="false">
    {background && <rect width="64" height="64" rx="15" fill="#2f5a35" />}
    {CELLS.map(([x, y]) => <Cabbage key={`${x}-${y}`} x={x} y={y} detail={detail} />)}
    <circle cx="32" cy="32" r="9" fill="none" stroke="#f4d35e" strokeWidth="3.5" />
    <line x1="38.5" y1="38.5" x2="47" y2="47" stroke="#f4d35e" strokeWidth="4.5" strokeLinecap="round" />
    <circle cx="32" cy="32" r="2.6" fill="#f4d35e" />
  </svg>;
}

export function Wordmark({ size = 32 }: { size?: number }) {
  return <span className="wordmark">
    <LogoMark size={size} />
    <span className="wordmark-text">밭의단서</span>
  </span>;
}
