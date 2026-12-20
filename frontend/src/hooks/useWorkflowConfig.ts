import { useEffect, useState } from "react";

type WorkflowFlags = Record<
  "WORKFLOW_BATCH_ENABLED" | "WORKFLOW_AUTOMATION_ENABLED" | "WORKFLOW_MAPPING_PROPOSAL_ENABLED" | "WORKFLOW_DOCUMENT_IMPORT_ENABLED" | "WORKFLOW_DRAFTS_ENABLED",
  boolean
>;

let configRequest: Promise<WorkflowFlags> | undefined;
function readConfig() {
  return configRequest ??= fetch("/api/v1/workflow-config").then(async response => {
    if (!response.ok) throw new Error("Không đọc được cấu hình chức năng; hãy tải lại trang.");
    const value = await response.json();
    const names = ["WORKFLOW_BATCH_ENABLED", "WORKFLOW_AUTOMATION_ENABLED", "WORKFLOW_MAPPING_PROPOSAL_ENABLED", "WORKFLOW_DOCUMENT_IMPORT_ENABLED", "WORKFLOW_DRAFTS_ENABLED"];
    if (!value.flags || names.some(name => typeof value.flags[name] !== "boolean")) throw new Error("Cấu hình chức năng không hợp lệ.");
    return value.flags as WorkflowFlags;
  });
}

/** Unknown capabilities are never treated as enabled. */
export function useWorkflowConfig() {
  const [flags, setFlags] = useState<WorkflowFlags | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    readConfig().then(value => {
      if (active) setFlags(value);
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : "Không đọc được cấu hình chức năng.");
    });
    return () => { active = false; };
  }, []);
  return { flags, error };
}
