import { test, expect } from "@playwright/test";

test("밭·기록·상태가 새로고침 후에도 유지된다", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page.getByLabel("밭 이름").fill(`합성밭-${Date.now()}`);
  await page.getByLabel("정식일").fill("2026-04-01");
  await page.getByRole("button", { name: "밭 등록하기" }).click();
  await expect(page.getByLabel("기록할 밭")).not.toHaveValue("");
  await page.getByLabel("기록 내용").fill("합성 관수 작업");
  await page.getByRole("button", { name: "기록 저장하기" }).click();
  await expect(page.locator(".record-note")).toHaveText("합성 관수 작업");
  await page.getByRole("button", { name: "했어요", exact: true }).click();
  await expect(page.locator(".records strong")).toHaveText("했어요");
  const farmId = await page.getByLabel("기록할 밭").inputValue();
  await page.reload();
  await page.getByLabel("기록할 밭").selectOption(farmId);
  await expect(page.locator(".records strong")).toHaveText("했어요");
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  expect(errors).toEqual([]);
});

test("연결 실패를 알리고 다시 불러온다", async ({ page }) => {
  await page.route("**/farms", (route) => route.abort());
  await page.goto("/");
  await expect(page.locator(".journal").getByRole("alert")).toBeVisible();
  await page.unroute("**/farms");
  await page.getByRole("button", { name: "다시 불러오기" }).click();
  // A successful retry should remove the previous error.
  await expect(page.locator(".journal").getByRole("alert")).not.toBeVisible();
});
