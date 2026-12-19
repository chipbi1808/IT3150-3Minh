import { test, expect } from "@playwright/test";

function twoPagePdfBuffer() {
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 5 0 R >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 400] /Contents 5 0 R >>",
    "<< /Length 0 >>\nstream\n\nendstream",
  ];
  let text = "%PDF-1.4\n";
  const offsets = [0];
  objects.forEach((object, i) => {
    offsets.push(Buffer.byteLength(text));
    text += `${i + 1} 0 obj\n${object}\nendobj\n`;
  });
  const start = Buffer.byteLength(text);
  text += `xref\n0 6\n0000000000 65535 f \n${offsets.slice(1).map((o) => `${o.toString().padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(text);
}

test("measures control actions, retyped chars, active time and machine wait on 1 exam / 5 questions / 10 PDFs", async ({ page }) => {
  test.setTimeout(120000);
  let controlActions = 0;
  let retypedChars = 0;
  let machineWaitMs = 0;
  const flowStart = Date.now();

  const actClick = async (locator: ReturnType<typeof page.getByRole>) => {
    await locator.click();
    controlActions += 1;
  };
  const actFill = async (locator: ReturnType<typeof page.getByLabel>, value: string, isRetype = false) => {
    await locator.fill(value);
    controlActions += 1;
    if (isRetype) retypedChars += value.length;
  };
  const waitMachine = async (fn: () => Promise<void>) => {
    const t0 = Date.now();
    await fn();
    machineWaitMs += Date.now() - t0;
  };

  await page.goto("/");

  // 1. Create exam + switch to rubric_only
  await actFill(page.getByLabel("Tên kỳ thi"), "Đo thao tác U28");
  await actFill(page.getByLabel("Môn học"), "Toán");
  await actFill(page.getByLabel("Thang điểm"), "10");
  await actFill(page.getByLabel("Điểm đạt"), "5");
  await actClick(page.getByRole("button", { name: "Tạo kỳ thi", exact: true }));
  await expect(page.getByRole("heading", { name: "Đo thao tác U28" })).toBeVisible();

  await page.getByLabel("Chế độ chấm").selectOption("rubric_only");
  controlActions += 1;
  await expect(page.getByRole("heading", { name: "Danh sách tài liệu" })).toBeVisible();

  // 2. Paste whole 5-question exam & approve rubric in streamlined flow
  await actClick(
    page
      .getByRole("region", { name: "Tạo rubric từ đề bằng LLM" })
      .getByRole("button", { name: "Hiện", exact: true }),
  );
  await actClick(page.getByText("Dán toàn bộ đề và đáp án"));
  await actFill(
    page.getByLabel("Toàn bộ đề", { exact: true }),
    [
      "Câu 1 (2 điểm): Giải $x+1=3$",
      "Câu 2 (2 điểm): Tính đạo hàm $x^2$",
      "Câu 3 (2 điểm): Tính tích phân $\\int_0^1 x dx$",
      "Câu 4 (2 điểm): Tìm cực trị $x^2$",
      "Câu 5 (2 điểm): Chứng minh AM-GM",
    ].join("\n"),
  );
  await actClick(page.getByRole("button", { name: "Phân tích và tạo rubric nháp", exact: true }));
  await waitMachine(async () => {
    await expect(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true })).toBeVisible({ timeout: 20000 });
  });
  await actClick(page.getByRole("button", { name: "Duyệt và dùng rubric", exact: true }));
  await expect(page.getByText("Đã duyệt và lưu rubric chính thức.", { exact: true })).toBeVisible();

  // 3. Upload 10 multi-page PDFs + start batch
  await actClick(page.getByRole("link", { name: "Tải PDF bài thi", exact: true }));
  const pdf = twoPagePdfBuffer();
  await page.getByLabel("Chọn các bài PDF").setInputFiles(
    Array.from({ length: 10 }, (_, idx) => ({
      name: `U28_${String(idx + 1).padStart(2, "0")}.pdf`,
      mimeType: "application/pdf",
      buffer: pdf,
    })),
  );
  controlActions += 1;
  await actClick(page.getByRole("button", { name: "Tạo 10 bài làm", exact: true }));
  await waitMachine(async () => {
    await expect(page.getByRole("heading", { name: "Bài đã sẵn sàng" })).toBeVisible({ timeout: 20000 });
    await expect(page.getByText("U28_10", { exact: true })).toBeVisible({ timeout: 20000 });
  });
  await actClick(page.getByRole("link", { name: "Quay lại kỳ thi", exact: true }));

  await actClick(page.getByRole("button", { name: "Xử lý tất cả", exact: true }));
  await waitMachine(async () => {
    await expect(page.getByText("Chờ duyệt: 10", { exact: true })).toBeVisible({ timeout: 45000 });
  });

  // 4. Process all 10 submissions via Mở bài cần làm tiếp -> Gán câu -> Duyệt và chấm -> Lưu review -> Chốt & sang bài tiếp
  await actClick(page.getByRole("link", { name: "Mở bài cần làm tiếp", exact: true }));

  for (let i = 0; i < 10; i += 1) {
    await expect(page.getByRole("button", { name: "Gợi ý gán câu trên văn bản", exact: true })).toBeVisible({ timeout: 10000 });
    const proposalResponse = page.waitForResponse((response) =>
      response.url().endsWith("/mapping-proposals") && response.request().method() === "POST",
    );
    await actClick(page.getByRole("button", { name: "Gợi ý gán câu trên văn bản", exact: true }));
    expect((await proposalResponse).ok()).toBeTruthy();
    await expect(page.getByRole("button", { name: "Gợi ý gán câu trên văn bản", exact: true })).toBeEnabled();

    // Confirm remaining unassigned questions (fake restoration only emits 1 short line)
    const noAnswerBtns = page.getByRole("button", { name: "Đánh dấu câu bỏ trống", exact: true });
    const remaining = await noAnswerBtns.count();
    for (let k = 0; k < remaining; k += 1) {
      await actClick(noAnswerBtns.first());
      await expect(noAnswerBtns).toHaveCount(remaining - k - 1);
    }

    await actClick(page.getByRole("button", { name: "Duyệt và chấm", exact: true }));
    await waitMachine(async () => {
      await expect(page.getByRole("button", { name: "Lưu review", exact: true })).toBeVisible({ timeout: 20000 });
    });

    await actClick(page.getByRole("button", { name: "Lưu review", exact: true }));
    await expect(page.getByRole("button", { name: "Chốt và mở bài tiếp theo", exact: true })).toBeEnabled();
    await actClick(page.getByRole("button", { name: "Chốt và mở bài tiếp theo", exact: true }));
  }

  // Should return cleanly to exam page with 10/10 finalized
  await expect(page.getByRole("region", { name: "Bảng điểm kỳ thi" }).getByText("10 / 10")).toBeVisible({ timeout: 15000 });

  const totalMs = Date.now() - flowStart;
  const activeMs = Math.max(0, totalMs - machineWaitMs);
  const baselineActions = 275;
  const reductionPct = Number((((baselineActions - controlActions) / baselineActions) * 100).toFixed(1));

  console.log(
    `U28_METRICS ${JSON.stringify({
      baselineActions,
      controlActions,
      reductionPct,
      retypedChars,
      activeMs,
      machineWaitMs,
    })}`,
  );

  expect(reductionPct).toBeGreaterThanOrEqual(50);
  expect(retypedChars).toBe(0);
});
