import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import MarkdownPreview from "./MarkdownPreview";

describe("MarkdownPreview", () => {
  it("renders Vietnamese and math without executing raw HTML or unsafe links", () => {
    const html = renderToStaticMarkup(
      <MarkdownPreview
        markdown={
          "Tiếng Việt $x=2$.\n\n<script>alert(1)</script>\n\n[bấm](javascript:alert(1))\n\n![tracking](https://example.test/tracking.png)"
        }
      />,
    );
    expect(html).toContain("Tiếng Việt");
    expect(html).toContain("katex");
    expect(html).not.toContain("<script");
    expect(html).not.toContain("javascript:");
    expect(html).not.toContain("<img");
  });
  it("keeps malformed math readable", () => {
    expect(
      renderToStaticMarkup(
        <MarkdownPreview markdown={"Công thức $\\notACommand{x}$"} />,
      ),
    ).toContain("Công thức");
  });
});
