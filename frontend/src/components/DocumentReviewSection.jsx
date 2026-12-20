import { useState } from "react";
import DocumentInsights, { StatusChips } from "./DocumentInsights";
import { openOriginal } from "./documentActions";

export default function DocumentReviewSection({
  language,
  confirmPatientDocument,
  confirmingDocumentId,
  documentReviewTexts,
  documentUploadError,
  patientRecord,
  selectedDocumentFile,
  selectedDocumentType,
  setDocumentReviewTexts,
  setDocumentUploadError,
  setSelectedDocumentFile,
  setSelectedDocumentType,
  uploadMedicalDocument,
  uploadingDocument,
}) {
  const [openError, setOpenError] = useState("");
  const patientId = patientRecord?.patient_id;
  return (
    <div className="summary-box">
      <h3>My Medical Documents — OCR Review</h3>
      <p>Upload a prescription, laboratory report or discharge summary. OCR text is extracted for your review; it is not a diagnosis and is not considered patient-confirmed until you confirm it.</p>
      <div className="form-group">
        <label htmlFor="patient-document-type">Document type</label>
        <select id="patient-document-type" value={selectedDocumentType} onChange={(event) => setSelectedDocumentType(event.target.value)}>
          <option value="Prescription">Prescription</option>
          <option value="Blood Test Report">Blood test report</option>
          <option value="Laboratory Report">Laboratory report</option>
          <option value="Radiology / Diagnostic Report">Radiology and diagnostic report</option>
          <option value="Discharge Summary">Discharge summary</option>
          <option value="Previous Consultation Note">Previous consultation note</option>
          <option value="Medical Document">Other medical document</option>
        </select>
      </div>
      <div className="form-group">
        <label htmlFor="patient-medical-document">Choose a document (PDF, PNG, JPG or JPEG; max 10 MB)</label>
        <input id="patient-medical-document" type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" onChange={(event) => { setSelectedDocumentFile(event.target.files?.[0] || null); setDocumentUploadError(""); }} />
      </div>
      {selectedDocumentFile && <p><strong>Selected:</strong> {selectedDocumentFile.name} ({(selectedDocumentFile.size / 1024 / 1024).toFixed(2)} MB)</p>}
      <button className="primary-button" onClick={uploadMedicalDocument} disabled={uploadingDocument || !selectedDocumentFile}>
        {uploadingDocument ? "Uploading and extracting text..." : "Upload and Extract Text"}
      </button>
      {documentUploadError && <p role="alert" className="error-message">{documentUploadError}</p>}
      <div style={{ marginTop: "18px" }}>
        {patientRecord.documents?.length ? patientRecord.documents.map((document) => {
          const validation = document.clinical_validation || {};
          const warnings = validation.warnings || [];
          const reviewText = documentReviewTexts[document.document_id] ?? document.patient_review_text ?? document.ocr_text ?? "";
          return (
            <div key={document.document_id} className="summary-box" style={{ marginTop: "12px" }}>
              <p><strong>{document.file_name}</strong></p>
              <p><strong>Type:</strong> {document.document_type || "Medical Document"}</p>
              <StatusChips status={document.workflow_status} />
              <p className="muted small">"Patient confirmed" means the text matches your document. It is not a doctor's clinical verification.</p>
              <button className="secondary-button" onClick={() => openOriginal(patientId, document.document_id).then(() => setOpenError("")).catch((error) => setOpenError(error.message))}>View original document</button>
              {openError && <p role="alert" className="error-message">{openError}</p>}
              {warnings.length > 0 && <div className="flag-list"><strong>Review warnings</strong>{warnings.map((warning, index) => <div className="flag-item" key={`${document.document_id}-warning-${index}`}><strong>{warning.field || "Item"}:</strong> {warning.value || "Value not available"}<div>{warning.reason}</div></div>)}</div>}
              {document.ocr_status === "completed" && String(document.ocr_text || document.patient_review_text || "").trim() ? (
                <>
                  <label htmlFor={`patient-ocr-${document.document_id}`}>Review extracted text</label>
                  <textarea id={`patient-ocr-${document.document_id}`} rows={6} value={reviewText} disabled={document.patient_confirmed} onChange={(event) => setDocumentReviewTexts((current) => ({ ...current, [document.document_id]: event.target.value }))} />
                  <p className="completion-note">Please check names, medicine names, dates and values carefully. OCR can make mistakes.</p>
                  <button className="secondary-button" onClick={() => confirmPatientDocument(document.document_id)} disabled={confirmingDocumentId === document.document_id || document.patient_confirmed || !String(reviewText).trim()}>
                    {confirmingDocumentId === document.document_id ? "Saving review..." : document.patient_confirmed ? "✓ Patient Confirmed" : "Confirm Reviewed Text"}
                  </button>
                </>
              ) : document.ocr_status === "completed" ? (
                <p>OCR completed but did not detect readable text. Try a clearer scan or image before confirming this document.</p>
              ) : (
                <p>{document.ocr_status === "failed" ? "The document was saved, but text extraction failed. Check OCR dependencies and try a clear supported document." : "Text extraction is not yet available for review."}</p>
              )}
              <DocumentInsights patientId={patientId} document={document} language={language} refreshKey={`${document.ocr_status}-${document.patient_confirmed}`} />
            </div>
          );
        }) : <p>No medical documents uploaded yet.</p>}
      </div>
    </div>
  );
}
