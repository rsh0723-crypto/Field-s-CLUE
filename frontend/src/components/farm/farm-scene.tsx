"use client";

import { type Action, Farmer, useLook } from "@/components/farm/character";
import { cropMix, type Zone } from "@/components/farm/use-layout";
import styles from "./farm-scene.module.css";

function Row({ crops, scale, count, offset, className }: {
  crops: string[]; scale: number; count: number; offset: number; className: string;
}) {
  const strip = Array.from({ length: count }, (_, index) => crops[(index * 3 + offset) % crops.length]);
  const one = <div className={styles.strip}>{strip.map((crop, index) =>
    <svg key={index} width={60 * scale} height={80 * scale} viewBox="0 0 60 80" style={{ marginRight: 14 * scale }}>
      <use href={`#crop-${crop}`} />
    </svg>)}</div>;
  return <div className={`${styles.row} ${className}`}>{one}{one}</div>;
}

/**
 * The farmer walking through the crops the user planted. Purely decorative: it never shows
 * measurements, and harvest/water moments are animations, not records.
 */
export function FarmScene({ zones, action = "walk", bubble, still = false }: {
  zones?: Zone[]; action?: Action; bubble?: string; still?: boolean;
}) {
  const look = useLook();
  const crops = cropMix(zones);
  return <div className={`${styles.scene} ${still || action !== "walk" ? styles.still : ""}`} aria-hidden="true">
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
    {bubble && <div className={styles.bubble}>{bubble}</div>}
    <div className={`${styles.farmer} ${styles[action]}`}><Farmer look={look} width={110} /></div>
    <Row crops={crops} scale={1.35} count={8} offset={2} className={styles.r3} />
  </div>;
}
