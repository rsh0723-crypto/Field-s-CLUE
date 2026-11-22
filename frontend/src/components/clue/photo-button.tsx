"use client";

import { useId } from "react";

/** Camera / gallery picker shown next to the microphone. Phones open the camera first. */
export function PhotoButton({ onPick, className, disabled }: {
  onPick: (file: File) => void; className?: string; disabled?: boolean;
}) {
  const id = useId();
  return <>
    <input id={id} type="file" accept="image/jpeg,image/png" capture="environment" className="visually-hidden"
      disabled={disabled}
      onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) onPick(file); }} />
    <label htmlFor={id} className={className} aria-label="사진 찍거나 고르기" title="사진 찍거나 고르기">
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
        <path d="M4 8h3l2-3h6l2 3h3v11H4z" /><circle cx="12" cy="13" r="3.5" />
      </svg>
    </label>
  </>;
}
