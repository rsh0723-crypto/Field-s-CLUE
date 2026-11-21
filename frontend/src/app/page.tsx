"use client";

import { TodayScene } from "@/components/today/today-scene";
import { TodaySheet } from "@/components/today/today-sheet";

export default function TodayPage() {
  return <TodaySheet scene={<TodayScene />} />;
}
