import type { MappingProposal } from "../types/web";

async function proposalRequest<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`/api/v1${path}`, options);
  const value = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(value?.error?.code || `HTTP_${response.status}`);
  }
  return value as T;
}

export const mappingProposalApi = {
  propose: (
    submissionId: string,
    body: {
      documentSnapshotId?: string | null;
      runId?: string | null;
      markdown?: string | null;
      rubricRevisionId?: string | null;
      useLlm?: boolean;
    },
    key: string,
  ) =>
    proposalRequest<MappingProposal>(`/submissions/${encodeURIComponent(submissionId)}/mapping-proposals`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": key },
      body: JSON.stringify(body),
    }),
  list: (submissionId: string, textHash?: string) =>
    proposalRequest<{ data: MappingProposal[]; latest: MappingProposal | null }>(
      `/submissions/${encodeURIComponent(submissionId)}/mapping-proposals${textHash ? `?textHash=${encodeURIComponent(textHash)}` : ""}`,
    ),
};
