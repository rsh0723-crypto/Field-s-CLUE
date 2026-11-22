// Crop zones on the My Farm grid. Zones may touch at an edge but never share a cell.
export type Rect = { x: number; y: number; w: number; h: number };

export function overlaps(a: Rect, b: Rect): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

/** Index of the first existing zone the new rectangle would cover, or -1. */
export function firstOverlap(zones: Rect[], next: Rect, ignore = -1): number {
  return zones.findIndex((zone, index) => index !== ignore && overlaps(zone, next));
}

/** True when any two saved zones overlap (layouts saved before overlap checks existed). */
export function hasOverlap(zones: Rect[]): boolean {
  return zones.some((zone, index) => firstOverlap(zones, zone, index) !== -1);
}
