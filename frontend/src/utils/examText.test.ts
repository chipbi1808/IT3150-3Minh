import { describe, expect, it } from 'vitest';
import { splitExamText } from './examText';

describe('splitExamText', () => {
  it('splits numbered questions and matches answers without inventing missing scores', () => {
    const result = splitExamText('Câu 1: Giải x = 2\nCâu 2 (3 điểm): Tính y', 'Câu 1: x = 2\nCâu 2: y = 4');
    expect(result.questions).toEqual([
      { id: 'q1', number: 1, prompt: 'Giải x = 2', maxScore: 0, answer: 'x = 2' },
      { id: 'q2', number: 2, prompt: 'Tính y', maxScore: 3, answer: 'y = 4' },
    ]);
    expect(result.issues).toContain('Câu 1 chưa có điểm.');
  });

  it('keeps ambiguous text for review instead of dropping it', () => {
    const result = splitExamText('Hướng dẫn chung\nCâu 1: Tính x\nCâu 1: Tính y', 'Câu 3: Đáp án khác');
    expect(result.questions).toHaveLength(0);
    expect(result.issues.some(issue => issue.includes('trùng'))).toBe(true);
  });
});
