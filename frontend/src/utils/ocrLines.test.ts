import { expect, it } from "vitest";
import type { OCRLine } from "../types/web";
import { matchesLineFilter } from "./ocrLines";

const line: OCRLine = {
  id: "one",
  hunyuan: "x",
  svtr: "x",
  confidence: 0.79,
  svtrStatus: "succeeded",
  classification: "text",
  verification: "agreement",
  readingOrder: 1,
};
it("separates missing confidence from SVTR scores below 80%", () => {
  expect(matchesLineFilter(line, "low")).toBe(true);
  expect(matchesLineFilter({ ...line, confidence: 0.8 }, "low")).toBe(false);
  expect(matchesLineFilter({ ...line, confidence: null }, "low")).toBe(false);
  expect(matchesLineFilter({ ...line, confidence: null }, "missing")).toBe(
    true,
  );
  expect(matchesLineFilter(line, "missing")).toBe(false);
});
it("shows uncertain construct states for review and keeps the all filter inclusive", () => {
  expect(matchesLineFilter(line, "review")).toBe(false);
  expect(
    matchesLineFilter({ ...line, verification: "reviewed" }, "review"),
  ).toBe(false);
  expect(
    matchesLineFilter({ ...line, verification: "unverified" }, "review"),
  ).toBe(true);
  expect(matchesLineFilter(line, "all")).toBe(true);
});
