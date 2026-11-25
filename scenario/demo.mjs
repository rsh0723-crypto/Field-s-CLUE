// Demo video: plays the submission story on a phone-sized screen and records it.
// Output: scenario/out/demo-<time>/demo.mp4 (video, needs ffmpeg), chapters.txt (YouTube chapters),
// captions.srt (subtitles), demo-report.md (which scenes ran). See docs/demo-video.md.
//
//   node demo.mjs                 # production URLs, phone 390×844, headless
//   node demo.mjs --headed        # watch while it records
//   node demo.mjs --pc            # 1280×720 landscape instead of phone
//   node demo.mjs --only=D01,D06  # selected scenes (each scene expects the ones before it)
//   node demo.mjs --dry           # play everything without recording (check only)
//   node demo.mjs --voice         # also speak 똬니's lines (edge-tts) and mix them into demo.mp4
//   node demo.mjs --remix=out\demo-<time>   # only redo the voice mix of a finished recording
//   node demo.mjs --rebuild=out\demo-<time> # make demo.mp4 again from frames/ (e.g. after a crash at the end)
//
// Writes to production: one visitor (nickname 똬니 or a rehearsal name), one farm, two records, one
// symptom case, one AI call. Shared demo data is only read. Story parts play /story (no sign-in).

import { spawnSync } from "node:child_process";
import { createHash } from "node:crypto";
import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const args = Object.fromEntries(process.argv.slice(2).map((a) => {
  const [k, v] = a.replace(/^--/, "").split("=");
  return [k, v ?? true];
}));
// --rebuild: the run stopped before writing the video (e.g. the browser closed badly at the end).
// Frames and their times, voices and lines are written to disk while recording (frames/times.txt,
// live.jsonl), so the video can be made again without recording. Old folders without times.txt
// use each frame file's modified time and have no voice.
if (args.rebuild) {
  const dir = String(args.rebuild), fdir = join(dir, "frames");
  let shots = existsSync(join(fdir, "times.txt"))
    ? readFileSync(join(fdir, "times.txt"), "utf8").trim().split(/\r?\n/).map((l) => { const [name, at] = l.split(" "); return { name, at: Number(at) }; })
    : readdirSync(fdir).filter((f) => f.endsWith(".jpg")).sort().map((name) => ({ name, at: statSync(join(fdir, name)).mtimeMs }));
  shots = shots.filter((f) => existsSync(join(fdir, f.name)));
  if (!shots.length) { console.log("frames 폴더에 화면이 없어요."); process.exit(1); }
  const live = existsSync(join(dir, "live.jsonl")) ? readFileSync(join(dir, "live.jsonl"), "utf8").trim().split(/\r?\n/).filter(Boolean).map((l) => JSON.parse(l)) : [];
  const voiced = live.filter((e) => e.kind === "voice");
  const end = shots.at(-1).at + 1500;
  const list = shots.map((f, i) => `file '${f.name}'\nduration ${(((shots[i + 1]?.at ?? end) - f.at) / 1000).toFixed(3)}`);
  list.push(`file '${shots.at(-1).name}'`);
  writeFileSync(join(fdir, "list.txt"), list.join("\n") + "\n");
  const out = voiced.length ? "demo-silent.mp4" : "demo.mp4";
  const r = spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
    "-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", "-c:v", "libx264", "-crf", "20", join("..", out)], { cwd: fdir, stdio: "inherit" });
  if (r.error || r.status !== 0) { console.log("영상 만들기에 실패했어요."); process.exit(1); }
  let ok = true;
  if (voiced.length) {
    const vlist = voiced.filter((v) => existsSync(v.file)).map((v) => ({ ms: Math.max(0, Math.round(v.wall - shots[0].at)), file: v.file }));
    writeFileSync(join(dir, "voices.json"), JSON.stringify(vlist, null, 1));
    ok = mixVoices(dir, vlist);
  }
  console.log(ok ? `영상을 다시 만들었어요: ${join(dir, "demo.mp4")}${voiced.length ? " (목소리 포함)" : " (목소리 정보가 없어 소리 없음)"}` : "목소리 합치기에 실패했어요.");
  process.exit(ok ? 0 : 1);
}

// --remix: a recording finished (demo-silent.mp4) but the voice mix failed; mix again, no browser.
if (args.remix) {
  const dir = String(args.remix);
  let list = existsSync(join(dir, "voices.json")) ? JSON.parse(readFileSync(join(dir, "voices.json"), "utf8")) : null;
  if (!list) {
    // Older runs: delays from voice-mix.txt, texts from voice-lines.txt, clips from voice-cache (same order).
    const delays = [...readFileSync(join(dir, "voice-mix.txt"), "utf8").matchAll(/adelay=(\d+)\|/g)].map((m) => Number(m[1]));
    const texts = readFileSync(join(dir, "voice-lines.txt"), "utf8").split(/\r?\n/).map((l) => l.replace(/^\d+:\d{2}\s+/, "").trim()).filter(Boolean);
    const tts = process.env.DEMO_TTS || "edge", name = process.env.DEMO_VOICE || "ko-KR-SunHiNeural";
    const files = texts.map((t) => join(process.cwd(), "voice-cache", `${createHash("sha1").update(`${tts}|${name}|${t}`).digest("hex").slice(0, 16)}.mp3`)).filter(existsSync);
    if (files.length !== delays.length) { console.log(`목소리 ${delays.length}개 중 ${files.length}개만 찾았어요. 다시 녹화해 주세요.`); process.exit(1); }
    list = delays.map((ms, i) => ({ ms, file: files[i] }));
  }
  const ok = mixVoices(dir, list);
  console.log(ok ? `목소리를 넣었어요: ${join(dir, "demo.mp4")}` : "목소리 합치기에 실패했어요.");
  process.exit(ok ? 0 : 1);
}

const BASE = (process.env.BASE_URL || "https://field-s-clue.vercel.app").replace(/\/$/, "");
const ONLY = args.only ? new Set(String(args.only).split(",")) : null;
const PC = Boolean(args.pc);
const STAMP = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
const OUT = join(process.cwd(), "out", `demo-${STAMP}`);
mkdirSync(OUT, { recursive: true });

// Final recording: DEMO_NICK=똬니. Rehearsals: another nickname (each run adds a farm; 5 per farmer).
const NICK = process.env.DEMO_NICK || `똬니연습${STAMP.slice(14, 19).replace(/-/g, "")}`;
const PIN = process.env.DEMO_PIN || "2580";
const FARM = "똬니s 텃밭";
// Rounded town-centre coordinates (not a real farm): only the 5 km forecast grid is shown.
const LAT = "36.57", LON = "128.73";

const size = PC ? { width: 1280, height: 720 } : { width: 390, height: 844 };
const browser = await chromium.launch({ headless: !args.headed, slowMo: 120 });
const context = await browser.newContext({ viewport: size, deviceScaleFactor: PC ? 1 : 2, isMobile: !PC, hasTouch: !PC });

await context.addInitScript(() => {
  try { localStorage.setItem("fields-clue-look", JSON.stringify({ cap: "#c2412f", shirt: "#3b5fa0", overall: "#6b4a2f" })); } catch { /* ignore */ }
});
// Captions, a tap ripple, and no dev overlay — drawn in the page so they are in the video.
await context.addInitScript(() => {
  const style = document.createElement("style");
  style.textContent = `
    nextjs-portal{display:none!important}
    #demo-cap{position:fixed;left:14px;right:14px;top:84px;z-index:99999;pointer-events:none;text-align:center;
      background:rgba(255,255,255,.28);-webkit-backdrop-filter:blur(7px);backdrop-filter:blur(7px);border-radius:14px;color:#fff;padding:6px 8px;font:700 19px/1.45 "Noto Sans KR",system-ui,sans-serif;letter-spacing:-.01em;
      text-shadow:0 0 3px #000,0 0 3px #000,1px 1px 0 #000,-1px -1px 0 #000,1px -1px 0 #000,-1px 1px 0 #000,0 2px 6px rgba(0,0,0,.6);
      transition:opacity .3s;opacity:0}
    #demo-cap small{display:block;font-weight:500;font-size:14px;margin-top:4px}
    #demo-cap .who{display:inline-block;margin-right:8px;padding:0 9px;border-radius:999px;background:#f4d35e;color:#1f3324;font-size:13px;font-weight:800;text-shadow:none;vertical-align:2px}
    #demo-cap.on{opacity:1}
    .demo-tap{position:fixed;z-index:99998;width:36px;height:36px;margin:-18px 0 0 -18px;border-radius:50%;
      background:rgba(244,211,94,.55);border:2px solid #f4d35e;pointer-events:none;animation:demo-tap .6s ease-out forwards}
    @keyframes demo-tap{from{transform:scale(.4);opacity:1}to{transform:scale(1.6);opacity:0}}`;
  document.addEventListener("DOMContentLoaded", () => {
    const font = document.createElement("link"); font.rel = "stylesheet";
    font.href = "https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@500;700&display=swap";
    document.head.appendChild(font);
    document.head.appendChild(style);
    const cap = document.createElement("div"); cap.id = "demo-cap"; document.body.appendChild(cap);
  });
  window.__caption = (title, sub) => {
    const cap = document.getElementById("demo-cap"); if (!cap) return;
    cap.innerHTML = ""; if (!title) { cap.className = ""; return; }
    const who = document.createElement("span"); who.className = "who"; who.textContent = "똬니";
    cap.appendChild(who); cap.appendChild(document.createTextNode(title));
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
// --dry plays every scene without taking frames (a quick check that the script still matches the app).
let recording = !args.dry;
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
      appendFileSync(join(FRAMES, "times.txt"), `${name} ${at}\n`);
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

// ---------------- voice (optional) ----------------
// --voice speaks 똬니's lines: app captions (the big line) and the story bubbles. Clips are cached in
// scenario/voice-cache, so a second run needs no network. DEMO_TTS=edge (default, the edge-tts command)
// or sine (a test tone, for checking the mixing without a TTS). DEMO_VOICE picks the edge voice.
const VOICE = Boolean(args.voice) && !args.dry;
const TTS = process.env.DEMO_TTS || "edge";
const VOICE_NAME = process.env.DEMO_VOICE || "ko-KR-SunHiNeural";
const CACHE = join(process.cwd(), "voice-cache");
const voices = [];
const lines = [];
// Written as it happens, so --rebuild can make the video even if the run stops before the end.
const keep = (entry) => { try { appendFileSync(join(OUT, "live.jsonl"), JSON.stringify(entry) + "\n"); } catch { /* ignore */ } };
const spoken = (text) => String(text).replace(/\([^)]*\)/g, "").replace(/[ㅠㅜㅎ~“”‘’"]/g, "").replace(/\s+/g, " ").trim();
function seconds(file) {
  const r = spawnSync("ffprobe", ["-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", file], { encoding: "utf8" });
  return Number.parseFloat(r.stdout) || 0;
}
// On Windows, pip often puts the edge-tts command outside PATH; the Python module works anyway.
// DEMO_EDGE_TTS can name the command (e.g. a full path to edge-tts.exe).
const EDGE_CANDIDATES = [
  ...(process.env.DEMO_EDGE_TTS ? [[process.env.DEMO_EDGE_TTS]] : []),
  ["edge-tts"], ["py", "-m", "edge_tts"], ["python", "-m", "edge_tts"], ["python3", "-m", "edge_tts"],
];
let edgeFound = null;
function edgeTts(rest) {
  for (const command of edgeFound ? [edgeFound] : EDGE_CANDIDATES) {
    const r = spawnSync(command[0], [...command.slice(1), ...rest], { encoding: "utf8" });
    if (r.error?.code === "ENOENT" || (r.status !== 0 && /No module named/.test(r.stderr || ""))) continue;
    edgeFound = command;
    return r;
  }
  return { error: new Error("edge-tts를 찾지 못했어요. `py -m pip install edge-tts` 후 PowerShell을 새로 열어 주세요.") };
}

function clip(text) {
  const say = spoken(text);
  if (!VOICE || !say) return null;
  mkdirSync(CACHE, { recursive: true });
  const file = join(CACHE, `${createHash("sha1").update(`${TTS}|${VOICE_NAME}|${say}`).digest("hex").slice(0, 16)}.mp3`);
  if (!existsSync(file)) {
    const r = TTS === "sine"
      ? spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "lavfi", "-i", `sine=frequency=440:duration=${Math.min(4, 0.12 * say.length).toFixed(2)}`, file])
      : edgeTts(["--voice", VOICE_NAME, "--rate=+8%", "--text", say, "--write-media", file]);
    if (r.error || r.status !== 0 || !existsSync(file)) {
      console.log(`목소리를 만들지 못했어요(${TTS}): ${say.slice(0, 30)} — ${r.error?.message || r.stderr || ""}`.slice(0, 200));
      return null;
    }
  }
  return { file, ms: Math.round(seconds(file) * 1000) };
}

// The graph is passed inline (-filter_complex): -filter_complex_script is gone in recent ffmpeg (8.x).
function mixVoices(dir, list) {
  const graph = list.map((v, i) => `[${i + 1}:a]adelay=${v.ms}|${v.ms}[v${i}]`).join(";")
    + `;${list.map((_, i) => `[v${i}]`).join("")}amix=inputs=${list.length}:normalize=0:dropout_transition=0[voice]`;
  const mix = spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-i", "demo-silent.mp4", ...list.flatMap((v) => ["-i", v.file]),
    "-filter_complex", graph, "-map", "0:v", "-map", "[voice]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "demo.mp4"],
    { cwd: dir, encoding: "utf8" });
  if (mix.error || mix.status !== 0) console.log(`목소리 합치기 실패: ${mix.error?.message || mix.stderr || ""}`.slice(0, 400));
  return !mix.error && mix.status === 0;
}

async function caption(title, sub = "", hold = 2600) {
  const voice = clip(title);
  if (voice) hold = Math.max(hold, voice.ms + 500);
  const at = Date.now() - started;
  if (voice) { voices.push({ at, file: voice.file }); keep({ kind: "voice", wall: started + at, file: voice.file }); }
  lines.push({ at, text: spoken(title) });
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

// ---------------- the story ----------------
// Animated parts come from the app's /story page (made with the app's own farm scene);
// the app parts are real screens. 똬니 is a made-up character; captions are 똬니's words.
async function film(name) {
  await page.evaluate(() => window.__caption?.("")).catch(() => {});
  await page.goto(`${BASE}/story?s=${name}`, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await page.waitForSelector(`body[data-story-done="${name}"]`, { state: "attached", timeout: 90_000 });
  const log = await page.evaluate(() => window.__storyLog || []).catch(() => []);
  for (const beat of log) {
    if (!beat.say) continue;
    lines.push({ at: beat.at - started, text: spoken(beat.say) });
    const voice = clip(beat.say);
    if (voice) { voices.push({ at: beat.at - started + 300, file: voice.file }); keep({ kind: "voice", wall: beat.at + 300, file: voice.file }); }
  }
  await wait(300);
}
async function app(path = "/") {
  await page.goto(`${BASE}${path}`, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await page.waitForLoadState("networkidle").catch(() => {}); await wait(1200);
}

await scene("A1", "똬니의 텃밭 · 고추에 반점 · 밭의단서를 찾다", () => film("intro"));

// 똬니 may already exist (an earlier or stopped recording): the same nickname and number log back in,
// an existing 똬니s 텃밭 is reused (no second farm) and existing zones are shown instead of redrawn.
await scene("D01", "똬니로 들어가기", async () => {
  await app("/");
  await page.getByLabel("별명").waitFor({ timeout: 120_000 });
  await caption("별명이랑 숫자 4자리면 바로 시작이네!", "실제 이름·연락처는 안 받아요");
  await type(page.getByLabel("별명"), NICK);
  await type(page.getByLabel("숫자 4자리"), PIN);
  await page.getByRole("button", { name: "들어가기" }).click();
  await nav().waitFor({ timeout: 60_000 }); await wait(1500);
  const chooser = page.getByRole("heading", { name: /어느 밭으로 갈까요/ });
  if (await chooser.count()) {
    const mine = page.getByRole("button", { name: new RegExp(FARM) });
    await (await mine.count() ? mine.first() : page.locator('[class*="chooserCard"]').first()).click();
    await wait(1500);
  }
});

await scene("D02", "Today → 내 밭 꾸미기", async () => {
  await caption("“오늘은 무엇이 궁금하세요?” 나를 반겨 주네", "일단 내 밭부터 꾸며 볼까?");
  const first = page.getByRole("link", { name: "내 밭 꾸미러 가기" });
  if (await first.count()) { await first.click(); await wait(2200); }
  else {
    await tab("My Farm");
    await page.getByRole("button", { name: "나 꾸미기" }).click(); await wait(1200);
  }
  await caption("나랑 똑 닮은 캐릭터!", "모자·상의·멜빵바지 색도 바꿀 수 있어요", 2400);
  await page.getByRole("button", { name: "다음: 밭 꾸미기" }).click(); await wait(800);
  const panel = page.locator('section[aria-label="밭 꾸미기"]');
  const nameField = panel.getByLabel("밭 이름");
  if (await nameField.count()) {
    await caption("밭 이름은… 똬니s 텃밭!", "이름만 적으면 등록 끝");
    await type(nameField, FARM);
    await panel.getByRole("button", { name: "밭 등록하기" }).click(); await wait(3000);
  } else {
    await caption("내 밭, 똬니s 텃밭!", "이름만 적으면 등록 끝");
  }
  const map = page.locator('svg[aria-label^="내 밭 구역 지도"]');
  await map.waitFor({ timeout: 30_000 });
  const zones = Number((await map.getAttribute("aria-label"))?.match(/구역 (\d+)개/)?.[1] || 0);
  await caption("고추, 파, 바질, 양파, 가지까지 알록달록!", "심은 자리를 손가락으로 그려요");
  if (zones > 0) { await show(map, 2200); return; }
  const picker = page.getByRole("group", { name: "그릴 작물" });
  const crops = ["고추", "파", "바질", "양파", "가지"];
  for (const [i, crop] of crops.entries()) {
    await picker.evaluate((el) => el.scrollIntoView({ block: "start" })); await wait(300);
    await picker.getByRole("button", { name: crop, exact: true }).click();
    await map.evaluate((el) => el.scrollIntoView({ block: "center" })); await wait(500);
    const box = await map.boundingBox();
    const tall = Math.min(box.height, size.height - 260) * 0.8;
    const w = box.width / crops.length;
    const x = box.x + 4 + i * w, y = box.y + 6;
    await page.mouse.move(x, y); await page.mouse.down();
    await page.mouse.move(x + w - 10, y + tall, { steps: 12 }); await page.mouse.up(); await wait(500);
  }
  await page.getByRole("button", { name: "구역 저장" }).click(); await wait(1500);
});

await scene("D03", "밭 위치(예보 격자)", async () => {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" })); await wait(800);
  await page.getByRole("button", { name: "밭 정보 · 위치 · 토양" }).click(); await wait(1200);
  await caption("날씨도 같이 남기려면 위치를 넣어 둬야지", "정확한 위치 대신 5 km 예보 격자로만 써요");
  const manual = page.locator("details", { hasText: "좌표 직접 입력" }).first();
  await show(manual, 500);
  await manual.locator("summary").click();
  await type(manual.getByLabel("위도"), LAT);
  await type(manual.getByLabel("경도"), LON);
  await manual.getByRole("button", { name: "밭 위치 저장" }).click(); await wait(2500);
});

await scene("D04", "어, 이런 것도 있네! · 수확·물 주기", async () => {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" })); await wait(800);
  await caption("어? 이런 것도 있네!", "내가 내 밭을 걸어 다녀요");
  await page.getByRole("button", { name: "수확하기" }).click(); await wait(2400);
  await caption("옆에 있는 작물을 수확하네 ㅎㅎ", "놀이예요 · 기록으로 남지 않아요", 1200);
  await page.getByRole("button", { name: "물 주기" }).click(); await wait(2400);
});

await scene("D05", "Clue · 고추 반점 물어보기", async () => {
  await tab("Clue");
  await caption("이제 진짜 고민을 물어봐야지", "Clue는 식물 의사예요");
  await type(page.locator("#clue-input"), "제가 키우던 고추에 움푹 들어간 반점이 생겼어요. 도와주세요 ㅠㅠ");
  await page.getByRole("button", { name: "보내기" }).click(); await idle();
  const sug = chat().locator('div[class*="bot"]').last();
  await show(sug, 800);
  await caption("보이는 모습을 골라 주네", "본 것과 맞는지 내가 확인해요");
  const spot = sug.locator("li").filter({ hasText: "움푹 들어간 원형 반점" }).last();
  await spot.getByRole("button", { name: "있음", exact: true }).click().catch(() => {});
  await chat().getByRole("button", { name: "결과 보기" }).last().click(); await idle();
  await caption("탄저병 ‘의심’이래!", "내가 확인한 단서가 근거예요");
});

await scene("D06", "아하! 원인 → 기록 → 관리·약제", async () => {
  const result = chat().locator('div[class*="bot"]').last();
  await show(result.getByText("왜 생겼을까요?"), 400);
  await caption("아하, 비바람에 균이 퍼져서 생기는구나!", "따뜻하고 비 많은 7~9월에 많대요");
  const keep = chat().getByRole("button", { name: "기록하고, 비슷한 날씨 오면 알림 받기" }).last();
  await show(keep, 400);
  await caption("다음에 또 생길 수 있으니 기록해 둬야지", "그날 비·기온·습도 예보도 함께 남아요");
  await keep.click();
  await chat().getByText("Record에서 보기").last().waitFor({ timeout: 30_000 }).catch(() => {});
  await show(chat().getByText("기록했어요").last(), 1500);
  await show(result.getByText("이렇게 관리해요"), 400);
  await caption("이렇게 관리하면 되는구나", "검토된 관리 방법");
  const cards = result.locator("[data-family]");
  await show(cards.first(), 400);
  await caption("약은 등록된 것 중에서, 많이 등록된 계통부터 보자", "추천이 아니라 등록 수 순이에요");
  await cards.first().click(); await wait(1500);
  await show(result.getByText("번갈아 써요"), 500);
  await caption("같은 계통만 쓰지 말고 번갈아! 라벨도 꼭 확인", "이걸 먼저 하고 방제하러 가야지");
});

await scene("A2", "방제하기", () => film("spray"));

await scene("D07", "Record 확인 · 물 준 것도 기록", async () => {
  await app("/record");
  await caption("기록이 잘 남았나 볼까?", "증상 기록과 그날 날씨");
  await show(page.getByText("증상 기록").first(), 2200);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" })); await wait(600);
  await caption("아참, 오늘 다른 작물에 물도 줬지!", "그림을 골라 한 줄로");
  await page.getByRole("button", { name: /물주기/ }).first().click();
  await type(page.locator("textarea[name=notes]"), "바질이랑 파에 물 줬어요");
  await page.getByRole("button", { name: /기록 저장/ }).click(); await wait(1500);
  await show(page.getByText("지난 기록"), 600);
  await caption("오늘 하루 끝!", "O는 ‘했어요’", 2800);
});

await scene("A3", "고추가 다시 건강해지고 · 1년 뒤", () => film("recover"));

await scene("D08", "1년 뒤 · 비슷한 날씨 알림", async () => {
  await app("/farm");
  await page.getByRole("button", { name: "알림 설정" }).click(); await wait(1000);
  const check = page.getByRole("button", { name: "지금 비교하기" });
  await show(check, 400);
  await caption("(1년 뒤를 가정한 장면) 다가오는 3일 예보를 내 기록 날씨와 비교해요", "시연에서는 오늘 예보로 비교 · 공식 예측 아님", 3200);
  await check.click(); await wait(3500);
  await tab("Inbox"); await wait(1000);
  const alert = page.getByText(/비슷한 날씨|작년|증상 기록/).first();
  await show(alert, 400);
  await caption("띠링! 작년 그 증상 때랑 비슷한 날씨래", "미리 챙기라고 알려 줘요", 3000);
  await alert.click().catch(() => {}); await wait(2000);
});

await scene("A4", "미리 대처 · 올해는 무사히", () => film("prevent"));

await page.evaluate(() => window.__caption?.("")).catch(() => {});
await wait(800);
recording = false;
await recorder;
const ended = Date.now();
// Closing can fail when Chrome already went away; the frames are on disk, so keep going.
await context.close().catch((e) => console.log(`브라우저 닫기 경고(무시): ${String(e.message).split("\n")[0]}`));
await browser.close().catch(() => {});

// ---------------- outputs ----------------
// Each frame lasts until the next one was taken.
const list = frames.map((f, i) => `file '${f.name}'\nduration ${(((frames[i + 1]?.at ?? ended) - f.at) / 1000).toFixed(3)}`);
if (frames.length) list.push(`file '${frames.at(-1).name}'`);
writeFileSync(join(FRAMES, "list.txt"), list.join("\n") + "\n");
// Frames start a moment after `started`; shift chapter and caption times by that gap.
const lead = frames.length ? frames[0].at - started : 0;
const ffmpeg = !frames.length ? { status: 1 } : spawnSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "list.txt",
  "-vf", "fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2,format=yuv420p", "-c:v", "libx264", "-crf", "20", join("..", voices.length ? "demo-silent.mp4" : "demo.mp4")],
  { cwd: FRAMES, stdio: "inherit" });
let made = frames.length > 0 && !ffmpeg.error && ffmpeg.status === 0;
// Voice: each clip delayed to the moment its line appeared, all mixed into one track.
if (made && voices.length) {
  const list = voices.map((v) => ({ ms: Math.max(0, v.at - (frames[0].at - started)), file: v.file }));
  writeFileSync(join(OUT, "voices.json"), JSON.stringify(list, null, 1));
  made = mixVoices(OUT, list);
}
const clock = (ms) => { const s = Math.max(0, Math.floor(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const srtTime = (ms) => { const d = new Date(Math.max(0, ms)); return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}:${String(d.getUTCSeconds()).padStart(2, "0")},${String(d.getUTCMilliseconds()).padStart(3, "0")}`; };
writeFileSync(join(OUT, "chapters.txt"), scenes.map((s, i) => `${clock(i === 0 ? 0 : s.from - lead)} ${s.title}`).join("\n") + "\n");
// What 똬니 says and when: read it aloud along the video to record your own voice instead.
writeFileSync(join(OUT, "voice-lines.txt"), lines.filter((l) => l.text).map((l) => `${clock(l.at - lead)}  ${l.text}`).join("\n") + "\n");
writeFileSync(join(OUT, "captions.srt"), cues.map((c, i) => `${i + 1}\n${srtTime(c.from - lead)} --> ${srtTime(c.to - lead)}\n${c.text}\n`).join("\n"));
writeFileSync(join(OUT, "demo-report.md"), [
  `# 시연 녹화 ${STAMP}`, "", `대상: ${BASE} · 화면: ${PC ? "PC 1280×720" : "휴대폰 390×844"} · 별명: ${NICK}`, "",
  "| 장면 | 제목 | 시작 | 결과 |", "| --- | --- | --- | --- |",
  ...scenes.map((s) => `| ${s.id} | ${s.title} | ${clock(s.from)} | ${s.error ? "실패: " + s.error.replace(/\|/g, "/") : "완료"} |`),
  "", made ? `파일: demo.mp4(영상${voices.length ? ", 목소리 포함" : ""}), chapters.txt(YouTube 챕터), captions.srt(자막), voice-lines.txt(대사·시간)`
    : "ffmpeg가 없어 영상은 만들지 않았어요. frames/ 폴더에서 docs/demo-video.md의 ffmpeg 명령을 실행하세요.", "",
].join("\n"));
console.log(`\n영상: ${args.dry ? "녹화 안 함(--dry)" : made ? join(OUT, "demo.mp4") : "ffmpeg 없음 → frames/ 폴더 (docs/demo-video.md)"}\n챕터: ${join(OUT, "chapters.txt")}\n자막: ${join(OUT, "captions.srt")}`);
process.exitCode = scenes.some((s) => s.error) ? 1 : 0;
