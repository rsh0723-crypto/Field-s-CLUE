// One story, three pepper diseases (hackathon demo, docs/hackathon-demo.md). Runs the app from the
// first screen to the end on a phone-sized screen and leaves a report like run.mjs:
// scenario/out/pepper3-<time>/report.{md,json}, shots/, network.jsonl, console.jsonl.
//
//   node pepper3.mjs                # production URLs, headless
//   node pepper3.mjs --headed       # watch it (add --slow to follow along on a projector)
//   node pepper3.mjs --only=P01,P02,P03   # each step expects the ones before it
//   BASE_URL=http://localhost:3000 node pepper3.mjs
//
// The three diseases, chosen so each shows a different part of the rules (all from reviewed relations):
//   P03 흰가루병   잎 뒷면 흰 가루 → '흰가루병 의심' at once → record + similar-weather alert
//   P04 바이러스병 잎 모자이크 → group verdict '바이러스병 의심' → aphid (진딧물) registered products
//   P05 시들음병   포기 전체 시듦 → held → '하나만 더 볼게요' (아랫잎부터 시듦) → '시들음병 의심'
//                  → look-alike 역병 with the NCPMS sentence that calls them alike
// Writes to production: one new visitor, one farm (rounded town-centre location, not a real farm),
// three symptom cases, three records, about three AI calls (visitor limit is 5 a day; a new visitor per run).

import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const args = Object.fromEntries(process.argv.slice(2).map((a) => {
  const [k, v] = a.replace(/^--/, "").split("=");
  return [k, v ?? true];
}));
const BASE = (process.env.BASE_URL || "https://field-s-clue.vercel.app").replace(/\/$/, "");
const ONLY = args.only ? new Set(String(args.only).split(",")) : null;
const STAMP = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
const OUT = join(process.cwd(), "out", `pepper3-${STAMP}`);
const SHOTS = join(OUT, "shots");
mkdirSync(SHOTS, { recursive: true });

const NICK = process.env.PEPPER3_NICK || `고추셋${STAMP.slice(11, 19).replace(/-/g, "")}`;
const PIN = process.env.PEPPER3_PIN || "1357";
const FARM = `${NICK}의 고추밭`;
const LAT = "36.57", LON = "128.73"; // rounded town centre, only the 5 km forecast grid is used

// Each disease: what the farmer types, the sign that must be '있음', and what the screen must show.
const DISEASES = {
  powdery: { text: "고추 잎 뒷면에 흰 가루가 묻은 것처럼 보여요", sign: "흰 가루", verdict: "흰가루병 의심" },
  virus: { text: "고추 잎이 얼룩덜룩하게 모자이크 무늬가 생겼어요", sign: "모자이크 무늬", verdict: "바이러스병 의심" },
  wilt: { text: "고추 포기 전체가 시들어 죽었어요", sign: "포기 전체가 시들어", verdict: "시들음병 의심" },
};

const results = [];
const network = [];
const consoleLog = [];
const redact = (text) => String(text ?? "").replace(/(token|apiKey|serviceKey|password)=[^&\s]+/gi, "$1=[REDACTED]")
  .replace(/Bearer\s+[A-Za-z0-9._-]+/g, "Bearer [REDACTED]");
const short = (text, n = 600) => { const t = String(text ?? "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n) + "…" : t; };

let current = "setup";
function watch(page) {
  const started = new Map();
  page.on("request", (r) => started.set(r, Date.now()));
  page.on("response", (r) => {
    const req = r.request();
    if (!/^https?:/.test(r.url()) || /\.(png|jpg|svg|woff2?|css|js)(\?|$)/.test(r.url()) || r.url().includes("/_next/")) return;
    const u = new URL(r.url());
    network.push({ step: current, method: req.method(), host: u.host, path: u.pathname, query: redact(u.search).slice(0, 200),
      status: r.status(), ms: Date.now() - (started.get(req) ?? Date.now()) });
  });
  page.on("console", (m) => { if (["error", "warning"].includes(m.type())) consoleLog.push({ step: current, type: m.type(), text: redact(short(m.text(), 400)) }); });
  page.on("pageerror", (e) => consoleLog.push({ step: current, type: "pageerror", text: redact(short(e.message, 400)) }));
}

async function step(id, title, fn) {
  if (ONLY && !ONLY.has(id)) return;
  current = id;
  const began = Date.now();
  const checks = [];
  const check = (name, ok, expected, observed) => { checks.push({ name, ok: !!ok, expected, observed: short(observed, 300) }); return !!ok; };
  let error = null; let notes = "";
  try { notes = (await fn(check)) || ""; } catch (e) { error = redact(short(e.message, 500)); }
  try { await page.screenshot({ path: join(SHOTS, `${id}.png`), fullPage: true }); } catch { /* closed */ }
  const failed = error || checks.some((c) => !c.ok);
  results.push({ id, title, status: failed ? "fail" : checks.length ? "pass" : "info", ms: Date.now() - began, checks, error,
    notes: short(notes, 800), screenshot: `shots/${id}.png`, url: redact(page.url()),
    network_errors: network.filter((n) => n.step === id && n.status >= 400).map((n) => `${n.method} ${n.path} → ${n.status}`),
    console: consoleLog.filter((c) => c.step === id).map((c) => `${c.type}: ${c.text}`) });
  console.log(`${(failed ? "FAIL" : checks.length ? "PASS" : "INFO").padEnd(4)} ${id} ${title}${error ? " — " + error : ""}`);
}

// ---------- app helpers ----------
const chat = () => page.locator('section[aria-label="Clue 대화"]');
const lastBot = () => chat().locator('div[class*="bot"]').last();
async function idle(timeout = 90_000) {
  await page.waitForTimeout(400);
  await page.locator('section[aria-label="Clue 대화"] [role="status"]', { hasText: /근거를 찾는 중|정리하는 중|살펴보는 중|분석/ })
    .first().waitFor({ state: "detached", timeout }).catch(() => {});
  await page.waitForTimeout(400);
}
async function tab(label) {
  await page.locator('nav[aria-label="주요 메뉴"]').getByRole("link", { name: new RegExp(`^${label}`) }).click();
  await page.waitForLoadState("networkidle").catch(() => {}); await page.waitForTimeout(800);
}
let waitedForLimit = 0;
async function send(text) {
  for (let attempt = 0; attempt < 2; attempt++) {
    await page.locator("#clue-input").fill(text);
    await page.getByRole("button", { name: "보내기" }).click();
    await idle();
    // The site allows a few AI calls a minute for everyone (DEMO_AI_MINUTE_LIMIT); wait once, then retry.
    if (!(await lastBot().innerText()).includes("사용 한도에 도달")) return;
    waitedForLimit += 1;
    console.log("  AI 분당 한도에 걸려 65초 기다린 뒤 한 번 더 보내요.");
    await page.waitForTimeout(65_000);
  }
}
// The suggested signs come from AI (or sentence rules when AI is unavailable), so they vary. Make them
// the same every run: the target sign '있음', any other suggested '있음' → '모름' (not '없음', which
// would count as evidence against a disease).
async function confirmOnly(signPart) {
  const bot = lastBot();
  await bot.getByText("보이는 특징").first().waitFor({ timeout: 60_000 });
  const groups = bot.getByRole("group", { name: / 관측$/ });
  const names = [];
  for (let i = 0; i < await groups.count(); i++) {
    const group = groups.nth(i);
    const name = (await group.getAttribute("aria-label")) || "";
    const on = (await group.locator('[aria-pressed="true"]').textContent().catch(() => "")) || "";
    if (name.includes(signPart)) { if (on !== "있음") await group.getByRole("button", { name: "있음", exact: true }).click(); names.push(`${name}: 있음`); }
    else if (on === "있음") { await group.getByRole("button", { name: "모름", exact: true }).click(); names.push(`${name}: 있음→모름`); }
  }
  if (!names.some((n) => n.includes(signPart))) {
    // Not suggested: pick it from '다른 단서 직접 고르기'.
    const summary = bot.locator("summary", { hasText: "다른 단서 직접 고르기" }).last();
    const more = summary.locator("xpath=..");
    if (!(await more.evaluate((d) => d.open))) await summary.click();
    await more.getByPlaceholder(/잎, 흰 가루/).fill(signPart);
    await more.getByRole("group", { name: new RegExp(signPart) }).first().getByRole("button", { name: "있음", exact: true }).click();
    names.push(`${signPart}: 직접 골라 있음`);
  }
  return { mode: (await bot.innerText()).includes("AI 제안") ? "AI" : "문장 비교", names };
}
async function analyse() {
  await lastBot().getByRole("button", { name: "이대로 분석하기" }).click();
  await lastBot().getByText(/규칙 판정 · 확진 아님|병명 판정 보류/).first().waitFor({ timeout: 60_000 });
  await page.waitForTimeout(600);
}
// Extra screenshots of the moments worth showing (the step's own shot is taken at its end).
async function snap(name, locator) {
  await locator.first().scrollIntoViewIfNeeded().catch(() => {});
  await locator.first().evaluate((el) => el.scrollIntoView({ block: "start" })).catch(() => {});
  await page.waitForTimeout(400);
  await page.screenshot({ path: join(SHOTS, `${current}-${name}.png`) }).catch(() => {});
}
async function keep(choice) {
  await lastBot().getByRole("button", { name: choice, exact: true }).click();
  await lastBot().getByText(/기록하고 알림을 켰어요|기록했어요|알림을 켰어요/).first().waitFor({ timeout: 30_000 });
}

// ---------- run ----------
const browser = await chromium.launch({ headless: !args.headed, slowMo: args.slow ? 350 : 0 });
const context = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
await context.addInitScript(() => { const s = document.createElement("style"); s.textContent = "nextjs-portal{display:none!important}"; document.addEventListener("DOMContentLoaded", () => document.head.appendChild(s)); });
const page = await context.newPage();
watch(page);

await step("P01", "별명으로 들어가 내 고추밭 만들기", async (check) => {
  const t0 = Date.now();
  await page.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await page.getByLabel("별명").waitFor({ timeout: 120_000 });
  await page.getByLabel("별명").fill(NICK);
  await page.getByLabel("숫자 4자리").fill(PIN);
  await page.getByRole("button", { name: "들어가기" }).click();
  await page.locator('nav[aria-label="주요 메뉴"]').waitFor({ timeout: 60_000 });
  await page.getByRole("link", { name: "내 밭 꾸미러 가기" }).click();
  await page.waitForTimeout(2000);
  await page.getByRole("button", { name: "다음: 밭 꾸미기" }).click();
  const panel = page.locator('section[aria-label="밭 꾸미기"]');
  await panel.getByLabel("밭 이름").fill(FARM);
  await panel.getByRole("button", { name: "밭 등록하기" }).click();
  await page.getByText("구역 저장").first().waitFor({ timeout: 30_000 });
  await page.locator("header select:not([disabled])").waitFor({ timeout: 30_000 }).catch(() => {});
  const options = await page.locator("header select option").allTextContents().catch(() => []);
  check("내 밭이 위쪽 밭 선택에 있음", options.some((o) => o.includes(FARM)), FARM, options.join(" | "));
  return `별명 ${NICK} · 첫 화면부터 ${Math.round((Date.now() - t0) / 1000)}초`;
});

await step("P02", "밭 위치 저장(5 km 예보 격자, 알림에 필요)", async (check) => {
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.getByRole("button", { name: "밭 정보 · 위치 · 토양" }).click(); await page.waitForTimeout(1000);
  const manual = page.locator("details", { hasText: "좌표 직접 입력" }).first();
  await manual.locator("summary").click();
  await manual.getByLabel("위도").fill(LAT);
  await manual.getByLabel("경도").fill(LON);
  await manual.getByRole("button", { name: "밭 위치 저장" }).click();
  await page.waitForTimeout(2500);
  const body = await page.locator("main").innerText();
  check("위치 저장 후 예보 격자 표시", /격자|예보/.test(body), "예보 격자 안내", body);
  check("비료 안내 카드", /비료/.test(body), "비료 카드", body);
});

await step("P03", "병 1 · 흰가루병: 문장 → 단서 확인 → 바로 '의심' → 기록·알림", async (check) => {
  await tab("Clue");
  await send(DISEASES.powdery.text);
  const picked = await confirmOnly(DISEASES.powdery.sign);
  await analyse();
  await snap("verdict", lastBot().getByText("규칙 판정 · 확진 아님"));
  const text = await lastBot().innerText();
  check("‘흰가루병 의심’", text.includes(DISEASES.powdery.verdict), DISEASES.powdery.verdict, text);
  check("확진 아님 표시", text.includes("확진 아님"), "규칙 판정 · 확진 아님", text);
  check("관리 방법", text.includes("이렇게 관리") || text.includes("관리 방법"), "관리 카드", text);
  check("등록 약제(추천 아님)", text.includes("등록 약제"), "등록 약제 줄", text);
  check("비슷한 병(같은 부위 잎의 흰 자국)", text.includes("어떻게 달라요?") && text.includes("흰무늬병"), "흰무늬병 등", text);
  await keep("기록하고 알림도 받기");
  check("기록·알림 저장", (await lastBot().innerText()).includes("기록하고 알림을 켰어요"), "기록하고 알림을 켰어요", await lastBot().innerText());
  return `단서 제안 ${picked.mode}: ${picked.names.join(", ")}`;
});

await step("P04", "병 2 · 바이러스병: 모자이크 → 묶음 판정 → 진딧물 등록 약제", async (check) => {
  await send(DISEASES.virus.text);
  const picked = await confirmOnly(DISEASES.virus.sign);
  await analyse();
  const bot = lastBot();
  const text = await bot.innerText();
  check("‘바이러스병 의심’(종류는 검사로)", text.includes(DISEASES.virus.verdict), DISEASES.virus.verdict, text);
  check("묶음에 든 병 표시", text.includes("모자이크병"), "포함: 누른모자이크병, 모자이크병…", text);
  check("매개충 원문", text.includes("바이러스를 옮기는 진딧물"), "바이러스를 옮기는 진딧물", text);
  // Click the summary itself: details nest (등록 약제 › 진딧물 등록 약제 › 원문 보기).
  const aphidSummary = bot.locator("summary", { hasText: "진딧물 등록 약제 보기" }).last();
  await aphidSummary.click();
  const aphids = aphidSummary.locator("xpath=..");
  await aphids.locator(":scope > p").filter({ hasText: /출처: 농약안전정보시스템|아직 조회해 둔/ }).first().waitFor({ timeout: 30_000 }).catch(() => {});
  const reg = await aphids.innerText().catch(() => "");
  await snap("aphids", bot.getByText("바이러스를 옮기는 진딧물"));
  check("진딧물 등록 약제 적재됨(U24)", reg.includes("출처: 농약안전정보시스템"), "등록 약제 표", reg);
  await keep("기록만 하기");
  return `단서 제안 ${picked.mode}: ${picked.names.join(", ")}`;
});

await step("P05", "병 3 · 시들음병: 포기 시듦 → 보류 → 하나 더 확인 → '의심' → 역병과 비교", async (check) => {
  await send(DISEASES.wilt.text);
  const picked = await confirmOnly(DISEASES.wilt.sign);
  await analyse();
  let text = await lastBot().innerText();
  check("처음에는 판정 보류", text.includes("병명 판정 보류"), "병명 판정 보류", text);
  await snap("narrow", lastBot().getByText("하나만 더 볼게요"));
  check("하나만 더 볼게요", text.includes("하나만 더 볼게요") && text.includes("아랫잎부터 시들어"), "아랫잎부터 시들어… 이런 모습도 보이나요?", text);
  await lastBot().getByRole("button", { name: "있어요", exact: true }).click();
  await lastBot().getByText(DISEASES.wilt.verdict).first().waitFor({ timeout: 60_000 }).catch(() => {});
  text = await lastBot().innerText();
  check("‘시들음병 의심’", text.includes(DISEASES.wilt.verdict), DISEASES.wilt.verdict, text);
  const alikeSummary = lastBot().locator("summary", { hasText: "어떻게 달라요?" }).last();
  await alikeSummary.click(); await page.waitForTimeout(600);
  const alike = alikeSummary.locator("xpath=..");
  await snap("alike", alikeSummary);
  const alikeText = await alike.innerText();
  check("역병이 비슷한 병 1순위", /역병/.test(alikeText.split("\n").slice(0, 4).join(" ")), "역병", alikeText);
  check("원문 ‘비슷하다’ 인용", alikeText.includes("비슷하지만") && alikeText.includes("역병과는 달리"), "원문 비슷·다른 점", alikeText);
  await keep("기록만 하기");
  return `단서 제안 ${picked.mode}: ${picked.names.join(", ")}`;
});

await step("P06", "Record·알림 설정 확인", async (check) => {
  await tab("Record");
  const record = await page.locator("main").innerText();
  for (const name of ["흰가루병 의심", "바이러스병 의심", "시들음병 의심"]) {
    check(`증상 기록: ${name}`, record.includes(name), name, record);
  }
  await tab("My Farm");
  check("가로 스크롤 없음", await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), "없음", "");
  return short(record, 300);
});

await browser.close();

// ---------- report ----------
const summary = { run: STAMP, base: BASE, nickname: NICK, waited_for_ai_limit: waitedForLimit, total: results.length,
  pass: results.filter((r) => r.status === "pass").length, fail: results.filter((r) => r.status === "fail").length };
writeFileSync(join(OUT, "report.json"), JSON.stringify({ summary, results }, null, 2));
writeFileSync(join(OUT, "network.jsonl"), network.map((n) => JSON.stringify(n)).join("\n"));
writeFileSync(join(OUT, "console.jsonl"), consoleLog.map((n) => JSON.stringify(n)).join("\n"));
const md = [
  `# 고추 병 3가지 시나리오 ${STAMP}`, "", `대상: ${BASE} · 별명 ${NICK}`, "",
  `결과: 통과 ${summary.pass} · 실패 ${summary.fail} / ${summary.total}${waitedForLimit ? ` · AI 분당 한도로 ${waitedForLimit}번 기다림` : ""}`, "",
  "| ID | 단계 | 결과 | 시간 | 실패 확인 | 캡처 |", "| --- | --- | --- | --- | --- | --- |",
  ...results.map((r) => `| ${r.id} | ${r.title} | ${r.status === "pass" ? "통과" : r.status === "fail" ? "**실패**" : "정보"} | ${(r.ms / 1000).toFixed(1)}s | ${[r.error, ...r.checks.filter((c) => !c.ok).map((c) => c.name)].filter(Boolean).join("; ").replace(/\|/g, "/")} | ${r.screenshot} |`),
  "", "## 실패 상세", "",
  ...results.filter((r) => r.status === "fail").flatMap((r) => [
    `### ${r.id} ${r.title}`, "",
    ...(r.error ? [`- 오류: ${r.error}`] : []),
    ...r.checks.filter((c) => !c.ok).map((c) => `- ${c.name}\n  - 기대: ${c.expected}\n  - 관측: ${c.observed}`),
    ...(r.network_errors.length ? [`- 실패한 요청: ${r.network_errors.join(", ")}`] : []),
    ...(r.console.length ? [`- 콘솔: ${r.console.slice(0, 5).join(" / ")}`] : []),
    `- 화면 주소: ${r.url}`, `- 캡처: ${r.screenshot}`, ""]),
  "## 단계 메모", "", ...results.filter((r) => r.notes).map((r) => `- ${r.id}: ${r.notes.replace(/\n/g, " ⏎ ")}`),
].join("\n");
writeFileSync(join(OUT, "report.md"), md);
console.log(`\n보고서: ${join(OUT, "report.md")}`);
process.exit(summary.fail ? 1 : 0);
