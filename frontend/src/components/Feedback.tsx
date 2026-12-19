import { BUSINESS_STATUS_LABELS, describeWorkflowError } from "../utils/workflowMessages";

export function ErrorMessage({ message }: { message: string }) {
  if (!message) return null;
  const formatted = describeWorkflowError(message);
  return (
    <div
      role="alert"
      className="space-y-1 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-900"
    >
      <p className="font-medium">{formatted.summary}</p>
      {formatted.action && <p className="text-xs text-red-800">{formatted.action}</p>}
      {formatted.technicalDetails && (
        <details className="text-xs text-red-800">
          <summary className="cursor-pointer underline">Chi tiết kỹ thuật</summary>
          <code className="mt-1 block break-all font-mono">{formatted.technicalDetails}</code>
        </details>
      )}
    </div>
  );
}

export function Status({ value }: { value: string }) {
  return (
    <span className="rounded-full border border-slate-200 bg-slate-50 px-2 py-1 text-xs font-medium">
      {BUSINESS_STATUS_LABELS[value] || value}
    </span>
  );
}
