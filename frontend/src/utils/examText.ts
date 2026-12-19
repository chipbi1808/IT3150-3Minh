import type { GenerationQuestion } from "../types/web";

interface Section { number: number; score: number | null; text: string }

function sections(source: string) {
  const text = source.replace(/\r\n?/g, "\n");
  const headings = [...text.matchAll(/^[ \t]*(?:Câu|Bài)[ \t]+(\d+)[ \t]*(?:\(([0-9]+(?:[.,][0-9]+)?)\s*điểm\))?[ \t]*[:.][ \t]*/gim)];
  const prefix = text.slice(0, headings[0]?.index ?? text.length).trim();
  const values: Section[] = headings.map((heading, index) => ({
    number: Number(heading[1]),
    score: heading[2] ? Number(heading[2].replace(",", ".")) : null,
    text: text.slice(heading.index! + heading[0].length, headings[index + 1]?.index ?? text.length).trim(),
  }));
  return { prefix, values };
}

export function splitExamText(examText: string, answerText: string): { questions: GenerationQuestion[]; issues: string[] } {
  const exam = sections(examText);
  const answer = sections(answerText);
  const issues: string[] = [];
  if (!exam.values.length) return { questions: [], issues: ["Chưa tìm thấy câu theo mẫu ‘Câu 1: …’. Hãy nhập từng câu hoặc chỉnh lại đề."] };
  if (new Set(exam.values.map((item) => item.number)).size !== exam.values.length ||
      new Set(answer.values.map((item) => item.number)).size !== answer.values.length) {
    return { questions: [], issues: ["Có số câu trùng; hãy kiểm tra lại văn bản trước khi tách."] };
  }
  if (exam.prefix) issues.push("Có nội dung trước câu đầu tiên; hãy kiểm tra nội dung gốc.");
  if (answer.prefix) issues.push("Có đáp án chưa gắn với câu; hãy kiểm tra nội dung gốc.");
  if (answer.values.some((item) => !exam.values.some((question) => question.number === item.number))) {
    issues.push("Có đáp án không khớp số câu trong đề; hãy kiểm tra nội dung gốc.");
  }
  const questions = exam.values.map((item): GenerationQuestion => {
    if (!item.score) issues.push(`Câu ${item.number} chưa có điểm.`);
    if (!item.text) issues.push(`Câu ${item.number} chưa có nội dung.`);
    if (item.text.length > 4000) issues.push(`Câu ${item.number} vượt giới hạn 4.000 ký tự.`);
    const matchingAnswer = answer.values.find((candidate) => candidate.number === item.number)?.text ?? "";
    if (matchingAnswer.length > 4000) issues.push(`Đáp án câu ${item.number} vượt giới hạn 4.000 ký tự.`);
    return { id: `q${item.number}`, number: item.number, prompt: item.text, maxScore: item.score ?? 0, answer: matchingAnswer };
  });
  return { questions, issues };
}
