"use client";

import { Capacitor } from "@capacitor/core";
import { type ChangeEvent, useEffect, useId, useRef, useState } from "react";
import styles from "./photo-button.module.css";

type Source = "camera" | "gallery";

/**
 * Photo button next to the microphone. Pressing it offers two choices:
 * - 사진 찍기: opens the camera directly.
 * - 사진 업로드: opens the system photo picker. Only the photo the user picks reaches the app,
 *   so no whole-library permission (READ_MEDIA_IMAGES) is requested.
 * In the Android app both go through @capacitor/camera; in a browser they use file inputs.
 * Callers still strip EXIF with preparePhoto before anything is stored.
 */
export function PhotoButton({ onPick, className, disabled }: {
  onPick: (file: File) => void; className?: string; disabled?: boolean;
}) {
  const id = useId();
  const [menu, setOpen] = useState(false);
  const open = menu && !disabled;
  const [error, setError] = useState("");
  const wrapRef = useRef<HTMLSpanElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const firstRef = useRef<HTMLButtonElement>(null);
  const cameraRef = useRef<HTMLInputElement>(null);
  const galleryRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    firstRef.current?.focus();
    const outside = (event: PointerEvent) => {
      if (!wrapRef.current?.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { setOpen(false); triggerRef.current?.focus(); }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);

  async function choose(source: Source) {
    setOpen(false);
    setError("");
    if (!Capacitor.isNativePlatform()) {
      (source === "camera" ? cameraRef : galleryRef).current?.click();
      return;
    }
    try {
      const { Camera, CameraResultType, CameraSource } = await import("@capacitor/camera");
      const photo = await Camera.getPhoto({
        source: source === "camera" ? CameraSource.Camera : CameraSource.Photos,
        resultType: CameraResultType.Uri,
        saveToGallery: false,
        correctOrientation: true,
        width: 1600,
        height: 1600,
      });
      if (!photo.webPath) throw new Error("Photo unavailable");
      const response = await fetch(photo.webPath);
      if (!response.ok) throw new Error("Photo read failed");
      const blob = await response.blob();
      onPick(new File([blob], `photo.${photo.format || "jpeg"}`, { type: blob.type || "image/jpeg" }));
    } catch (failure) {
      // Closing the camera or picker without a photo is not an error.
      if (/cancel/i.test((failure as Error)?.message ?? "")) return;
      setError(source === "camera" ? "카메라를 열지 못했어요. 다시 시도해 주세요." : "사진을 가져오지 못했어요. 다시 골라 주세요.");
    }
  }

  const fileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (file) onPick(file);
  };

  return <span ref={wrapRef} className={styles.wrap}>
    <input ref={cameraRef} type="file" accept="image/jpeg,image/png" capture="environment" className="visually-hidden"
      tabIndex={-1} aria-hidden="true" disabled={disabled} onChange={fileChange} />
    <input ref={galleryRef} type="file" accept="image/jpeg,image/png" className="visually-hidden"
      tabIndex={-1} aria-hidden="true" disabled={disabled} onChange={fileChange} />
    <button ref={triggerRef} type="button" className={className} disabled={disabled}
      aria-label="사진 찍기 또는 업로드" title="사진 찍기 또는 업로드"
      aria-haspopup="true" aria-expanded={open} aria-controls={`${id}-menu`}
      onClick={() => { setError(""); setOpen((value) => !value); }}>
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
        <path d="M4 8h3l2-3h6l2 3h3v11H4z" /><circle cx="12" cy="13" r="3.5" />
      </svg>
    </button>
    {open && <span id={`${id}-menu`} className={styles.menu} role="group" aria-label="사진 가져오기">
      <button ref={firstRef} type="button" className={styles.item} onClick={() => void choose("camera")}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
          <path d="M4 8h3l2-3h6l2 3h3v11H4z" /><circle cx="12" cy="13" r="3.5" />
        </svg>
        사진 찍기
      </button>
      <button type="button" className={styles.item} onClick={() => void choose("gallery")}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
          <rect x="4" y="5" width="16" height="14" rx="2" /><circle cx="9" cy="10" r="1.6" /><path d="m20 16-5-5-8 8" />
        </svg>
        사진 업로드
      </button>
    </span>}
    {error && <span className={styles.error} role="alert">{error}</span>}
  </span>;
}
