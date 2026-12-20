import type { GeneratedRubric, GeneratedRubricQuestion, RubricIssue } from "../types/web";

const SCALE = 10_000;
const ID_PATTERN = /^[A-Za-z0-9._-]{1,80}$/;

export function parseScoreUnits(value: number): { units: number; okPrecision: boolean } | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  const text = String(value);
  const match = text.match(/^(-?\d+)(?:\.(\d+))?$/);
  if (match) {
    const frac = match[2] ?? "";
    const okPrecision = frac.length <= 4;
    return { units: Math.round(value * SCALE), okPrecision };
  }
  // Scientific notation: any non-zero value smaller than 1e-4 exceeds 4 fraction digits.
  const okPrecision = value === 0 || (Math.abs(value) >= 0.0001 && Number.isInteger(Math.round(value * SCALE)));
  return { units: Math.round(value * SCALE), okPrecision };
}

export function formatScore(units: number): string {
  return String(Number((units / SCALE).toFixed(4)));
}

export function questionTotalUnits(question: GeneratedRubricQuestion): number {
  return question.criteria.reduce((sum, criterion) => {
    const parsed = parseScoreUnits(criterion.maxScore);
    return sum + (parsed ? parsed.units : 0);
  }, 0);
}

export function questionDeltaUnits(question: GeneratedRubricQuestion): number | null {
  const target = parseScoreUnits(question.maxScore);
  if (!target) return null;
  let sum = 0;
  for (const criterion of question.criteria) {
    const parsed = parseScoreUnits(criterion.maxScore);
    if (!parsed) return null;
    sum += parsed.units;
  }
  return sum - target.units;
}

export function nextCriterionId(question: GeneratedRubricQuestion): string {
  const existing = new Set(question.criteria.map((c) => c.id));
  let index = question.criteria.length + 1;
  while (existing.has(`${question.id}-c${index}`)) index += 1;
  return `${question.id}-c${index}`;
}

export function draftIssues(draft: GeneratedRubric, examMaxScore: number): RubricIssue[] {
  const issues: RubricIssue[] = [];
  if (!draft.questions.length) {
    return [{ code: "NO_QUESTIONS", questionId: null, criterionId: null, detail: "Chưa có câu hỏi nào." }];
  }
  const examMax = parseScoreUnits(examMaxScore);
  if (!examMax || !examMax.okPrecision || examMax.units <= 0) {
    return [{ code: "SCORE_PRECISION", questionId: null, criterionId: null, detail: "Thang điểm kỳ thi không hợp lệ." }];
  }

  let totalUnits = 0;
  let totalValid = true;
  const seenQuestionIds = new Set<string>();
  const seenNumbers = new Set<number>();

  for (const question of draft.questions) {
    if (!ID_PATTERN.test(question.id) || seenQuestionIds.has(question.id) || !Number.isInteger(question.number) || question.number < 1 || seenNumbers.has(question.number)) {
      issues.push({
        code: "INVALID_QUESTION",
        questionId: question.id,
        criterionId: null,
        detail: `ID hoặc số thứ tự câu hỏi '${question.id}' không hợp lệ hoặc bị trùng.`,
      });
      totalValid = false;
    } else {
      seenQuestionIds.add(question.id);
      seenNumbers.add(question.number);
    }

    if (!question.prompt.trim() || question.prompt.length > 4000) {
      issues.push({
        code: "EMPTY_PROMPT",
        questionId: question.id,
        criterionId: null,
        detail: `Câu ${question.number}: đề bài trống hoặc vượt 4000 ký tự.`,
      });
    }
    if (question.answer.length > 4000) {
      issues.push({
        code: "ANSWER_TOO_LONG",
        questionId: question.id,
        criterionId: null,
        detail: `Câu ${question.number}: đáp án vượt quá 4000 ký tự.`,
      });
    }

    const qMax = parseScoreUnits(question.maxScore);
    if (!qMax || !qMax.okPrecision || qMax.units <= 0 || qMax.units > examMax.units) {
      issues.push({
        code: qMax && qMax.units <= 0 ? "SCORE_NOT_POSITIVE" : "SCORE_PRECISION",
        questionId: question.id,
        criterionId: null,
        detail: `Câu ${question.number}: điểm tối đa không hợp lệ.`,
      });
      totalValid = false;
    } else {
      totalUnits += qMax.units;
    }

    if (!question.criteria.length) {
      issues.push({
        code: "NO_CRITERIA",
        questionId: question.id,
        criterionId: null,
        detail: `Câu ${question.number}: cần ít nhất 1 tiêu chí.`,
      });
      continue;
    }

    const seenCriteria = new Set<string>();
    let criterionSumUnits = 0;
    let criterionSumOk = true;
    for (const criterion of question.criteria) {
      if (!ID_PATTERN.test(criterion.id) || seenCriteria.has(criterion.id)) {
        issues.push({
          code: "DUPLICATE_CRITERION_ID",
          questionId: question.id,
          criterionId: criterion.id,
          detail: `Câu ${question.number}: mã tiêu chí '${criterion.id || "(trống)"}' không hợp lệ hoặc bị trùng.`,
        });
      } else {
        seenCriteria.add(criterion.id);
      }

      if (!criterion.description.trim() || criterion.description.length > 4000) {
        issues.push({
          code: "EMPTY_DESCRIPTION",
          questionId: question.id,
          criterionId: criterion.id,
          detail: `Câu ${question.number} [${criterion.id}]: mô tả tiêu chí không được trống hoặc quá 4000 ký tự.`,
        });
      }

      const cScore = parseScoreUnits(criterion.maxScore);
      if (!cScore) {
        criterionSumOk = false;
        issues.push({
          code: "SCORE_PRECISION",
          questionId: question.id,
          criterionId: criterion.id,
          detail: `Câu ${question.number} [${criterion.id}]: điểm tiêu chí không phải số hợp lệ.`,
        });
      } else {
        criterionSumUnits += cScore.units;
        if (cScore.units <= 0 || cScore.units > examMax.units) {
          issues.push({
            code: "SCORE_NOT_POSITIVE",
            questionId: question.id,
            criterionId: criterion.id,
            detail: `Câu ${question.number} [${criterion.id}]: điểm tiêu chí phải > 0 và ≤ ${formatScore(examMax.units)}.`,
          });
        } else if (!cScore.okPrecision) {
          issues.push({
            code: "SCORE_PRECISION",
            questionId: question.id,
            criterionId: criterion.id,
            detail: `Câu ${question.number} [${criterion.id}]: điểm chỉ được tối đa 4 chữ số thập phân.`,
          });
        }
      }
    }

    if (criterionSumOk && qMax && criterionSumUnits !== qMax.units) {
      issues.push({
        code: "CRITERIA_SUM_MISMATCH",
        questionId: question.id,
        criterionId: null,
        detail: `Câu ${question.number}: tổng điểm tiêu chí (${formatScore(criterionSumUnits)}) khác điểm câu (${formatScore(qMax.units)}).`,
      });
    }
  }

  if (totalValid && totalUnits !== examMax.units) {
    issues.push({
      code: "QUESTIONS_SUM_MISMATCH",
      questionId: null,
      criterionId: null,
      detail: `Tổng điểm các câu (${formatScore(totalUnits)}) khác thang điểm kỳ thi (${formatScore(examMax.units)}).`,
    });
  }
  return issues;
}

export function parseDraftJson(raw: string): { draft: GeneratedRubric | null; error: string } {
  try {
    const value = JSON.parse(raw) as unknown;
    if (!value || typeof value !== "object" || Array.isArray(value)) {
      return { draft: null, error: "JSON phải là một đối tượng chứa danh sách questions." };
    }
    const questions = (value as { questions?: unknown }).questions;
    if (!Array.isArray(questions) || !questions.length) {
      return { draft: null, error: "Trường questions phải là danh sách không rỗng." };
    }
    const normalized: GeneratedRubricQuestion[] = [];
    for (const item of questions) {
      if (!item || typeof item !== "object" || Array.isArray(item)) {
        return { draft: null, error: "Mỗi phần tử trong questions phải là một đối tượng hợp lệ." };
      }
      const q = item as Record<string, unknown>;
      if (
        typeof q.id !== "string" ||
        typeof q.number !== "number" ||
        typeof q.prompt !== "string" ||
        typeof q.maxScore !== "number" ||
        (q.answer !== undefined && typeof q.answer !== "string") ||
        !Array.isArray(q.criteria)
      ) {
        return { draft: null, error: "Thiếu hoặc sai kiểu id/number/prompt/maxScore/criteria trong câu hỏi." };
      }
      const criteria = [];
      for (const crit of q.criteria) {
        if (!crit || typeof crit !== "object" || Array.isArray(crit)) {
          return { draft: null, error: "Mỗi tiêu chí phải là một đối tượng hợp lệ." };
        }
        const c = crit as Record<string, unknown>;
        if (typeof c.id !== "string" || typeof c.description !== "string" || typeof c.maxScore !== "number") {
          return { draft: null, error: "Mỗi tiêu chí cần id, description (chuỗi) và maxScore (số)." };
        }
        criteria.push({ id: c.id, description: c.description, maxScore: c.maxScore });
      }
      normalized.push({
        id: q.id,
        number: q.number,
        prompt: q.prompt,
        maxScore: q.maxScore,
        answer: typeof q.answer === "string" ? q.answer : "",
        criteria,
      });
    }
    return { draft: { questions: normalized }, error: "" };
  } catch {
    return { draft: null, error: "JSON không hợp lệ. Hãy sửa lỗi cú pháp trước khi áp dụng." };
  }
}

export function toUploadJson(draft: GeneratedRubric): string {
  return JSON.stringify(draft, null, 2);
}
