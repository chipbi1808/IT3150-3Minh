import { Exam, Submission } from '../types/exam';

export const initialExams: Exam[] = [
  {
    id: 'exam-01',
    title: 'Giữa kỳ Cơ sở dữ liệu (IT3090)',
    subject: 'Cơ sở dữ liệu',
    createdAt: '2026-12-10',
    rubricVersion: 'v1.2',
    ragDocuments: ['Giao_trinh_CSDL_Chuong2.pdf', 'Slide_Tuan3_RangBuocToanVen.pdf'],
    questions: [
      {
        id: 'q1',
        number: 1,
        prompt: 'Phân biệt khóa chính (Primary Key) và khóa ngoại (Foreign Key) trong mô hình quan hệ.',
        maxScore: 4,
        rubricVersion: 'v1.2',
        criteria: [
          { id: 'c1', description: 'Nêu đúng định nghĩa và tính duy nhất, NOT NULL của Primary Key', maxScore: 2 },
          { id: 'c2', description: 'Nêu đúng vai trò tham chiếu toàn vẹn dữ liệu của Foreign Key', maxScore: 2 },
        ],
      },
    ],
  },
];

export const initialSubmissions: Submission[] = [
  {
    id: 'sub-2024001',
    studentId: '202416286',
    studentName: 'Nguyễn Văn An',
    examId: 'exam-01',
    gradedRubricVersion: 'v1.2',
    status: 'OCR_NEEDS_REVIEW',
    pages: [
      {
        pageNumber: 1,
        imageUrl: 'https://placehold.co/800x1100/f8fafc/334155?text=Trang+1+-+Bai+Lam+Nguyen+Van+An',
        ocrLines: [
          {
            id: 'l1',
            lineNumber: 1,
            text: 'Câu 1: Khóa chính (Primary Key) là thuộc tính xác định duy nhất mỗi bộ trong quan hệ.',
            correctedText: 'Câu 1: Khóa chính (Primary Key) là thuộc tính xác định duy nhất mỗi bộ trong quan hệ.',
            confidence: 0.96,
            bbox: [8, 12, 82, 5],
          },
          {
            id: 'l2',
            lineNumber: 2,
            text: 'Khóa chính không được phép nhận giá trị NULL và không trùng lặp.',
            correctedText: 'Khóa chính không được phép nhận giá trị NULL và không trùng lặp.',
            confidence: 0.91,
            bbox: [8, 19, 76, 5],
          },
          {
            id: 'l3',
            lineNumber: 3,
            text: 'Khóa ngoại (Foreign Key) dùng để liêm kết hai bảng và đảm bảo toàn vẹn tham chiếu.',
            correctedText: 'Khóa ngoại (Foreign Key) dùng để liêm kết hai bảng và đảm bảo toàn vẹn tham chiếu.',
            confidence: 0.62,
            bbox: [8, 26, 84, 5],
          },
        ],
      },
      {
        pageNumber: 2,
        imageUrl: 'https://placehold.co/800x1100/f1f5f9/334155?text=Trang+2+-+Vi+Du+Minh+Hoa',
        ocrLines: [
          {
            id: 'l4',
            lineNumber: 4,
            text: 'Ví dụ: Bảng SinhVien có MaSV là khóa chính, bảng DangKy có MaSV là khóa ngoại.',
            correctedText: 'Ví dụ: Bảng SinhVien có MaSV là khóa chính, bảng DangKy có MaSV là khóa ngoại.',
            confidence: 0.88,
            bbox: [8, 15, 80, 5],
          },
        ],
      },
    ],
    gradingResults: [
      {
        criterionId: 'c1',
        aiScore: 2.0,
        finalScore: 2.0,
        explanation: 'Thí sinh trình bày đầy đủ tính duy nhất và ràng buộc NOT NULL của khóa chính.',
        submissionQuote: 'Khóa chính không được phép nhận giá trị NULL và không trùng lặp.',
        ragCitation: 'Giao_trinh_CSDL_Chuong2.pdf - Mục 2.3 (Ràng buộc thực thể)',
      },
      {
        criterionId: 'c2',
        aiScore: 1.5,
        finalScore: 1.5,
        explanation: 'Đã nêu được ý liên kết bảng và toàn vẹn tham chiếu nhưng ví dụ chưa nêu hành động ON DELETE.',
        submissionQuote: 'Khóa ngoại dùng để liên kết hai bảng và đảm bảo toàn vẹn tham chiếu.',
        ragCitation: 'Slide_Tuan3_RangBuocToanVen.pdf - Trang 14',
      },
    ],
    auditLogs: [
      {
        id: 'log-1',
        timestamp: '14:00 12/12/2026',
        actor: 'Hệ thống OCR (SVTR)',
        action: 'Hoàn tất nhận dạng 2 trang',
        detail: 'Phát hiện 1 dòng có độ tin cậy thấp (< 0.75) ở Trang 1.',
      },
    ],
  },
  {
    id: 'sub-2024002',
    studentId: '202416299',
    studentName: 'Trần Thị Bình',
    examId: 'exam-01',
    gradedRubricVersion: 'v1.2',
    status: 'GRADED',
    pages: [
      {
        pageNumber: 1,
        imageUrl: 'https://placehold.co/800x1100/f8fafc/334155?text=Trang+1+-+Bai+Lam+Tran+Thi+Binh',
        ocrLines: [
          {
            id: 'b1',
            lineNumber: 1,
            text: 'Primary Key định danh duy nhất bản ghi, Foreign Key tham chiếu tới Primary Key bảng khác.',
            correctedText: 'Primary Key định danh duy nhất bản ghi, Foreign Key tham chiếu tới Primary Key bảng khác.',
            confidence: 0.94,
            bbox: [10, 14, 78, 6],
          },
        ],
      },
    ],
    gradingResults: [
      {
        criterionId: 'c1',
        aiScore: 2.0,
        finalScore: 2.0,
        explanation: 'Định nghĩa chính xác bản chất khóa chính.',
        submissionQuote: 'Primary Key định danh duy nhất bản ghi',
        ragCitation: 'Giao_trinh_CSDL_Chuong2.pdf - Mục 2.3',
      },
      {
        criterionId: 'c2',
        aiScore: 2.0,
        finalScore: 2.0,
        explanation: 'Nêu rõ cơ chế tham chiếu khóa ngoại.',
        submissionQuote: 'Foreign Key tham chiếu tới Primary Key bảng khác',
        ragCitation: 'Slide_Tuan3_RangBuocToanVen.pdf - Trang 14',
      },
    ],
    auditLogs: [
      {
        id: 'log-2',
        timestamp: '14:05 12/12/2026',
        actor: 'AI Grading (LLM + RAG)',
        action: 'Hoàn tất chấm tự động',
        detail: 'Tổng điểm đề xuất: 4.0/4.0 (Rubric v1.2).',
      },
    ],
  },
  {
    id: 'sub-2024003',
    studentId: '202416310',
    studentName: 'Lê Hoàng Cường',
    examId: 'exam-01',
    status: 'FAILED',
    errorMessage: 'Lỗi chất lượng ảnh: Độ mờ vượt ngưỡng cho phép (Blur Score < 0.2)',
    pages: [],
    gradingResults: [],
    auditLogs: [],
  },
];
