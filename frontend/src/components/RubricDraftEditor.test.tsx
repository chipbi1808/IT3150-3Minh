import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import RubricDraftEditor from "./RubricDraftEditor";
import type { GeneratedRubric } from "../types/web";

const twoQuestionDraft: GeneratedRubric = {
  questions: [
    {
      id: "q1",
      number: 1,
      prompt: "Câu 1",
      maxScore: 5,
      answer: "Đáp án 1",
      criteria: [{ id: "q1-c1", description: "Ý 1", maxScore: 5 }],
    },
    {
      id: "q2",
      number: 2,
      prompt: "Câu 2",
      maxScore: 5,
      answer: "Đáp án 2",
      criteria: [{ id: "q2-c1", description: "Ý 2", maxScore: 5 }],
    },
  ],
};

describe("RubricDraftEditor", () => {
  it("renders a delete button for each question when multiple questions exist", () => {
    const markup = renderToStaticMarkup(
      <RubricDraftEditor
        draft={twoQuestionDraft}
        examMaxScore={10}
        backendIssues={[]}
        disabled={false}
        onChange={vi.fn()}
      />,
    );

    expect(markup).toContain('aria-label="Xóa câu 1"');
    expect(markup).toContain('aria-label="Xóa câu 2"');
    expect(markup).not.toContain('aria-label="Xóa câu 1" disabled=""');
  });

  it("disables question deletion when only one question remains", () => {
    const markup = renderToStaticMarkup(
      <RubricDraftEditor
        draft={{ questions: [{ ...twoQuestionDraft.questions[0], maxScore: 10, criteria: [{ id: "q1-c1", description: "Ý 1", maxScore: 10 }] }] }}
        examMaxScore={10}
        backendIssues={[]}
        disabled={false}
        onChange={vi.fn()}
      />,
    );

    expect(markup).toContain('aria-label="Xóa câu 1"');
    expect(markup).toContain('disabled=""');
  });
});
