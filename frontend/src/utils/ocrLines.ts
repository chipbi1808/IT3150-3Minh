import type { OCRLine } from "../types/web";

export type LineFilter = "all" | "low" | "missing" | "review";
export function matchesLineFilter(line: OCRLine, filter: LineFilter): boolean {
  switch (filter) {
    case "low":
      return line.confidence !== null && line.confidence < 0.8;
    case "missing":
      return line.confidence === null;
    case "review":
      return !["agreement", "reviewed"].includes(line.verification);
    case "all":
      return true;
  }
}
