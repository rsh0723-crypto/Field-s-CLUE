"use client";

import { useState } from "react";
import { type SymptomCase, patternText } from "@/lib/symptoms";
import styles from "./symptom-card.module.css";

const fullDay = (value: string) => new Date(value).toLocaleDateString("sv-SE", { timeZone: "Asia/Seoul" });

/** Lines of the card, shared by the screen, the saved image and the shared text. */
export function cardLines(item: SymptomCase): string[] {
  const lines = [`증상 기록 요약 · ${fullDay(item.opened_at)}`, `작물: 노지 ${item.crop ?? "고추"} (정확한 위치는 넣지 않았어요)`];
  lines.push("확인한 단서", ...item.signs.map((s) => `✓ ${s}`), ...item.absent.map((s) => `✗ ${s} (없음)`));
  if (!item.signs.length && !item.absent.length) lines.push("확인한 단서 없음");
  lines.push(item.suspected ? `규칙 판정: ${item.suspected} 의심 · 확진 아님` : "규칙 판정: 판정 보류");
  lines.push(...(item.pattern ? ["그날 전후 3일 예보(공식 예측 아님)", patternText(item.pattern)] : ["그날 날씨: 저장 안 됨(밭 위치 없음)"]));
  if (item.photos) lines.push(`사진 ${item.photos}장 저장됨`);
  if (item.sources.length) lines.push(`근거: 공식 자료 문단 ${item.sources.length}개(앱에서 출처 확인)`);
  lines.push("전문가 확인 필요 · 약제는 등록 정보와 제품 라벨 확인", "밭의단서(Field's CLUE)로 만든 기록이에요.");
  return lines;
}

function drawCard(item: SymptomCase): Promise<Blob | null> {
  const lines = cardLines(item);
  const width = 720, pad = 40, lineHeight = 40;
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = pad * 2 + 60 + lines.length * lineHeight;
  const ctx = canvas.getContext("2d");
  if (!ctx) return Promise.resolve(null);
  ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, width, canvas.height);
  ctx.fillStyle = "#2f5a35"; ctx.fillRect(0, 0, width, 90);
  ctx.fillStyle = "#ffffff"; ctx.font = "bold 30px sans-serif"; ctx.fillText(lines[0], pad, 58);
  lines.slice(1).forEach((line, index) => {
    const heading = line === "확인한 단서" || line.startsWith("규칙 판정") || line.startsWith("그날 전후");
    ctx.font = `${heading ? "bold " : ""}24px sans-serif`;
    ctx.fillStyle = line.startsWith("✗") || line.startsWith("·") ? "#546152" : line.startsWith("규칙 판정") ? "#7a4f00" : "#1f3324";
    let text = line;
    while (text.length > 4 && ctx.measureText(text).width > width - pad * 2) text = text.slice(0, -2) + "…";
    ctx.fillText(text, pad, 90 + pad + 10 + index * lineHeight);
  });
  return new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
}

/** One card for the extension office: date, confirmed signs, that day's forecast, suspected name. */
export function SymptomCard({ item, onClose }: { item: SymptomCase; onClose: () => void }) {
  const [message, setMessage] = useState("");
  const name = `밭의단서-증상기록-${fullDay(item.opened_at)}.png`;

  const save = async () => {
    const blob = await drawCard(item);
    if (!blob) { setMessage("이미지를 만들지 못했어요."); return; }
    const url = URL.createObjectURL(blob);
    const link = Object.assign(document.createElement("a"), { href: url, download: name });
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setMessage("카드 이미지를 저장했어요.");
  };
  const share = async () => {
    const text = cardLines(item).join("\n");
    try {
      const blob = await drawCard(item);
      const file = blob ? new File([blob], name, { type: "image/png" }) : null;
      if (file && navigator.canShare?.({ files: [file] })) { await navigator.share({ files: [file], text }); return; }
      if (navigator.share) { await navigator.share({ text }); return; }
      await navigator.clipboard.writeText(text);
      setMessage("공유 기능이 없어 내용을 복사했어요. 메시지에 붙여 넣어 보내세요.");
    } catch (failure) {
      if ((failure as Error).name !== "AbortError") setMessage("공유하지 못했어요. 이미지로 저장한 뒤 보내 주세요.");
    }
  };

  return <div className={styles.card} role="dialog" aria-label="증상 기록 요약 카드">
    <header className={styles.head}><b>증상 기록 요약</b><span>{fullDay(item.opened_at)}</span></header>
    <section className={styles.part}>
      <span className={styles.place}>노지 {item.crop ?? "고추"} · 정확한 위치는 넣지 않았어요</span>
      {item.photos > 0 && <span className={styles.photo}>사진 {item.photos}장 저장됨 · 사례 사진에서 볼 수 있어요</span>}
    </section>
    <section className={styles.part}>
      <span className={styles.label}>확인한 단서</span>
      {item.signs.map((s) => <span key={s} className={styles.yes}>✓ {s}</span>)}
      {item.absent.map((s) => <span key={s} className={styles.no}>✗ {s} (없음)</span>)}
      {!item.signs.length && !item.absent.length && <span className={styles.no}>확인한 단서 없음</span>}
      <div className={styles.verdict}>
        {item.suspected ? `규칙 판정: ${item.suspected} 의심` : "규칙 판정: 판정 보류"}
        <small>{item.suspected ? "확진 아님 · 전문가 확인 필요" : "확인한 단서로는 병명을 정하지 않았어요"}</small>
      </div>
    </section>
    <section className={styles.part}>
      <span className={styles.label}>그날 전후 3일 예보 · 공식 예측 아님</span>
      {item.pattern ? <div className={styles.weather}>
        <div><b>{item.pattern.rain_hours}시간</b>비</div>
        <div><b>{item.pattern.mean_temp}℃</b>평균 기온</div>
        <div><b>{item.pattern.mean_humidity}%</b>습도</div>
      </div> : <span className={styles.no}>밭 위치가 없어서 날씨를 남기지 못했어요.</span>}
    </section>
    <section className={styles.part}>
      {item.sources.length
        ? <details className={styles.note}><summary>근거: 공식 자료 문단 {item.sources.length}개 (출처 보기)</summary>
          <ul className={styles.sources}>{item.sources.map((s) => <li key={s}>{s}</li>)}</ul></details>
        : <span className={styles.note}>근거: 검토된 단서 관계</span>}
      <span className={styles.note}>약제는 농약 등록 정보와 제품 라벨을 확인하세요.</span>
    </section>
    <div className={styles.actions}>
      <button type="button" onClick={() => void save()}>이미지로 저장</button>
      <button type="button" className={styles.secondary} onClick={() => void share()}>공유하기</button>
      <button type="button" className={styles.secondary} onClick={onClose}>닫기</button>
    </div>
    {message && <p className={styles.note} role="status">{message}</p>}
  </div>;
}
