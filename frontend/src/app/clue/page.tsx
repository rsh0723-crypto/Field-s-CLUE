"use client";

import { AndroidCamera } from "@/components/android-camera";
import { DemoWriteAccess } from "@/components/demo-access";
import { OfficialReferences } from "@/components/official-references";

export default function CluePage() {
  return <>
    <h1 className="page-title">Clue</h1>
    <p className="page-sub">궁금한 점과 사진을 단서로 남겨요. 병명을 확정하지 않아요.</p>
    <DemoWriteAccess><AndroidCamera /></DemoWriteAccess>
    <OfficialReferences />
  </>;
}
