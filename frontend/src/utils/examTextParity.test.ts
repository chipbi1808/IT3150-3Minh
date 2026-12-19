import { describe, expect, it } from "vitest";
import { splitExamText } from "./examText";

describe("splitExamText backend parity", () => {
  it("parses Câu, Bài, and Question headings without separator and with paren/bracket scores", () => {
    const exam = [
      "Câu 1 (1.5 điểm) Trình bày ý chính",
      "Bài 2 [2,5 đ] Chứng minh hệ quả",
      "Question 3 (3 pts) Explain recursion",
      "Question 4 [1 point]: Compare arrays and lists",
      "Câu 5 (2 diem). Tóm tắt nội dung",
    ].join("\n");
    const answer = [
      "Câu 1: Đáp án 1",
      "Bài 2 Đáp án 2",
      "Question 3) Answer 3",
      "Question 4: Answer 4",
      "Câu 5. Đáp án 5",
    ].join("\n");

    const result = splitExamText(exam, answer);
    expect(result.issues).toEqual([]);
    expect(result.questions.map((q) => ({ number: q.number, maxScore: q.maxScore, prompt: q.prompt, answer: q.answer }))).toEqual([
      { number: 1, maxScore: 1.5, prompt: "Trình bày ý chính", answer: "Đáp án 1" },
      { number: 2, maxScore: 2.5, prompt: "Chứng minh hệ quả", answer: "Đáp án 2" },
      { number: 3, maxScore: 3, prompt: "Explain recursion", answer: "Answer 3" },
      { number: 4, maxScore: 1, prompt: "Compare arrays and lists", answer: "Answer 4" },
      { number: 5, maxScore: 2, prompt: "Tóm tắt nội dung", answer: "Đáp án 5" },
    ]);
  });

  it("reports missing score, zero score, text outside questions, duplicates, and unmatched answers", () => {
    const missingScore = splitExamText("Câu 1 (1.5) Không có đơn vị", "");
    expect(missingScore.issues).toContain("Câu 1 chưa có điểm.");

    const zeroScore = splitExamText("Câu 1 (0 điểm): Sai điểm", "");
    expect(zeroScore.issues).toContain("Câu 1 chưa có điểm.");

    const outside = splitExamText("Tiêu đề đề thi\nCâu 1 (1 điểm) Nội dung", "Đáp án chung\nCâu 1: A\nCâu 2: B");
    expect(outside.issues).toContain("Có nội dung trước câu đầu tiên; hãy kiểm tra nội dung gốc.");
    expect(outside.issues).toContain("Có đáp án chưa gắn với câu; hãy kiểm tra nội dung gốc.");
    expect(outside.issues).toContain("Có đáp án không khớp số câu trong đề; hãy kiểm tra nội dung gốc.");

    const duplicate = splitExamText("Câu 1 (1 điểm) A\nCâu 1 (1 điểm) B", "");
    expect(duplicate.questions).toEqual([]);
    expect(duplicate.issues).toContain("Có số câu trùng; hãy kiểm tra lại văn bản trước khi tách.");
  });
});
