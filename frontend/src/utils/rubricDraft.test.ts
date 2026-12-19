import { describe, expect, it } from "vitest";
import { draftIssues, nextCriterionId, parseDraftJson, questionDeltaUnits, toUploadJson } from "./rubricDraft";
import type { GeneratedRubric } from "../types/web";

const VALID_DRAFT: GeneratedRubric = {
  questions: [
    {
      id: "q1",
      number: 1,
      prompt: "Giải phương trình.",
      maxScore: 10,
      answer: "$x=2$",
      criteria: [
        { id: "c1", description: "Đặt điều kiện đúng.", maxScore: 3 },
        { id: "c2", description: "Giải đúng nghiệm.", maxScore: 7 },
      ],
    },
  ],
};

describe("rubricDraft helpers", () => {
  it("accepts a balanced draft and serializes clean upload JSON", () => {
    expect(draftIssues(VALID_DRAFT, 10)).toEqual([]);
    expect(questionDeltaUnits(VALID_DRAFT.questions[0])).toBe(0);
    expect(JSON.parse(toUploadJson(VALID_DRAFT))).toEqual(VALID_DRAFT);
  });

  it("detects criteria sum mismatch, precision drift, duplicate IDs, and empty criteria", () => {
    const mismatch: GeneratedRubric = {
      questions: [{ ...VALID_DRAFT.questions[0], criteria: [{ id: "c1", description: "Ý 1", maxScore: 4 }] }],
    };
    expect(draftIssues(mismatch, 10).map((i) => i.code)).toContain("CRITERIA_SUM_MISMATCH");

    const precision: GeneratedRubric = {
      questions: [{
        ...VALID_DRAFT.questions[0],
        criteria: [
          { id: "c1", description: "Ý 1", maxScore: 0.30000000000000004 },
          { id: "c2", description: "Ý 2", maxScore: 9.7 },
        ],
      }],
    };
    expect(draftIssues(precision, 10).map((i) => i.code)).toContain("SCORE_PRECISION");

    const duplicate: GeneratedRubric = {
      questions: [{
        ...VALID_DRAFT.questions[0],
        criteria: [
          { id: "c1", description: "Ý 1", maxScore: 5 },
          { id: "c1", description: "Ý 2", maxScore: 5 },
        ],
      }],
    };
    expect(draftIssues(duplicate, 10).map((i) => i.code)).toContain("DUPLICATE_CRITERION_ID");

    const emptyCriteria: GeneratedRubric = {
      questions: [{ ...VALID_DRAFT.questions[0], criteria: [] }],
    };
    expect(draftIssues(emptyCriteria, 10).map((i) => i.code)).toContain("NO_CRITERIA");
  });

  it("generates unique criterion IDs and rejects malformed JSON safely", () => {
    expect(nextCriterionId(VALID_DRAFT.questions[0])).toBe("q1-c3");
    expect(parseDraftJson('{"questions":[null]}').draft).toBeNull();
    expect(parseDraftJson("{bad").error).toContain("JSON không hợp lệ");
    expect(parseDraftJson(JSON.stringify(VALID_DRAFT)).draft).toEqual(VALID_DRAFT);
  });
});
