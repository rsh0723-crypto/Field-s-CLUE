"use client";

import { useState } from "react";
import { Farmer, type Look, type Part, PALETTE, PARTS, saveLook, useLook } from "@/components/farm/character";
import styles from "./editors.module.css";

/** Pick a part, see it glow on the big preview, tap a colour. Saved on this device only. */
export function CharacterEditor({ value, onChange }: { value?: Look; onChange?: (look: Look) => void } = {}) {
  const stored = useLook();
  const look = value ?? stored;
  const apply = onChange ?? saveLook;
  const [part, setPart] = useState<Part>("cap");
  const partLabel = PARTS.find((item) => item.key === part)?.label;
  return <div className={styles.editor}>
    <div className={styles.preview}>
      <div className={styles.oval} />
      <Farmer look={look} width={150} highlight={part} />
      <button type="button" className={styles.shuffle} onClick={() => apply({
        cap: PALETTE[Math.floor(Math.random() * PALETTE.length)].value,
        shirt: PALETTE[Math.floor(Math.random() * PALETTE.length)].value,
        overall: PALETTE[Math.floor(Math.random() * PALETTE.length)].value,
      })}>랜덤</button>
    </div>
    <div className={styles.parts} role="group" aria-label="꾸밀 부위">
      {PARTS.map((item) => <button type="button" key={item.key} aria-pressed={part === item.key} onClick={() => setPart(item.key)}>
        <i style={{ background: look[item.key] }} />{item.label}
      </button>)}
    </div>
    <div className={styles.swatches} role="group" aria-label={`${partLabel} 색`}>
      {PALETTE.map((color) => <button type="button" key={color.value} className={styles.swatch} style={{ background: color.value }}
        aria-label={`${partLabel} ${color.name}`} aria-pressed={look[part] === color.value}
        onClick={() => apply({ ...look, [part]: color.value })} />)}
    </div>
    <p className="hint">캐릭터는 이 기기에만 저장돼요.</p>
  </div>;
}
