"use client";

import { Capacitor } from "@capacitor/core";
import Image from "next/image";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { preparePhoto } from "@/lib/prepare-photo";
import { CasePhotoUpload } from "@/components/case-photo-upload";

type Preview = { id: string; url: string; bytes: Blob; width: number; height: number };
const subscribe = () => () => {};

export function AndroidCamera() {
  const isAndroid = useSyncExternalStore(
    subscribe,
    () => Capacitor.getPlatform() === "android",
    () => false,
  );
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const mounted = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => () => {
    if (preview) URL.revokeObjectURL(preview.url);
  }, [preview]);

  async function capture() {
    setBusy(true);
    setError("");
    try {
      const { Camera, CameraResultType, CameraSource } = await import("@capacitor/camera");
      const photo = await Camera.getPhoto({
        source: CameraSource.Camera,
        resultType: CameraResultType.Uri,
        saveToGallery: false,
        correctOrientation: true,
        width: 1600,
        height: 1600,
      });
      if (!photo.webPath) throw new Error("Photo unavailable");
      const response = await fetch(photo.webPath);
      if (!response.ok) throw new Error("Photo read failed");
      const { bytes, width, height } = await preparePhoto(await response.blob());
      if (mounted.current) {
        setPreview({ id: crypto.randomUUID(), url: URL.createObjectURL(bytes), bytes, width, height });
      }
    } catch {
      if (mounted.current) setError("사진을 가져오지 못했어요. 다시 촬영할 수 있어요.");
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  if (!isAndroid) return null;
  return (
    <section className="connection camera-panel" aria-labelledby="camera-title">
      <h2 id="camera-title">카메라 미리보기</h2>
      <button onClick={() => void capture()} disabled={busy || uploading}>
        {busy ? "사진 처리 중" : "사진 촬영"}
      </button>
      {error && <p role="status">{error}</p>}
      {preview && (
        <>
          <Image unoptimized src={preview.url} width={preview.width} height={preview.height}
            alt="촬영한 사진의 미리보기" />
          <button onClick={() => setPreview(null)} disabled={busy || uploading}>미리보기 지우기</button>
          <CasePhotoUpload key={preview.id} uploadId={preview.id} bytes={preview.bytes}
            onUploading={setUploading} />
        </>
      )}
    </section>
  );
}
