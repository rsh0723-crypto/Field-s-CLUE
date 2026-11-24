// Demo video: plays the submission story on a phone-sized screen and records it.
// Output: scenario/out/demo-<time>/demo.mp4 (video, needs ffmpeg), chapters.txt (YouTube chapters),
// captions.srt (subtitles), demo-report.md (which scenes ran). See docs/demo-video.md.
//
//   node demo.mjs                 # production URLs, phone 390×844, headless
//   node demo.mjs --headed        # watch while it records
//   node demo.mjs --pc            # 1280×720 landscape instead of phone
//   node demo.mjs --only=D01,D06  # selected scenes (each scene expects the ones before it)
//
// Writes to production like the rehearsal visitor: one visitor (synthetic nickname), one farm,
// one record, one symptom case with a synthetic picture, about 2 AI calls. Shared demo data is only read.

import { spawnSync } from "node:child_process";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const args = Object.fromEntries(process.argv.slice(2).map((a) => {
  const [k, v] = a.replace(/^--/, "").split("=");
  return [k, v ?? true];
}));
const BASE = (process.env.BASE_URL || "https://field-s-clue.vercel.app").replace(/\/$/, "");
const ONLY = args.only ? new Set(String(args.only).split(",")) : null;
const PC = Boolean(args.pc);
const STAMP = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
const OUT = join(process.cwd(), "out", `demo-${STAMP}`);
mkdirSync(OUT, { recursive: true });

const NICK = process.env.DEMO_NICK || `고추새싹${STAMP.slice(14, 19).replace(/-/g, "")}`;
const PIN = process.env.DEMO_PIN || "2580";
const FARM = "베란다 텃밭";
// Rounded town-centre coordinates (not a real farm): only the 5 km forecast grid is shown.
const LAT = "36.57", LON = "128.73";

const size = PC ? { width: 1280, height: 720 } : { width: 390, height: 844 };
const browser = await chromium.launch({ headless: !args.headed, slowMo: 120 });
const context = await browser.newContext({ viewport: size, deviceScaleFactor: PC ? 1 : 2, isMobile: !PC, hasTouch: !PC });

// Captions, a tap ripple, and no dev overlay — drawn in the page so they are in the video.
await context.addInitScript(() => {
  const style = document.createElement("style");
  style.textContent = `
    nextjs-portal{display:none!important}
    #demo-cap{position:fixed;left:12px;right:12px;top:84px;z-index:99999;pointer-events:none;
      background:rgba(31,51,36,.92);color:#fff;border-radius:16px;padding:12px 16px;font:600 16px/1.45 Pretendard,system-ui,sans-serif;
      box-shadow:0 8px 24px rgba(0,0,0,.25);transition:opacity .3s;opacity:0}
    #demo-cap small{display:block;font-weight:500;font-size:13px;opacity:.85;margin-top:2px}
    #demo-cap.on{opacity:1}
    .demo-tap{position:fixed;z-index:99998;width:36px;height:36px;margin:-18px 0 0 -18px;border-radius:50%;
      background:rgba(244,211,94,.55);border:2px solid #f4d35e;pointer-events:none;animation:demo-tap .6s ease-out forwards}
    @keyframes demo-tap{from{transform:scale(.4);opacity:1}to{transform:scale(1.6);opacity:0}}`;
  document.addEventListener("DOMContentLoaded", () => {
    document.head.appendChild(style);
    const cap = document.createElement("div"); cap.id = "demo-cap"; document.body.appendChild(cap);
  });
  window.__caption = (title, sub) => {
    const cap = document.getElementById("demo-cap"); if (!cap) return;
    cap.innerHTML = ""; if (!title) { cap.className = ""; return; }
    cap.textContent = title;
    if (sub) { const s = document.createElement("small"); s.textContent = sub; cap.appendChild(s); }
    cap.className = "on";
  };
  window.addEventListener("pointerdown", (e) => {
    const dot = document.createElement("div"); dot.className = "demo-tap";
    dot.style.left = `${e.clientX}px`; dot.style.top = `${e.clientY}px`;
    document.body.appendChild(dot); setTimeout(() => dot.remove(), 700);
  }, true);
});

const page = await context.newPage();
const started = Date.now();

// Recording: screenshots in a loop at 2× pixels (sharp at phone size, about 15–20 frames a second),
// each kept with its time, then joined by ffmpeg into demo.mp4. Without ffmpeg the frames stay in
// frames/ (see docs/demo-video.md). Chrome's own screencast only gives 1× pixels in mobile emulation.
const FRAMES = join(OUT, "frames");
mkdirSync(FRAMES, { recursive: true });
const frames = [];
const cdp = await context.newCDPSession(page);
const SCALE = PC ? 1 : 2;
let recording = true;
const recorder = (async () => {
  while (recording) {
    const at = Date.now();
    try {
      const { result } = await cdp.send("Runtime.evaluate", { expression: "[scrollX, scrollY]", returnByValue: true });
      const [x, y] = result.value;
      const { data } = await cdp.send("Page.captureScreenshot", { format: "jpeg", quality: 85,
        clip: { x, y, width: size.width, height: size.height, scale: SCALE } });
      const name = `${String(frames.length).padStart(6, "0")}.jpg`;
      writeFileSync(join(FRAMES, name), Buffer.from(data, "base64"));
      frames.push({ name, at });
    } catch { /* navigation in progress; try again */ }
    const spent = Date.now() - at;
    if (spent < 50) await new Promise((done) => setTimeout(done, 50 - spent));
  }
})();

const scenes = [];
const cues = [];
const wait = (ms) => page.waitForTimeout(ms);
const nav = () => page.locator('nav[aria-label="주요 메뉴"]');
const chat = () => page.locator('section[aria-label="Clue 대화"]');

async function caption(title, sub = "", hold = 2600) {
  const at = Date.now() - started;
  await page.evaluate(([t, s]) => window.__caption?.(t, s), [title, sub]).catch(() => {});
  cues.push({ from: at, to: at + hold, text: sub ? `${title}\n${sub}` : title });
  await wait(hold);
}
async function show(locator, hold = 1500) {
  await locator.first().scrollIntoViewIfNeeded().catch(() => {});
  await locator.first().evaluate((el) => el.scrollIntoView({ behavior: "smooth", block: "center" })).catch(() => {});
  await wait(hold);
}
async function type(locator, text) { await locator.click(); await locator.pressSequentially(text, { delay: 70 }); }
async function tab(label) {
  await nav().getByRole("link", { name: new RegExp(`^${label}`) }).click();
  await page.waitForLoadState("networkidle").catch(() => {}); await wait(900);
}
async function idle() {
  await wait(500);
  await page.locator('section[aria-label="Clue 대화"] [role="status"]', { hasText: /근거를 찾는 중|정리하는 중|살펴보는 중/ })
    .first().waitFor({ state: "detached", timeout: 90_000 }).catch(() => {});
  await wait(600);
}

async function scene(id, title, run) {
  if (ONLY && !ONLY.has(id)) return;
  const from = Date.now() - started;
  let error = null;
  try { await run(); } catch (e) {
    error = String(e.message).replace(/\s+/g, " ").slice(0, 300);
    await page.screenshot({ path: join(OUT, `${id}-fail.png`) }).catch(() => {});
  }
  scenes.push({ id, title, from, to: Date.now() - started, error });
  console.log(`${error ? "FAIL" : "OK  "} ${id} ${title}${error ? " — " + error : ""}`);
}

// A synthetic fruit picture (green background, one dark round spot) — never a real photo.
async function syntheticPhoto() {
  const p = await browser.newPage({ viewport: { width: 640, height: 480 } });
  await p.setContent('<body style="margin:0;background:#3b7a3b"><div style="position:absolute;left:220px;top:120px;width:220px;height:260px;border-radius:50%;background:#c2412f"></div><div style="position:absolute;left:300px;top:220px;width:70px;height:70px;border-radius:50%;background:#5a1a10"></div></body>');
  const path = join(OUT, "synthetic-fruit.png");
  await p.screenshot({ path }); await p.close();
  return path;
}

// ---------------- the story ----------------
await scene("D01", "시작 · 첫 화면", async () => {
  await page.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await page.getByLabel("별명").waitFor({ timeout: 120_000 });
  await caption("밭의단서", "처음 농사짓는 사람을 위한 밭 기록 · 증상 단서", 3200);
  await caption("별명과 숫자 4자리면 바로 시작해요", "실제 이름·연락처는 받지 않아요");
  await type(page.getByLabel("별명"), NICK);
  await type(page.getByLabel("숫자 4자리"), PIN);
  await page.getByRole("button", { name: "들어가기" }).click();
  await nav().waitFor({ timeout: 60_000 }); await wait(1200);
});

await scene("D02", "Today · 오늘 처음 오셨나요?", async () => {
  await caption(`${NICK} 농부님, 오늘은 무엇이 궁금하세요?`, "들어오면 항상 Today부터");
  await show(page.getByText("오늘 처음 오셨나요?"));
  await page.getByRole("link", { name: "내 밭 꾸미러 가기" }).click(); await wait(2200);
});

await scene("D03", "My Farm · 나와 밭 꾸미기", async () => {
  await caption("먼저 나를 꾸며요", "모자·상의·멜빵바지 색");
  for (const name of [/모자 고추 빨강/, /상의 단서 노랑/]) {
    const part = String(name).includes("모자") ? "모자" : "상의";
    await page.getByRole("group", { name: "꾸밀 부위" }).getByRole("button", { name: part }).click().catch(() => {});
    await page.getByRole("button", { name }).click().catch(() => {}); await wait(700);
  }
  await page.getByRole("button", { name: "다음: 밭 꾸미기" }).click(); await wait(800);
  const panel = page.locator('section[aria-label="밭 꾸미기"]');
  await caption("밭은 이름만 적으면 끝", "베란다·주말농장도 OK");
  await type(panel.getByLabel("밭 이름"), FARM);
  await panel.getByRole("button", { name: "밭 등록하기" }).click(); await wait(3000);
  await caption("심은 작물을 그려요", "고추 · 파 · 바질 · 양파");
  const map = page.locator('svg[aria-label^="내 밭 구역 지도"]');
  const picker = page.getByRole("group", { name: "그릴 작물" });
  for (const [i, crop] of ["고추", "파", "바질", "양파"].entries()) {
    await picker.evaluate((el) => el.scrollIntoView({ block: "start" })); await wait(300);
    await picker.getByRole("button", { name: crop, exact: true }).click();
    await map.evaluate((el) => el.scrollIntoView({ block: "center" })); await wait(500);
    const box = await map.boundingBox();
    const tall = Math.min(box.height, size.height - 260) * 0.8;
    const x = box.x + 6 + i * (box.width / 4), y = box.y + 6;
    await page.mouse.move(x, y); await page.mouse.down();
    await page.mouse.move(x + box.width / 4 - 14, y + tall, { steps: 12 }); await page.mouse.up(); await wait(500);
  }
  await page.getByRole("button", { name: "구역 저장" }).click(); await wait(1500);
});

await scene("D04", "My Farm · 밭 위치(예보 격자)", async () => {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" })); await wait(800);
  await page.getByRole("button", { name: "밭 정보 · 위치 · 토양" }).click(); await wait(1200);
  await caption("밭 위치는 5 km 예보 격자로만 써요", "날씨를 함께 기록하려고 받아요");
  const manual = page.locator("details", { hasText: "좌표 직접 입력" }).first();
  await show(manual, 500);
  await manual.locator("summary").click();
  await type(manual.getByLabel("위도"), LAT);
  await type(manual.getByLabel("경도"), LON);
  await manual.getByRole("button", { name: "밭 위치 저장" }).click(); await wait(2500);
});

await scene("D05", "My Farm · 물 주기·수확하기", async () => {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" })); await wait(800);
  await caption("내 밭을 걸어 다니는 농부", "옆에 있는 작물을 수확해요(놀이, 기록 아님)");
  await page.getByRole("button", { name: "수확하기" }).click(); await wait(2400);
  await page.getByRole("button", { name: "물 주기" }).click(); await wait(2400);
});

await scene("D06", "Record · 오늘 한 일 한 줄", async () => {
  await tab("Record");
  await caption("오늘 한 일은 그림을 골라 한 줄로", "저장하면 O(했어요)");
  await page.getByRole("button", { name: /물주기/ }).first().click();
  await type(page.locator("textarea[name=notes]"), "고추 모종에 물 줬어요");
  await page.getByRole("button", { name: /기록 저장/ }).click(); await wait(1500);
  await show(page.getByText("지난 기록"), 1800);
});

await scene("D07", "Clue · 궁금한 점 묻기", async () => {
  await tab("Clue");
  await caption("Clue는 식물 의사예요", "공식 자료에서 근거를 찾아 답해요");
  await type(page.locator("#clue-input"), "탄저병은 비가 오면 왜 번지나요?");
  await page.getByRole("button", { name: "보내기" }).click(); await idle();
  await show(chat().locator('div[class*="bot"]').last(), 2500);
});

await scene("D08", "Clue · 사진과 증상 → 탄저병 의심", async () => {
  await caption("사진과 본 모습을 말하면", "보이는 단서를 골라 주고, 내가 확인해요");
  await chat().locator("input[type=file]").nth(1).setInputFiles(await syntheticPhoto());
  await chat().getByText(/사진을 받았어요/).waitFor({ timeout: 20_000 }).catch(() => {});
  await type(page.locator("#clue-input"), "열매에 움푹 들어간 둥근 반점이 생겼어요");
  await page.getByRole("button", { name: "보내기" }).click(); await idle();
  const sug = chat().locator('div[class*="bot"]').last();
  await show(sug, 1500);
  const spot = sug.locator("li").filter({ hasText: "움푹 들어간 원형 반점" }).last();
  await spot.getByRole("button", { name: "있음", exact: true }).click().catch(() => {});
  await chat().getByRole("button", { name: "결과 보기" }).last().click(); await idle();
  const result = chat().locator('div[class*="bot"]').last();
  await show(result.getByText("탄저병 의심"), 500);
  await caption("규칙이 정한 ‘탄저병 의심’", "확진이 아니에요 · 확인한 단서가 근거");
  await show(result.getByText("왜 생겼을까요?"), 400);
  await caption("왜 생겼는지 세 칸으로", "균 · 비바람 · 시기 (공식 원문 요약)");
});

await scene("D09", "Clue · 관리 방법과 등록 약제", async () => {
  const result = chat().locator('div[class*="bot"]').last();
  await show(result.getByText("이렇게 관리해요"), 400);
  await caption("이렇게 관리해요", "검토된 관리 방법을 그림 카드로");
  const cards = result.locator("[data-family]");
  await show(cards.first(), 400);
  await caption("등록 약제는 많이 등록된 계통 5개부터", "추천이 아니라 등록 수 순 · 라벨 확인");
  await cards.first().click(); await wait(1500);
  await show(result.getByText("번갈아 써요"), 500);
  await caption("같은 계통만 쓰지 말고 번갈아", "쓰기 전에 제품 라벨 확인");
  const other = result.locator("summary", { hasText: "어떻게 달라요" }).last();
  await show(other, 300); await other.click(); await wait(800);
  await caption("헷갈리는 역병은?", "관리 방법과 모습을 그림으로");
  await show(result.getByText(/이런 모습이에요/), 2000);
});

await scene("D10", "Clue · 기록하고 같은 날씨 알림 받기", async () => {
  const button = chat().getByRole("button", { name: "기록하고, 비슷한 날씨 오면 알림 받기" }).last();
  await show(button, 400);
  await caption("기록하면 그날 날씨도 함께", "비 · 기온 · 습도 3일 예보를 남겨요");
  await button.click();
  await chat().getByText("Record에서 보기").last().waitFor({ timeout: 30_000 }).catch(() => {});
  await show(chat().getByText("기록했어요").last(), 2200);
});

await scene("D11", "My Farm · 비슷한 날씨 비교 → Inbox", async () => {
  await tab("My Farm");
  await page.getByRole("button", { name: "알림 설정" }).click(); await wait(1000);
  const check = page.getByRole("button", { name: "지금 비교하기" });
  await show(check, 400);
  await caption("앞으로 3일 예보를 내 기록 날씨와 비교", "비슷하면 알림함으로 · 공식 예측 아님");
  await check.click(); await wait(3500);
  await tab("Inbox"); await wait(1200);
  await caption("내 기록에서 찾은 단서가 알림으로", "다음 계절을 미리 챙겨요", 3200);
});

await scene("D12", "다시 들어오기 · 홈 화면 앱", async () => {
  await tab("My Farm");
  const out = page.getByRole("button", { name: "로그아웃" });
  await show(out, 300);
  await out.click(); await page.getByLabel("별명").waitFor({ timeout: 30_000 }); await wait(800);
  await caption("같은 별명 · 숫자로 다시 들어오면", "내 밭과 기록이 그대로");
  await type(page.getByLabel("별명"), NICK);
  await type(page.getByLabel("숫자 4자리"), PIN);
  await page.getByRole("button", { name: "들어가기" }).click();
  await nav().waitFor({ timeout: 60_000 }); await wait(1500);
  await tab("Record"); await wait(1500);
  await caption("밭의단서", "내 밭의 기록에서 찾는 다음 계절의 단서", 3500);
});

await page.evaluate(() => window.__caption?.("")).catch(() => {});
await wait(800);
recording = false;
await recorder;
const ended = Date.now();
await context.close();
await browser.close();

// ---------------- outputs ----------------
// Each frame lasts until the next one was taken.
const list = frames.map((f, i) => `file '${f.name}'\nduration ${(((frames[i + 1]?.at ?? ended) - f.at) / 1000).toFixed(3)}`);
if (frames.length) list.push(`file '${frames.at(-1).name}'`);
writeFileSync(join(FRAMES, "list.txt"), list.join("\n") + "\n");
// Frames start a moment after `started`; shift chapter and caption times by that gap.
const lead = frames.length ? frames[0].at - started : 0;
const ffmpeg = spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
  "-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", "-c:v", "libx264", "-crf", "20", join("..", "demo.mp4")],
  { cwd: FRAMES, stdio: "inherit" });
const made = !ffmpeg.error && ffmpeg.status === 0;
const clock = (ms) => { const s = Math.max(0, Math.floor(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const srtTime = (ms) => { const d = new Date(Math.max(0, ms)); return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}:${String(d.getUTCSeconds()).padStart(2, "0")},${String(d.getUTCMilliseconds()).padStart(3, "0")}`; };
writeFileSync(join(OUT, "chapters.txt"), scenes.map((s, i) => `${clock(i === 0 ? 0 : s.from - lead)} ${s.title}`).join("\n") + "\n");
writeFileSync(join(OUT, "captions.srt"), cues.map((c, i) => `${i + 1}\n${srtTime(c.from - lead)} --> ${srtTime(c.to - lead)}\n${c.text}\n`).join("\n"));
writeFileSync(join(OUT, "demo-report.md"), [
  `# 시연 녹화 ${STAMP}`, "", `대상: ${BASE} · 화면: ${PC ? "PC 1280×720" : "휴대폰 390×844"} · 별명: ${NICK}`, "",
  "| 장면 | 제목 | 시작 | 결과 |", "| --- | --- | --- | --- |",
  ...scenes.map((s) => `| ${s.id} | ${s.title} | ${clock(s.from)} | ${s.error ? "실패: " + s.error.replace(/\|/g, "/") : "완료"} |`),
  "", made ? "파일: demo.mp4(영상), chapters.txt(YouTube 챕터), captions.srt(자막)"
    : "ffmpeg가 없어 영상은 만들지 않았어요. frames/ 폴더에서 docs/demo-video.md의 ffmpeg 명령을 실행하세요.", "",
].join("\n"));
console.log(`\n영상: ${made ? join(OUT, "demo.mp4") : "ffmpeg 없음 → frames/ 폴더 (docs/demo-video.md)"}\n챕터: ${join(OUT, "chapters.txt")}\n자막: ${join(OUT, "captions.srt")}`);
process.exitCode = scenes.some((s) => s.error) ? 1 : 0;
