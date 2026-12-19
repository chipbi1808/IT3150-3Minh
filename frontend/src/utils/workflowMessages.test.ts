import { describe, expect, test } from "vitest";
import {
  BUSINESS_STATUS_LABELS,
  describeGradingWorkflowState,
  describeWorkflowError,
  groupPreparationIssuesByQuestion,
} from "./workflowMessages";

describe("workflowMessages", () => {
  test("translates error codes into actionable Vietnamese and retains technical code", () => {
    const res = describeWorkflowError("GRADING_INPUT_STALE");
    expect(res.summary).toContain("Lượt chấm");
    expect(res.summary).toContain("Gán câu");
    expect(res.action).toBeTruthy();
    expect(res.technicalDetails).toBe("GRADING_INPUT_STALE");
  });

  test("distinguishes approved-but-grading-failed from approval failure", () => {
    const res = describeGradingWorkflowState("approved_grading_failed", "LLM_NOT_CONFIGURED");
    expect(res.summary).toContain("Bản đã duyệt");
    expect(res.summary).toContain("Gán câu");
    expect(res.summary).toContain("Lượt chấm gặp lỗi");
    expect(res.action).toBeTruthy();
    expect(res.technicalDetails).toBe("LLM_NOT_CONFIGURED");
  });

  test("uses consistent business terminology in status labels", () => {
    expect(BUSINESS_STATUS_LABELS.OCR_APPROVED).toBe("Bản đã duyệt");
    expect(BUSINESS_STATUS_LABELS.OCR_NEEDS_REVIEW).toBe("Chờ Bản đã duyệt");
  });

  test("groups preparation issues by question number", () => {
    const grouped = groupPreparationIssuesByQuestion([
      { code: "MISSING_SCORE", questionNumber: 5, detail: "Câu 5 thiếu điểm" },
      { code: "EMPTY_PROMPT", questionNumber: 5, detail: "Câu 5 thiếu đề" },
      { code: "SCORE_SUM_MISMATCH", questionNumber: null, detail: "Tổng điểm chưa khớp" },
    ]);
    expect(grouped).toEqual([
      { scope: "Câu 5", items: ["Câu 5 thiếu điểm", "Câu 5 thiếu đề"] },
      { scope: "Cấu trúc chung", items: ["Tổng điểm chưa khớp"] },
    ]);
  });
});
