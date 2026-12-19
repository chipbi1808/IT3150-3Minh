import type { GenerationQuestion } from "../types/web";

interface Section { number: number; score: number | null; text: string }

const HEADING_RE = /^[ \t]*(?:câu|bài|question)[ \t]+(\d+)[ \t]*(?:\(([^)\n]*)\)|\[([^\]\n]*)\])?[ \t]*[.:)]?[ \t]*(.*)$/gimu;
const SCORE_RE = /(\d+(?:[.,]\d+)?)\s*(?:điểm|diem|đ|points?|pts?)(?![\p{L}\p{N}_])/iu;

function parseScore(meta: string): number | null {
  if (!meta) return null;
  const match = SCORE_RE.exec(meta);
  if (!match) return null;
  const value = Number(match[1].replace(",", "."));
  return Number.isFinite(value) && value > 0 ? value : null;
}

function sections(source: string) {
  const text = source.replace(/\r\n?/g, "\n");
  const headings = [...text.matchAll(HEADING_RE)];
  const prefix = text.slice(0, headings[0]?.index ?? text.length).trim();
  const values: Section[] = headings.map((heading, index) => {
    const meta = (heading[2] ?? heading[3] ?? "").trim();
    const firstLineBody = (heading[4] ?? "").trim();
    const rest = text.slice(heading.index! + heading[0].length, headings[index + 1]?.index ?? text.length).trim();
    const body = [firstLineBody, rest].filter(Boolean).join("\n").trim();
    return {
      number: Number(heading[1]),
      score: parseScore(meta) ?? parseScore(firstLineBody),
      text: body,
    };
  });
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
