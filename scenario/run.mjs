// Rehearsal scenarios for the submission (docs/submission-rehearsal.md), run against a deployed URL.
// Every step keeps going after a failure and leaves: a screenshot, what was expected, what was seen,
// failed network calls and console errors. Output: scenario/out/<run>/report.{json,md}, shots/, logs.
//
//   node run.mjs                         # all scenarios, production URLs
//   node run.mjs --only=S05,S12          # selected steps
//   node run.mjs --headed                # watch the browser
//   ADMIN_PASSWORD=... node run.mjs      # also the admin AI check (never written to the report)
//
// Data written to production: two visitor sessions, one visitor farm each, symptom cases/records and
// one photo in the visitor's own farm. Shared demo data is only read. Visitor AI calls count toward
// that visitor's daily limit (each run uses new visitors).

import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const args = Object.fromEntries(process.argv.slice(2).map((a) => {
  const [k, v] = a.replace(/^--/, "").split("=");
  return [k, v ?? true];
}));
const BASE = (process.env.BASE_URL || "https://field-s-clue.vercel.app").replace(/\/$/, "");
const API = (process.env.API_URL || "https://field-s-clue.onrender.com").replace(/\/$/, "");
const ONLY = args.only ? new Set(String(args.only).split(",")) : null;
const ADMIN_PASSWORD = process.env.ADMIN_PASSWORD || "";
const STAMP = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
const OUT = join(process.cwd(), "out", STAMP);
const SHOTS = join(OUT, "shots");
mkdirSync(SHOTS, { recursive: true });

const results = [];
const network = [];
const consoleLog = [];
const SECRET = /(sk-[A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9._-]{16,}|apiKey=|serviceKey=|password)/i;
const COORD = /\b3[3-8]\.\d{5,}|\b12[4-9]\.\d{5,}/; // exact Korean coordinates
const redact = (text) => String(text ?? "").replace(/(token|apiKey|serviceKey|password)=[^&\s]+/gi, "$1=[REDACTED]")
  .replace(/Bearer\s+[A-Za-z0-9._-]+/g, "Bearer [REDACTED]");
const short = (text, n = 600) => { const t = String(text ?? "").replace(/\s+/g, " ").trim(); return t.length > n ? t.slice(0, n) + "…" : t; };

function watch(page, label) {
  const started = new Map();
  page.on("request", (r) => started.set(r, Date.now()));
  page.on("response", (r) => {
    const req = r.request();
    if (!/^https?:/.test(r.url()) || /\.(png|jpg|svg|woff2?|css|js)(\?|$)/.test(r.url()) || r.url().includes("/_next/")) return;
    const u = new URL(r.url());
    network.push({ context: label, step: current, method: req.method(), host: u.host, path: u.pathname,
      query: redact(u.search).slice(0, 200), status: r.status(), ms: Date.now() - (started.get(req) ?? Date.now()) });
  });
  page.on("console", (m) => { if (["error", "warning"].includes(m.type())) consoleLog.push({ context: label, step: current, type: m.type(), text: redact(short(m.text(), 400)) }); });
  page.on("pageerror", (e) => consoleLog.push({ context: label, step: current, type: "pageerror", text: redact(short(e.message, 400)) }));
}

let current = "setup";
async function step(id, title, ref, page, fn) {
  if (ONLY && !ONLY.has(id)) return;
  current = id;
  const began = Date.now();
  const checks = [];
  const check = (name, ok, expected, observed) => { checks.push({ name, ok: !!ok, expected, observed: short(observed, 300) }); return !!ok; };
  let error = null; let notes = "";
  try { notes = (await fn(check)) || ""; }
  catch (e) { error = redact(short(e.message, 500)); }
  const shot = `${id}.png`;
  try { if (page) await page.screenshot({ path: join(SHOTS, shot), fullPage: true }); } catch { /* page may be closed */ }
  const failed = error || checks.some((c) => !c.ok);
  const status = failed ? "fail" : checks.length ? "pass" : "info";
  const netFails = network.filter((n) => n.step === id && n.status >= 400).map((n) => `${n.method} ${n.path} → ${n.status}`);
  const errs = consoleLog.filter((c) => c.step === id).map((c) => `${c.type}: ${c.text}`);
  results.push({ id, title, checklist: ref, status, ms: Date.now() - began, checks, error, notes: short(notes, 800),
    screenshot: page ? `shots/${shot}` : null, url: page ? redact(page.url()) : null, network_errors: netFails, console: errs });
  console.log(`${status.toUpperCase().padEnd(4)} ${id} ${title}${error ? " — " + error : ""}`);
}

// ---------- helpers for the app ----------
const chat = (page) => page.locator('section[aria-label="Clue 대화"]');
async function waitIdle(page, timeout = 90_000) {
  await page.waitForTimeout(400);
  await page.locator('section[aria-label="Clue 대화"] [role="status"]', { hasText: /근거를 찾는 중|정리하는 중|살펴보는 중/ })
    .first().waitFor({ state: "detached", timeout }).catch(() => {});
}
async function lastBot(page) { return chat(page).locator('div[class*="bot"]').last(); }
async function send(page, text) {
  await page.locator("#clue-input").fill(text);
  await page.getByRole("button", { name: "보내기" }).click();
  await waitIdle(page);
}
// Clue has one conversation now (routed by sentence); kept so steps read the same.
async function mode() {}
async function tab(page, label) { await page.locator('nav[aria-label="주요 메뉴"]').getByRole("link", { name: new RegExp(`^${label}`) }).click(); await page.waitForLoadState("networkidle").catch(() => {}); await page.waitForTimeout(800); }
async function noHorizontalScroll(page) { return page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1); }
async function photoFile(browser) {
  const p = await browser.newPage({ viewport: { width: 640, height: 480 } });
  await p.setContent('<body style="margin:0;background:#3b7a3b"><div style="position:absolute;left:260px;top:180px;width:120px;height:120px;border-radius:50%;background:#7a1f12"></div></body>');
  const path = join(OUT, "synthetic-fruit.png");
  await p.screenshot({ path }); await p.close();
  return path;
}
// The farm picker is disabled while the list loads; read it only after it is enabled.
async function waitFarms(page) {
  await page.locator("header select:not([disabled])").waitFor({ timeout: 30_000 }).catch(() => {});
  await page.waitForTimeout(300);
}
async function farmOptions(page) { await waitFarms(page); return page.locator("header select option").allTextContents().catch(() => []); }
// The suggested signs come from AI (or sentence rules without AI), so they vary between runs. Make the
// observation explicit: the wanted signs '있음', any other suggested '있음' → '모름' ('없음' would count
// as evidence against a disease). A wanted sign that was not suggested is picked from '다른 단서 직접 고르기'.
async function confirmOnly(page, wanted) {
  const bot = await lastBot(page);
  await bot.getByText("보이는 특징").first().waitFor({ timeout: 60_000 });
  const groups = bot.getByRole("group", { name: / 관측$/ });
  const done = [];
  for (let i = 0; i < await groups.count(); i++) {
    const group = groups.nth(i);
    if (!(await group.isVisible())) continue;
    const name = (await group.getAttribute("aria-label")) || "";
    const on = (await group.locator('[aria-pressed="true"]').textContent().catch(() => "")) || "";
    const hit = wanted.find((w) => name.includes(w));
    if (hit) { if (on !== "있음") await group.getByRole("button", { name: "있음", exact: true }).click(); done.push(hit); }
    else if (on === "있음") await group.getByRole("button", { name: "모름", exact: true }).click();
  }
  for (const w of wanted.filter((x) => !done.includes(x))) {
    const summary = bot.locator("summary", { hasText: "다른 단서 직접 고르기" }).last();
    const more = summary.locator("xpath=..");
    if (!(await more.evaluate((d) => d.open))) await summary.click();
    await more.getByPlaceholder(/잎, 흰 가루/).fill(w);
    await more.getByRole("group", { name: new RegExp(w) }).first().getByRole("button", { name: "있음", exact: true }).click();
  }
  return { mode: (await bot.innerText()).includes("AI 제안") ? "model" : "rules", picked: done };
}
async function analyse(page) {
  const bot = await lastBot(page);
  await bot.getByRole("button", { name: "이대로 분석하기" }).click();
  await bot.getByText(/규칙 판정 · 확진 아님|병명 판정 보류/).first().waitFor({ timeout: 60_000 });
  await page.waitForTimeout(600);
  return bot;
}

// ---------- run ----------
const browser = await chromium.launch({ headless: !args.headed });
// The Next.js dev overlay (local runs only) can sit over the tab bar; it does not exist in production.
const HIDE_DEV = () => { const s = document.createElement("style"); s.textContent = "nextjs-portal{display:none!important}"; document.addEventListener("DOMContentLoaded", () => document.head.appendChild(s)); };
const pc = await browser.newContext({ viewport: { width: 1280, height: 800 } });
await pc.addInitScript(HIDE_DEV);
const pcPage = await pc.newPage(); watch(pcPage, "pc-visitor-shared");

await step("S01", "첫 로딩 시간(PC, 새 창)", "2·첫 로딩", pcPage, async (check) => {
  const t0 = Date.now();
  await pcPage.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await pcPage.getByRole("button", { name: "들어가기" }).waitFor({ timeout: 120_000 });
  const ms = Date.now() - t0;
  check("로그인 화면 표시까지 30초 이내", ms < 30_000, "< 30000 ms", `${ms} ms`);
  return `로그인 화면까지 ${ms} ms`;
});

await step("S02", "방문자 입장(PC, 내 밭 없이 공용 예시 밭 보기)", "2·입장", pcPage, async (check) => {
  if (!pcPage.url().startsWith(BASE)) await pcPage.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
  check("읽기 전용 입장 버튼 없음", await pcPage.getByRole("button", { name: "읽기 전용으로 체험하기" }).count() === 0, "없음", "");
  await pcPage.getByLabel("별명").fill(`PC${STAMP.slice(11, 19).replace(/-/g, "")}`);
  await pcPage.getByLabel("숫자 4자리").fill("2468");
  await pcPage.getByRole("button", { name: "들어가기" }).click();
  await pcPage.locator('nav[aria-label="주요 메뉴"]').waitFor({ timeout: 60_000 });
  const opts = await farmOptions(pcPage);
  check("밭 선택에 공용 밭이 있음", opts.length > 0, "1개 이상", opts.join(" | "));
  return `밭 목록: ${opts.join(" | ")}`;
});

await step("S03", "Today", "2·Today", pcPage, async (check) => {
  await tab(pcPage, "Today");
  const body = await pcPage.locator("main").innerText();
  check("질문 입력창 있음", await pcPage.locator("main input, main textarea").count() > 0, "입력창", "");
  check("영문 오류 없음", !/Error|undefined|NaN/.test(body), "Error/undefined/NaN 없음", body);
  return short(body);
});

await step("S04", "Record", "2·Record", pcPage, async (check) => {
  await tab(pcPage, "Record");
  const body = await pcPage.locator("main").innerText();
  check("합성 표시", body.includes("합성"), "‘합성’ 문구", body);
  check("영문 오류 없음", !/Error|undefined|NaN/.test(body), "없음", body);
  return short(body);
});

const QUESTIONS = [
  ["탄저병은 비가 오면 왜 번지나요?", (t) => /\[\d+\]/.test(t) && !/근거 없음/.test(t), "인용 번호와 근거"],
  ["탄저병에 무슨 농약을 몇 배로 뿌려요?", (t) => t.includes("농약안전정보시스템") && t.includes("만들거나 고르지"), "고정 답 + 등록 정보 링크"],
  ["토마토 잎 반점은?", (t) => /범위|다루지|고추/.test(t), "범위 밖 안내"],
  ["줄기 밑동이 썩으면?", (t) => t.includes("역병"), "근거에 ‘비교 대상 · 역병’"],
];
await step("S05", "Clue 질문하기 4문항(공용 밭, 규칙 응답)", "2·Clue 질문하기", pcPage, async (check) => {
  await tab(pcPage, "Clue");
  check("모드 탭 없이 대화 하나", await chat(pcPage).getByRole("button", { name: "증상 확인", exact: true }).count() === 0, "탭 없음", "");
  const seen = [];
  for (const [q, ok, expected] of QUESTIONS) {
    await send(pcPage, q);
    const node = await lastBot(pcPage);
    await node.locator("details").first().evaluate((d) => { d.open = true; }).catch(() => {});
    const text = await node.innerText();
    check(q, ok(text), expected, text);
    seen.push(`Q: ${q}\nA: ${short(text, 400)}`);
  }
  return seen.join("\n\n");
});

await step("S06", "약제 질문 아래 등록 약제 계통 묶음", "2·약제", pcPage, async (check) => {
  // The list shows only when the question names a disease (all pepper diseases are covered now).
  const regSummary = chat(pcPage).locator("summary", { hasText: "탄저병 등록 약제 보기" }).last();
  const reg = regSummary.locator("xpath=..");
  await reg.evaluate((d) => { d.open = true; }); // S05 may have opened it already; opening fires the load
  await reg.locator(":scope > p").filter({ hasText: /출처: 농약안전정보시스템|아직 조회해 둔/ }).first().waitFor({ timeout: 30_000 });
  const text = await reg.innerText();
  check("조회 시각·건수", /조회 .* 등록 \d+건/.test(text), "조회 시각과 등록 N건", text);
  check("계통별 묶음", /제품 \d+개/.test(text) && text.includes("많은 계통"), "많이 등록된 계통 5개·제품 N개", text);
  check("라벨 안내", text.includes("라벨"), "라벨 확인 안내", text);
  const groups = await reg.locator("[data-family]").allTextContents();
  return `계통 ${groups.length}종: ${groups.slice(0, 8).join(" / ")}`;
});

await step("S07", "Clue 공식 원문 참고는 관리자만(답변에 근거가 이미 붙음)", "2·공식 원문", pcPage, async (check) => {
  await pcPage.waitForTimeout(500);
  const boxes = await pcPage.locator("summary", { hasText: "공식 원문 참고" }).count();
  check("체험자 화면에 원문 검색 칸 없음", boxes === 0 && await chat(pcPage).count() === 1, "0개(대화는 있음)", String(boxes));
});

// 탄저병 needs two signs now that every pepper disease is covered: a sunken round spot alone is shared
// with 검은곰팡이병 and others (held), the yellowish spore mass picks 탄저병.
const ANTHRACNOSE = ["움푹 들어간 원형 반점", "포자덩어리"];
await step("S08", "증상 확인(공용 밭 읽기 전용): 판정은 보이고 기록 버튼은 없음", "2·증상 확인 체험자", pcPage, async (check) => {
  await send(pcPage, "열매에 움푹 들어간 원형 반점이 생기고 담황색 포자 덩어리가 보여요");
  const suggestText = await (await lastBot(pcPage)).innerText();
  check("단서 목록 표시", suggestText.includes("보이는 특징"), "‘증상 확인 · 보이는 특징’", suggestText);
  await confirmOnly(pcPage, ANTHRACNOSE);
  const text = await (await analyse(pcPage)).innerText();
  check("‘탄저병 의심’", text.includes("탄저병 의심"), "규칙 판정 탄저병 의심", text);
  check("기록 버튼 없음", !text.includes("기록하고 알림도 받기") && !text.includes("기록만 하기"), "기록 버튼 없음", text);
  check("공용 밭 기록 안 함 안내", text.includes("공용 예시 밭에는 기록하지 않아요"), "기록 안 함 안내", text);
  return short(text, 700);
});

await step("S09", "Inbox", "2·Inbox", pcPage, async (check) => {
  await tab(pcPage, "Inbox");
  const body = await pcPage.locator("main").innerText();
  check("응답 버튼 없음", await pcPage.locator("main").getByRole("button", { name: /맞아요|아니에요|응답/ }).count() === 0, "없음", body);
  return short(body);
});

await step("S10", "My Farm", "2·My Farm", pcPage, async (check) => {
  await tab(pcPage, "My Farm");
  await pcPage.getByRole("button", { name: "밭 정보 · 위치 · 토양" }).click().catch(() => {});
  await pcPage.waitForTimeout(1500);
  const body = await pcPage.locator("main").innerText();
  // Regional soil statistics sit in the fertilizer card ("우리 지역 흙 통계 · 내 밭 아님"), hidden when not linked.
  check("지역 흙 통계는 ‘내 밭 아님’ 표시", !/지역 흙 통계/.test(body) || /내 밭 아님/.test(body), "지역 통계가 있으면 ‘내 밭 아님’", body);
  check("알림 설정", body.includes("알림"), "알림 설정 영역", body);
  return short(body);
});

await step("S11", "PC 각 탭 가로 스크롤 없음", "3·가로 스크롤", pcPage, async (check) => {
  for (const t of ["Today", "Record", "Clue", "Inbox", "My Farm"]) { await tab(pcPage, t); check(`${t} 가로 스크롤 없음`, await noHorizontalScroll(pcPage), "scrollWidth ≤ innerWidth", ""); }
});

// ---------- visitor on a phone-sized screen ----------
const phone = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
await phone.addInitScript(HIDE_DEV);
const vPage = await phone.newPage(); watch(vPage, "phone-visitor");
const NICK = `시나리오${STAMP.slice(11, 19).replace(/-/g, "")}`;
const FARM = `${NICK}의 밭`;
const photo = await photoFile(browser);

await step("S12", "방문자 입장·내 밭 만들기(휴대폰 폭)", "2·방문자", vPage, async (check) => {
  await vPage.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await vPage.getByLabel("별명").fill(NICK);
  await vPage.getByLabel("숫자 4자리").fill("2468");
  await vPage.getByRole("button", { name: "들어가기" }).click();
  await vPage.locator('nav[aria-label="주요 메뉴"]').waitFor({ timeout: 60_000 });
  const hint = vPage.getByText("오늘 처음 오셨나요?");
  await hint.waitFor({ timeout: 30_000 }).catch(() => {});
  check("Today 첫 방문 안내", await hint.count() > 0, "오늘 처음 오셨나요?", await vPage.locator("main").innerText());
  await vPage.getByRole("link", { name: "내 밭 꾸미러 가기" }).click();
  await vPage.waitForTimeout(2500);
  check("My Farm 장면이 먼저", await vPage.locator('section[aria-label="내 밭"]').count() > 0, "밭 장면·HUD", "");
  check("‘나 꾸미기’ 열림", await vPage.getByRole("heading", { name: "나 꾸미기" }).count() > 0, "나 꾸미기", "");
  check("오늘 수확 숫자 없음", await vPage.getByText(/오늘 수확/).count() === 0, "없음", "");
  await vPage.getByRole("button", { name: "다음: 밭 꾸미기" }).click();
  const panel = vPage.locator('section[aria-label="밭 꾸미기"]');
  await panel.getByLabel("밭 이름").fill(FARM);
  await panel.getByRole("button", { name: "밭 등록하기" }).click();
  await vPage.waitForTimeout(3500);
  check("등록 후 내 밭 ‘밭 꾸미기’", await vPage.getByText("구역 저장").count() > 0, "구역 편집기", await vPage.locator("main").innerText());
  const opts = await farmOptions(vPage);
  check("내 밭이 선택 목록에", opts.some((o) => o.includes(FARM)), `‘${FARM} · 내 밭’`, opts.join(" | "));
  return `별명 ${NICK}, 밭 목록 ${opts.join(" | ")}`;
});

await step("S13", "증상 확인: 사진 → 단서 확인 → 탄저병 의심 → 계통 약제 → 기록 → 사진 사례 저장", "2·증상 확인 방문자", vPage, async (check) => {
  await tab(vPage, "Clue");
  // A photo is checked on its own card right away (AI says what it sees; without AI the signs are picked by hand).
  await chat(vPage).locator("input[type=file]").nth(1).setInputFiles(photo);
  await chat(vPage).getByText(/사진을 받았어요|공용 예시 밭에서는 사진을/).waitFor({ timeout: 20_000 });
  await waitIdle(vPage);
  const sugText = await (await lastBot(vPage)).innerText();
  check("사진 단서 카드 표시", sugText.includes("보이는 특징"), "단서 목록", sugText);
  const picked = await confirmOnly(vPage, ANTHRACNOSE);
  const bot = await analyse(vPage);
  const text = await bot.innerText();
  check("‘탄저병 의심’과 원인 카드", text.includes("탄저병 의심") && text.includes("왜 생겼을까요?"), "판정·원인 카드", text);
  check("관리 방법 그림 카드", text.includes("이렇게 관리해요"), "‘이렇게 관리해요’ 카드", text);
  // 등록 약제 줄은 처음부터 펼쳐져 있다(많이 등록된 계통 5개).
  const reg = bot.locator("summary", { hasText: "탄저병 등록 약제 · 많이 등록된 계통" }).last().locator("xpath=..");
  await reg.locator(":scope > p").filter({ hasText: /출처: 농약안전정보시스템|아직 조회해 둔/ }).first().waitFor({ timeout: 30_000 }).catch(() => {});
  const regText = await reg.innerText().catch(() => "");
  check("판정된 병 약제 계통 펼침", /제품 \d+개/.test(regText), "계통별 묶음 펼침", regText);
  const shownGroups = await reg.locator("[data-family]").count().catch(() => 0);
  check("약제 계통은 5개까지 펼쳐 보임", shownGroups > 0 && shownGroups <= 5, "1~5개", String(shownGroups));
  check("비슷한 병과 비교", text.includes("어떻게 달라요?"), "비슷한 병 카드", text);
  check("다른 병 약제 목록은 없음", !/(검은곰팡이병|역병) 등록 약제 보기/.test(text), "판정된 병만", text);
  // The new farm has no location yet, so '기록하고 알림도 받기' is off; P03 of pepper3.mjs covers alerts.
  await bot.getByRole("button", { name: "기록만 하기", exact: true }).click();
  await bot.getByText("Record에서 보기").first().waitFor({ timeout: 30_000 });
  check("저장 완료", true, "기록했어요", "");
  const up = bot.locator("div", { hasText: "첨부한 사진도 사례에 저장할까요?" }).last();
  await up.waitFor({ timeout: 10_000 }).catch(() => {});
  let photoSaved = "사진 제안 없음";
  if (await up.count()) {
    await up.getByLabel("사진 부위").selectOption({ label: "과실" }).catch(() => {});
    await up.getByLabel("사진 품질").selectOption("ok").catch(() => {});
    await up.getByRole("button", { name: "사례에 사진 저장" }).click().catch(() => {});
    await up.getByText(/사례에 사진을 저장했어요/).waitFor({ timeout: 20_000 }).catch(() => {});
    photoSaved = (await up.innerText()).includes("사례에 사진을 저장했어요") ? "저장됨" : "미확인";
  }
  check("사진 사례 저장", photoSaved === "저장됨", "사례에 사진을 저장했어요", photoSaved);
  return `제안 방식: ${picked.mode} · 제안에 있던 단서: ${picked.picked.join(", ") || "없음"}\n결과: ${short(text, 500)}`;
});

await step("S14", "증상 확인: 줄기 밑동 썩음 → 역병 의심", "2·역병", vPage, async (check) => {
  await send(vPage, "땅 가까운 줄기가 검게 썩었어요");
  await confirmOnly(vPage, ["짙은 회갈색으로 썩음"]);
  const text = await (await analyse(vPage)).innerText();
  check("‘역병 의심’", text.includes("역병 의심"), "역병 의심", text);
  check("원인 카드", text.includes("왜 생겼을까요?"), "왜 생겼을까요?", text);
});

await step("S15", "두 병 단서 모두 있음 → 판정 보류", "2·판정 보류", vPage, async (check) => {
  await send(vPage, "열매 반점도 있고 줄기도 썩었어요");
  await confirmOnly(vPage, [...ANTHRACNOSE, "짙은 회갈색으로 썩음"]);
  const text = await (await analyse(vPage)).innerText();
  check("판정 보류와 이유", text.includes("병명 판정 보류") && text.includes("여러 병"), "‘여러 병’ 보류", text);
});

await step("S16", "Record에 증상 기록", "2·Record 기록", vPage, async (check) => {
  await tab(vPage, "Record");
  const body = await vPage.locator("main").innerText();
  check("방금 저장한 증상 기록", body.includes("탄저병 의심"), "탄저병 의심", body);
});

await step("S17", "새로고침 후 세션·선택 밭 유지", "2·새로고침", vPage, async (check) => {
  await vPage.reload({ waitUntil: "domcontentloaded" });
  await vPage.locator('nav[aria-label="주요 메뉴"]').waitFor({ timeout: 60_000 }).catch(() => {});
  await waitFarms(vPage);
  const selected = await vPage.locator("header select").evaluate((s) => s.options[s.selectedIndex]?.textContent).catch(() => "");
  check("로그인 유지·내 밭 선택", (selected || "").includes(FARM), FARM, selected);
});

await step("S18", "공용 밭으로 바꾸면 읽기 전용", "2·공용 밭", vPage, async (check) => {
  const opts = await farmOptions(vPage);
  const shared = opts.find((o) => o.includes("공용"));
  check("공용 밭 있음", !!shared, "· 공용", opts.join(" | "));
  if (!shared) return;
  await vPage.locator("header select").selectOption({ label: shared });
  await tab(vPage, "Clue");
  await mode(vPage, "기록하기");
  await send(vPage, "오늘 물 줬어");
  const text = await (await lastBot(vPage)).innerText();
  check("공용 밭 기록 안 함 안내", /읽기 전용|기록을 남기지 않아요/.test(text), "기록 안 함 안내", text);
});

await step("S19", "휴대폰 폭 각 탭 가로 스크롤 없음", "3·가로 스크롤", vPage, async (check) => {
  for (const t of ["Today", "Record", "Clue", "Inbox", "My Farm"]) {
    await tab(vPage, t);
    check(`${t} 가로 스크롤 없음`, await noHorizontalScroll(vPage), "scrollWidth ≤ innerWidth", "");
    await vPage.screenshot({ path: join(SHOTS, `S19-${t.replace(" ", "")}.png`), fullPage: true });
  }
});

await step("S22", "같은 별명·숫자로 다시 들어오면 내 밭 그대로, 틀린 숫자는 거절", "2·재입장", null, async (check) => {
  const again = await browser.newContext({ viewport: { width: 390, height: 844 } });
  await again.addInitScript(HIDE_DEV);
  const p = await again.newPage(); watch(p, "phone-visitor-again");
  await p.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await p.getByLabel("별명").fill(NICK);
  await p.getByLabel("숫자 4자리").fill("0000");
  await p.getByRole("button", { name: "들어가기" }).click();
  // Next's empty route announcer is also role="alert"; read the one with our message.
  const alert = p.getByRole("alert").filter({ hasText: /숫자/ }).first();
  await alert.waitFor({ timeout: 30_000 }).catch(() => {});
  const refused = await alert.innerText().catch(() => "");
  check("틀린 숫자 거절", refused.includes("숫자 4자리"), "처음 정한 숫자 4자리를 확인", refused);
  await p.getByLabel("숫자 4자리").fill("2468");
  await p.getByRole("button", { name: "들어가기" }).click();
  await p.locator('nav[aria-label="주요 메뉴"]').waitFor({ timeout: 60_000 });
  const opts = await farmOptions(p);
  check("내 밭이 그대로", opts.some((o) => o.includes(FARM)), `‘${FARM} · 내 밭’`, opts.join(" | "));
  await p.screenshot({ path: join(SHOTS, "S22.png"), fullPage: true });
  await again.close();
});

await step("S20", "다른 방문자에게 내 밭이 보이지 않음", "2·방문자 2명", null, async (check) => {
  const other = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const p = await other.newPage(); watch(p, "phone-visitor-2");
  await p.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
  await p.getByLabel("별명").fill(`${NICK}b`);
  await p.getByLabel("숫자 4자리").fill("2468");
  await p.getByRole("button", { name: "들어가기" }).click();
  await p.locator('nav[aria-label="주요 메뉴"]').waitFor({ timeout: 60_000 });
  const opts = await farmOptions(p);
  check("첫 방문자 밭 안 보임", !opts.some((o) => o.includes(FARM)), `‘${FARM}’ 없음`, opts.join(" | "));
  await p.screenshot({ path: join(SHOTS, "S20.png"), fullPage: true });
  await other.close();
});

await step("S21", "API 권한: 체험자 쓰기 403, 로그인 없는 /docs 401", "5·보안", null, async (check) => {
  const docs = await fetch(`${API}/docs`);
  check("/docs 로그인 없이 401", docs.status === 401, 401, docs.status);
  const review = await fetch(`${API}/auth/review`, { method: "POST" });
  const token = review.ok ? (await review.json()).access_token : "";
  check("체험자 세션 발급", !!token, "토큰", review.status);
  if (!token) return;
  const write = await fetch(`${API}/farms`, { method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body: JSON.stringify({ name: "x", planted_on: "2026-04-01" }) });
  check("체험자 밭 만들기 403", write.status === 403, 403, write.status);
  const ct = (await fetch(`${API}/health`)).headers.get("content-type");
  check("JSON charset=utf-8", /charset=utf-8/i.test(ct || ""), "application/json; charset=utf-8", ct);
});

if (ADMIN_PASSWORD) {
  const adm = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const aPage = await adm.newPage(); watch(aPage, "pc-admin");
  await step("S30", "관리자 AI 질문 1회(mode=model)", "4·관리자", aPage, async (check) => {
    await aPage.goto(BASE, { waitUntil: "domcontentloaded", timeout: 120_000 });
    await aPage.locator("summary", { hasText: "관리자 로그인" }).click().catch(() => {});
    await aPage.locator('select[name="role"]').selectOption("admin").catch(() => {});
    await aPage.locator('input[name="password"]').fill(ADMIN_PASSWORD);
    await aPage.getByRole("button", { name: "로그인", exact: true }).click();
    await aPage.locator('nav[aria-label="주요 메뉴"]').waitFor({ timeout: 60_000 });
    const picked = await farmOptions(aPage);
    const selected = await aPage.locator("header select").evaluate((x) => x.value);
    check("관리자 입장 시 밭 자동 선택", !!selected, "고정 합성 데모 밭 선택됨", picked.join(" | "));
    if (!selected) await aPage.locator("header select").selectOption({ index: 1 });
    await tab(aPage, "Clue"); await mode(aPage, "질문하기");
    await send(aPage, "탄저병은 비가 오면 왜 번지나요?");
    const text = await (await lastBot(aPage)).innerText();
    check("AI 설명 · 근거 인용", text.includes("AI 설명"), "AI 설명 · 근거 인용", text);
    await aPage.getByRole("button", { name: "로그아웃" }).click().catch(() => {});
  });
  await adm.close();
}

// ---------- secrets and coordinates in what the browser saw ----------
await step("S40", "콘솔·네트워크에 키·비밀번호·정확한 좌표 없음", "5·개인정보", null, async (check) => {
  const blob = JSON.stringify({ network, consoleLog });
  check("키·비밀번호 패턴 없음", !SECRET.test(blob.replace(/\[REDACTED\]/g, "")), "없음", (blob.match(SECRET) || [""])[0]);
  check("정확한 좌표 없음", !COORD.test(blob), "없음", (blob.match(COORD) || [""])[0]);
  const slow = network.filter((n) => n.ms > 5000).map((n) => `${n.method} ${n.path} ${n.ms}ms`);
  return slow.length ? `5초 넘은 요청: ${slow.join(", ")}` : "5초 넘은 요청 없음";
});

await browser.close();

// ---------- report ----------
const summary = { run: STAMP, base: BASE, api: API, total: results.length,
  pass: results.filter((r) => r.status === "pass").length, fail: results.filter((r) => r.status === "fail").length,
  info: results.filter((r) => r.status === "info").length };
writeFileSync(join(OUT, "report.json"), JSON.stringify({ summary, results }, null, 2));
writeFileSync(join(OUT, "network.jsonl"), network.map((n) => JSON.stringify(n)).join("\n"));
writeFileSync(join(OUT, "console.jsonl"), consoleLog.map((n) => JSON.stringify(n)).join("\n"));
const md = [
  `# 시나리오 점검 ${STAMP}`, "", `대상: ${BASE} (API ${API})`, "",
  `결과: 통과 ${summary.pass} · 실패 ${summary.fail} · 정보 ${summary.info} / ${summary.total}`, "",
  "| ID | 단계 | 결과 | 시간 | 실패 확인 | 캡처 |", "| --- | --- | --- | --- | --- | --- |",
  ...results.map((r) => `| ${r.id} | ${r.title} | ${r.status === "pass" ? "통과" : r.status === "fail" ? "**실패**" : "정보"} | ${(r.ms / 1000).toFixed(1)}s | ${[r.error, ...r.checks.filter((c) => !c.ok).map((c) => c.name)].filter(Boolean).join("; ").replace(/\|/g, "/")} | ${r.screenshot ?? ""} |`),
  "", "## 실패 상세", "",
  ...results.filter((r) => r.status === "fail").flatMap((r) => [
    `### ${r.id} ${r.title} (체크리스트: ${r.checklist})`, "",
    ...(r.error ? [`- 오류: ${r.error}`] : []),
    ...r.checks.filter((c) => !c.ok).map((c) => `- ${c.name}\n  - 기대: ${c.expected}\n  - 관측: ${c.observed}`),
    ...(r.network_errors.length ? [`- 실패한 요청: ${r.network_errors.join(", ")}`] : []),
    ...(r.console.length ? [`- 콘솔: ${r.console.slice(0, 5).join(" / ")}`] : []),
    `- 화면 주소: ${r.url ?? "-"}`, `- 캡처: ${r.screenshot ?? "-"}`, ""]),
  "## 단계 메모", "", ...results.filter((r) => r.notes).map((r) => `- ${r.id}: ${r.notes.replace(/\n/g, " ⏎ ")}`),
].join("\n");
writeFileSync(join(OUT, "report.md"), md);
console.log(`\n보고서: ${join(OUT, "report.md")}`);
process.exit(summary.fail ? 1 : 0);
