import { expect, type Page } from "@playwright/test";

export async function showManual(page: Page) {
  const button = page.getByRole("button", { name: "Thao tác thủ công", exact: true });
  await expect(button).toBeVisible();
  if (await button.getAttribute("aria-expanded") !== "true") await button.click();
}

export async function showReviewActions(page: Page) {
  const summary = page.locator('section[aria-labelledby="grade-review-title"] summary').filter({ hasText: /^Thao tác khác$/ });
  await expect(summary).toBeVisible();
  if (!await summary.evaluate(element => element.parentElement?.hasAttribute("open"))) await summary.click();
}

export async function editQuestions(page: Page) {
  const tab = page.getByRole("tab", { name: "Chỉnh từng câu", exact: true });
  if (await tab.getAttribute("aria-selected") !== "true") await tab.click();
  await expect(page.getByRole("textbox", { name: "Đề câu 1" })).toBeVisible();
}

export async function openSharedDraftTabs(first: Page, second: Page, examId: string) {
  await first.goto(`/?exam=${examId}`);
  await first.getByRole("button", { name: "Hiện", exact: true }).click();
  await editQuestions(first);
  await expect(first.getByText("Đã tự lưu", { exact: true })).toBeVisible();
  await second.goto(`/?exam=${examId}`);
  await second.getByRole("button", { name: "Hiện", exact: true }).click();
  await expect(second.getByRole("tab", { name: "Chỉnh từng câu" })).toHaveAttribute("aria-selected", "true");
  await expect(second.getByRole("textbox", { name: "Đề câu 1" })).toBeEnabled();
}
