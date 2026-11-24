"use client";

import { useLayoutEffect, useRef, useState } from "react";
import { type Action, Farmer, useLook } from "@/components/farm/character";
import { cropLabel } from "@/components/farm/crops";
import { cropMix, type Zone } from "@/components/farm/use-layout";
import styles from "./farm-scene.module.css";

function Row({ crops, scale, count, offset, className }: {
  crops: string[]; scale: number; count: number; offset: number; className: string;
}) {
  const strip = Array.from({ length: count }, (_, index) => crops[(index * 3 + offset) % crops.length]);
  const one = <div className={styles.strip}>{strip.map((crop, index) =>
    <svg key={index} data-crop={crop} width={60 * scale} height={80 * scale} viewBox="0 0 60 80" style={{ marginRight: 14 * scale }}>
      <use href={`#crop-${crop}`} />
    </svg>)}</div>;
  return <div className={`${styles.row} ${className}`}>{one}{one}</div>;
}

/**
 * The farmer walking through the crops the user planted. Purely decorative: it never shows
 * measurements, and harvest/water moments are animations, not records.
 */
export function FarmScene({ zones, action = "walk", bubble, still = false, moment = 0 }: {
  zones?: Zone[]; action?: Action; bubble?: string; still?: boolean; moment?: number;
}) {
  const look = useLook();
  const crops = cropMix(zones);
  const sceneRef = useRef<HTMLDivElement>(null);
  const [picked, setPicked] = useState<string | null>(null);
  // When the farmer stops to harvest, pick the plant he is standing next to (the row behind him),
  // so the bubble and the plant that pops out match what is on screen.
  useLayoutEffect(() => {
    if (action !== "harvest") return;
    const scene = sceneRef.current;
    const farmer = scene?.querySelector(`.${styles.farmer}`);
    if (!scene || !farmer) return;
    const box = farmer.getBoundingClientRect();
    const middle = box.left + box.width / 2;
    let best: { crop: string; gap: number } | null = null;
    for (const plant of scene.querySelectorAll<SVGElement>(`.${styles.r2} svg[data-crop]`)) {
      const rect = plant.getBoundingClientRect();
      const gap = Math.abs(rect.left + rect.width / 2 - middle);
      if (!best || gap < best.gap) best = { crop: plant.dataset.crop || "", gap };
    }
    setPicked(best?.crop ?? null);
  }, [action, moment]);
  const harvested = action === "harvest" ? picked ?? crops[0] : null;
  const shownBubble = harvested ? `${cropLabel(harvested)} 수확!` : bubble;
  return <div ref={sceneRef} className={`${styles.scene} ${still || action !== "walk" ? styles.still : ""}`} aria-hidden="true">
    <div className={styles.sky} />
    <div className={styles.sun} />
    <div className={styles.cloud} style={{ top: 30 }} />
    <div className={styles.cloud} style={{ top: 80, animationDelay: "-18s" }} />
    <svg className={styles.hills} viewBox="0 0 375 140" preserveAspectRatio="none">
      <path d="M0 90Q60 30 140 70T280 60T375 70V140H0Z" fill="#b5d79a" />
      <path d="M0 110Q90 70 190 100T375 90V140H0Z" fill="#a1c985" />
    </svg>
    <div className={styles.ground} />
    <div className={styles.furrow} style={{ top: 230 }} /><div className={styles.furrow} style={{ top: 325 }} />
    <Row crops={crops} scale={0.7} count={12} offset={0} className={styles.r1} />
    <Row crops={crops} scale={1} count={10} offset={1} className={styles.r2} />
    <div className={styles.shadow} />
    {shownBubble && <div className={styles.bubble}>{shownBubble}</div>}
    <div className={`${styles.farmer} ${styles[action]}`}><Farmer look={look} width={110} harvest={harvested ?? undefined} /></div>
    <Row crops={crops} scale={1.35} count={8} offset={2} className={styles.r3} />
  </div>;
}
