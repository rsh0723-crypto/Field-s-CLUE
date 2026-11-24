"use client";

import { Farmer, useLook } from "@/components/farm/character";

/** Clue as a friendly plant doctor (own drawing): round face, head mirror, stethoscope, leaf badge. */
// Both faces fill about the same share of their circle, so the doctor and I look the same distance away.
export function DoctorAvatar({ size = 36 }: { size?: number }) {
  return <span style={{ display: "inline-grid", placeItems: "center", width: size, height: size, borderRadius: "50%", background: "#e8f1dc", overflow: "hidden", flex: "0 0 auto" }}>
  <svg width={size} height={size} viewBox="4.5 2.5 31 31" aria-hidden="true" focusable="false">
    <circle cx="20" cy="20" r="20" fill="#e8f1dc" />
    <path d="M6 40q2-12 14-12t14 12z" fill="#fff" stroke="#d6dccb" strokeWidth="1" />
    <path d="M17 28l3 5 3-5" fill="#9cc86e" />
    <path d="M13 30q-2 6 3 8M27 30q2 6-3 8" stroke="#3b5fa0" strokeWidth="1.6" fill="none" strokeLinecap="round" /><circle cx="24" cy="38" r="1.6" fill="#3b5fa0" />
    <circle cx="20" cy="18" r="9" fill="#f6d3b0" />
    <path d="M11 16q1-8 9-8t9 8q-3-4-9-4t-9 4z" fill="#5b4636" />
    <path d="M12 12.5q8-4.5 16 0" stroke="#9aa5b1" strokeWidth="1.6" fill="none" /><circle cx="20" cy="10.6" r="2.6" fill="#dfe6ee" stroke="#9aa5b1" strokeWidth="1" />
    <circle cx="16.8" cy="19" r="1.1" fill="#2a2a2a" /><circle cx="23.2" cy="19" r="1.1" fill="#2a2a2a" />
    <ellipse cx="15" cy="21.6" rx="1.6" ry="1" fill="#f2a7a0" opacity=".8" /><ellipse cx="25" cy="21.6" rx="1.6" ry="1" fill="#f2a7a0" opacity=".8" />
    <path d="M18 22.5q2 1.6 4 0" stroke="#7a3b2e" strokeWidth="1.1" fill="none" strokeLinecap="round" />
    <path d="M26 30q4-3 6 0q-2 3-6 0z" fill="#7fb05a" />
  </svg></span>;
}

/** The farmer the person dressed up in My Farm, head and shoulders. */
export function MeAvatar({ size = 36 }: { size?: number }) {
  const look = useLook();
  return <span style={{ display: "inline-grid", placeItems: "center", width: size, height: size, borderRadius: "50%", background: "#fdf1d6", overflow: "hidden", flex: "0 0 auto" }}>
    <Farmer look={look} width={size} viewBox="7.5 4 45 45" />
  </span>;
}
