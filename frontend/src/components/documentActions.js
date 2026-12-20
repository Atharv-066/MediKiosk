import { API, apiFetch } from "../api/client";

export async function openOriginal(patientId, documentId) {
  const response = await apiFetch(`${API}/api/v1/patients/${encodeURIComponent(patientId)}/documents/${encodeURIComponent(documentId)}/file`);
  if (!response.ok) throw new Error("The original file could not be opened.");
  const url = URL.createObjectURL(await response.blob());
  window.open(url, "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
