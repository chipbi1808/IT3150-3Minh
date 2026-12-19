import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import RestorationReviewPanel from "./RestorationReviewPanel";

describe("RestorationReviewPanel", () => {
  it("shows each LLM note and keeps untrusted OCR text escaped", () => {
    const markup = renderToStaticMarkup(
      <RestorationReviewPanel
        pageNumbers={[1, 2]}
        onOpenPage={vi.fn()}
        items={[{ page: 2, text: "<img src=x onerror=alert(1)>", reason: "Cần xem lại chữ viết tay" }]}
      />,
    );

    expect(markup).toContain("Đoạn cần đối chiếu với ảnh (1)");
    expect(markup).toContain("Cần xem lại chữ viết tay");
    expect(markup).toContain("Xem trang 2");
    expect(markup).not.toContain("<img src=x");
    expect(markup).toContain("&lt;img src=x");
  });

  it("disables page navigation when a legacy note points to a missing page", () => {
    const markup = renderToStaticMarkup(
      <RestorationReviewPanel
        pageNumbers={[1]}
        onOpenPage={vi.fn()}
        items={[{ page: 9, text: "Chữ không đọc rõ", reason: "Trang không tồn tại trong bài" }]}
      />,
    );

    expect(markup).toContain("Không tìm thấy trang 9");
    expect(markup).toContain('disabled=""');
  });

  it("explains when there are no review notes", () => {
    const markup = renderToStaticMarkup(
      <RestorationReviewPanel items={[]} pageNumbers={[1]} onOpenPage={vi.fn()} />,
    );

    expect(markup).toContain("LLM không đánh dấu đoạn cần xem lại");
  });

  it("renders all notes when warnings are empty", () => {
    const markup = renderToStaticMarkup(
      <RestorationReviewPanel
        pageNumbers={[1, 2, 3]}
        onOpenPage={vi.fn()}
        items={Array.from({ length: 6 }, (_, index) => ({
          page: index % 3 + 1,
          text: `đoạn ${index + 1}`,
          reason: `lý do ${index + 1}`,
        }))}
      />,
    );

    expect(markup).toContain("Đoạn cần đối chiếu với ảnh (6)");
    expect(markup.match(/Xem trang \d/g)).toHaveLength(6);
  });
});
