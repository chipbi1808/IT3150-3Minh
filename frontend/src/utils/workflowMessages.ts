export interface FormattedWorkflowMessage {
  summary: string;
  action?: string;
  technicalDetails?: string;
}

export const BUSINESS_STATUS_LABELS: Record<string, string> = {
  UPLOADED: "Đã tải bài",
  complete: "Hoàn tất",
  OCR_PROCESSING: "Đang nhận dạng",
  OCR_PARTIAL: "Nhận dạng chưa đủ trang",
  OCR_NEEDS_REVIEW: "Chờ Bản đã duyệt",
  OCR_APPROVED: "Bản đã duyệt",
  pending: "Chờ chạy",
  running: "Đang xử lý",
  succeeded: "Thành công",
  failed: "Lỗi xử lý",
  unknown_outcome: "Chưa rõ kết quả",
  blocked: "Đang bị chặn",
  interrupted: "Đã gián đoạn",
  partial: "Hoàn tất một phần",
  needs_review: "Cần giảng viên xem lại",
  noEvidence: "Không có dẫn chứng",
  completed: "Đã tìm dẫn chứng",
  noAnswer: "Đã xác nhận không có bài làm",
  not_started: "Chưa chạy",
  stale: "Đã cũ (cần chạy lại)",
  approved_grading_failed: "Đã duyệt nhưng Lượt chấm lỗi",
  approved_grading_unknown: "Đã duyệt nhưng Lượt chấm chưa rõ",
};

const CODE_CATALOG: Record<string, { summary: string; action: string }> = {
  QUEUE_FULL: {
    summary: "Hàng đợi xử lý hiện đang đầy.",
    action: "Đợi các lượt đang chạy hoàn tất hoặc bỏ bớt bài khỏi hàng đợi rồi thử lại.",
  },
  JOB_BUSY: {
    summary: "Đang có một tác vụ xử lý khác chạy trên máy chủ.",
    action: "Vui lòng đợi tác vụ hiện tại kết thúc trước khi bắt đầu thao tác mới.",
  },
  STALE_REVISION: {
    summary: "Dữ liệu đã thay đổi ở tab hoặc phiên làm việc khác.",
    action: "Tải lại trạng thái mới nhất của bài làm rồi thực hiện lại thao tác.",
  },
  STALE_RUBRIC_REVISION: {
    summary: "Rubric chính thức vừa được cập nhật lên phiên bản mới.",
    action: "Kiểm tra lại phần Gán câu theo rubric mới trước khi chạy Lượt chấm.",
  },
  GRADING_INPUT_STALE: {
    summary: "Bản đã duyệt, Gán câu hoặc rubric đã thay đổi so với Lượt chấm cũ.",
    action: "Cập nhật Gán câu và chạy Lượt chấm mới.",
  },
  KNOWLEDGE_SNAPSHOT_NOT_READY: {
    summary: "Tài liệu tham chiếu (Knowledge Base) chưa sẵn sàng cho chế độ có RAG.",
    action: "Mở trang kỳ thi để lập chỉ mục tài liệu tham chiếu hoặc đổi sang chế độ Không RAG.",
  },
  KNOWLEDGE_SNAPSHOT_STALE: {
    summary: "Tài liệu tham chiếu đã thay đổi sau lần lập chỉ mục gần nhất.",
    action: "Mở trang kỳ thi để lập chỉ mục lại Knowledge Base rồi tạo Lượt chấm mới.",
  },
  SOURCE_HASH_MISMATCH: {
    summary: "Nội dung văn bản không khớp với bản đã hiệu chỉnh vừa tạo.",
    action: "Kiểm tra lại văn bản hiện tại hoặc tải lại trang để đồng bộ bản mới nhất.",
  },
  SOURCE_NOT_READY: {
    summary: "Chưa có Bản đã duyệt hoặc bản hiệu chỉnh hợp lệ để Gán câu.",
    action: "Hoàn tất bước nhận dạng và hiệu chỉnh văn bản trước khi Gán câu.",
  },
  OCR_NOT_CONFIGURED: {
    summary: "Máy chủ chưa được cấu hình dịch vụ OCR.",
    action: "Kiểm tra biến môi trường dịch vụ OCR trên máy chủ trước khi chạy.",
  },
  CORRECTION_NOT_CONFIGURED: {
    summary: "Máy chủ chưa được cấu hình dịch vụ hiệu chỉnh văn bản.",
    action: "Kiểm tra cấu hình nhà cung cấp LLM hiệu chỉnh văn bản.",
  },
  LLM_NOT_CONFIGURED: {
    summary: "Máy chủ chưa được cấu hình mô hình LLM.",
    action: "Kiểm tra khóa API / cấu hình LLM rồi chọn Thử lại.",
  },
  GRADING_PROVIDER_UNKNOWN_OUTCOME: {
    summary: "Chưa nhận được kết quả chắc chắn cho Lượt chấm từ nhà cung cấp.",
    action: "Chỉ bấm Thử lại Lượt chấm khi bạn chủ động muốn gửi lại yêu cầu.",
  },
  UNKNOWN_OUTCOME: {
    summary: "Yêu cầu trước có thể đã được gửi nhưng chưa rõ kết quả.",
    action: "Chỉ bấm Thử lại khi bạn chủ động xác nhận để tránh gửi trùng yêu cầu có chi phí.",
  },
  WORKFLOW_DISABLED: {
    summary: "Tính năng xử lý tự động theo hàng đợi đang tắt theo cấu hình máy chủ.",
    action: "Bạn vẫn có thể thao tác từng bước thủ công hoặc bật lại WORKFLOW_AUTOMATION_ENABLED.",
  },
  FEATURE_DISABLED: {
    summary: "Tính năng này đang tạm tắt theo cấu hình kiểm soát của máy chủ.",
    action: "Dùng quy trình chuẩn hoặc bật cờ tính năng tương ứng khi sẵn sàng.",
  },
  PREPARATION_INPUT_EMPTY: {
    summary: "Chưa có nội dung đề thi hoặc tài liệu để phân tích.",
    action: "Dán nội dung đề thi hoặc tải tệp PDF / Word / TXT / MD trước khi chạy.",
  },
  UNSUPPORTED_FILE_TYPE: {
    summary: "Định dạng tệp tải lên chưa được hỗ trợ.",
    action: "Chọn tệp PDF, DOCX, TXT hoặc Markdown hợp lệ.",
  },
};

export function describeWorkflowError(raw: string): FormattedWorkflowMessage {
  const trimmed = raw.trim();
  if (!trimmed) return { summary: "" };
  const codeMatch = trimmed.match(/\b([A-Z][A-Z0-9_]{2,})\b/);
  const matchedCode = codeMatch ? codeMatch[1] : null;
  if (matchedCode && CODE_CATALOG[matchedCode]) {
    return {
      summary: CODE_CATALOG[matchedCode].summary,
      action: CODE_CATALOG[matchedCode].action,
      technicalDetails: trimmed,
    };
  }
  const hasTechnicalToken = Boolean(
    matchedCode || /\b[a-f0-9]{16,64}\b/.test(trimmed) || trimmed.includes("ID:") || trimmed.includes("SHA-256"),
  );
  if (matchedCode && trimmed === matchedCode) {
    return {
      summary: "Không thực hiện được thao tác theo trạng thái hiện tại.",
      action: "Kiểm tra lại dữ liệu đầu vào hoặc chi tiết kỹ thuật bên dưới.",
      technicalDetails: trimmed,
    };
  }
  return {
    summary: trimmed,
    ...(hasTechnicalToken ? { technicalDetails: trimmed } : {}),
  };
}

export function describeGradingWorkflowState(status: string, errorCode?: string | null): FormattedWorkflowMessage {
  if (status === "approved_grading_failed") {
    const codeDetail = errorCode ? describeWorkflowError(errorCode) : null;
    return {
      summary: "Đã tạo Bản đã duyệt và lưu Gán câu thành công, nhưng Lượt chấm gặp lỗi.",
      action: codeDetail?.action || "Chỉ cần bấm Thử lại Lượt chấm; không cần duyệt lại văn bản.",
      technicalDetails: errorCode || status,
    };
  }
  if (status === "approved_grading_unknown") {
    return {
      summary: "Bản đã duyệt và Gán câu đã lưu an toàn, nhưng Lượt chấm chưa rõ kết quả từ nhà cung cấp.",
      action: "Chỉ bấm Thử lại Lượt chấm khi bạn chủ động xác nhận.",
      technicalDetails: errorCode || status,
    };
  }
  if (status === "stale") {
    return {
      summary: "Lượt chấm đã cũ vì Bản đã duyệt, Gán câu, rubric hoặc tài liệu tham chiếu vừa thay đổi.",
      action: "Kiểm tra lại Gán câu rồi khởi tạo Lượt chấm mới.",
      technicalDetails: errorCode || "GRADING_INPUT_STALE",
    };
  }
  return {
    summary: BUSINESS_STATUS_LABELS[status] || status,
    technicalDetails: errorCode || undefined,
  };
}

export function groupPreparationIssuesByQuestion(
  issues: { code: string; questionNumber: number | null; detail: string }[],
): { scope: string; items: string[] }[] {
  const groups = new Map<string, string[]>();
  for (const issue of issues) {
    const key = issue.questionNumber != null ? `Câu ${issue.questionNumber}` : "Cấu trúc chung";
    const list = groups.get(key) ?? [];
    list.push(issue.detail);
    groups.set(key, list);
  }
  return Array.from(groups.entries()).map(([scope, items]) => ({ scope, items }));
}
