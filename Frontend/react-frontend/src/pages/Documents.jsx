import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiDownloadFile, apiFetch } from "../api";
import { useAuth } from "../context/AuthContext";

function formatOcrBadge(status) {
  if (status === "COMPLETED") return "COMPLETED";
  if (status === "FAILED") return "FAILED";
  if (status === "UNREADABLE") return "UNREADABLE";
  return "PENDING REVIEW";
}

function Documents() {
  const { user } = useAuth();
  const isStaff = ["ADMIN", "CLAIMS_OFFICER", "VERIFIER"].includes(user?.roleCode);

  const [claimFilter, setClaimFilter] = useState("");
  const [uploadClaimId, setUploadClaimId] = useState("");
  const [uploadDocTypeCode, setUploadDocTypeCode] = useState("");
  const [typeFilter, setTypeFilter] = useState("All document types");
  const [accessibleClaims, setAccessibleClaims] = useState([]);
  const [documentTypes, setDocumentTypes] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [selectedDocDetail, setSelectedDocDetail] = useState(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [retryingOcr, setRetryingOcr] = useState(false);

  const loadDocuments = useCallback(async () => {
    try {
      const [rows, claimsRows, docTypeRows] = await Promise.all([
        apiFetch("/api/documents"),
        apiFetch("/api/claims").catch(() => []),
        apiFetch("/api/document-types").catch(() => []),
      ]);
      setDocuments(
        rows.map((d) => ({
          id: d.id,
          name: d.original_filename,
          claimId: d.claim_number || String(d.claim_id),
          type: d.document_type_name || "Unknown",
          ocrStatus: d.ocr_status,
          ocrConfidence: d.ocr_confidence,
          clsConfidence: d.classification_confidence,
          verificationStatus:
            [d.is_duplicate ? "Duplicate" : null, d.is_suspicious ? "Suspicious" : null]
              .filter(Boolean)
              .join(", ") || "Pending Review",
          uploadedAt: d.uploaded_at ? d.uploaded_at.slice(0, 10) : "—",
        }))
      );
      if (Array.isArray(claimsRows)) {
        setAccessibleClaims(claimsRows);
      }
      if (Array.isArray(docTypeRows)) {
        setDocumentTypes(docTypeRows);
      }
    } catch (err) {
      setError(err.message);
    }
  }, []);

  useEffect(() => {
    loadDocuments();
  }, [loadDocuments]);

  const filteredDocuments = documents.filter((doc) => {
    const matchesClaim =
      !claimFilter.trim() ||
      doc.claimId?.toLowerCase().includes(claimFilter.trim().toLowerCase());
    const matchesType =
      typeFilter === "All document types" || doc.type === typeFilter;
    return matchesClaim && matchesType;
  });

  async function handleFileChange(e) {
    const files = Array.from(e.target.files || []);
    e.target.value = "";
    if (!files.length) return;

    const targetClaim = uploadClaimId.trim() || claimFilter.trim();
    if (!targetClaim) {
      setError("Select an accessible Claim ID before uploading files.");
      return;
    }

    setError("");
    setNotice("");
    setUploading(true);
    try {
      let duplicateCount = 0;
      let lastDetail = null;
      for (const file of files) {
        const formData = new FormData();
        formData.append("claim_id", targetClaim);
        if (uploadDocTypeCode) {
          formData.append("document_type_code", uploadDocTypeCode);
        }
        formData.append("file", file);
        const res = await apiFetch("/api/documents/upload", {
          method: "POST",
          body: formData,
        });
        if (res.is_duplicate) duplicateCount += 1;
        lastDetail = res;
      }
      if (isStaff && lastDetail) {
        setSelectedDocDetail(lastDetail);
      }
      setNotice(
        `Processed ${files.length} file(s) for ${targetClaim} — OCR: ${
          lastDetail?.ocr_status ? formatOcrBadge(lastDetail.ocr_status) : "PENDING REVIEW"
        }.` +
          (duplicateCount
            ? ` (${duplicateCount} flagged as duplicate for human review.)`
            : "")
      );
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  }

  async function handleInspect(doc) {
    setError("");
    try {
      const detail = await apiFetch(`/api/documents/${doc.id}`);
      setSelectedDocDetail(detail);
    } catch (err) {
      setError(err.message);
    }
  }

  async function handleRetryOcr(docId) {
    setError("");
    setNotice("");
    setRetryingOcr(true);
    try {
      await apiFetch(`/api/documents/${docId}/ocr`, { method: "POST" });
      const detail = await apiFetch(`/api/documents/${docId}`);
      setSelectedDocDetail(detail);
      setNotice(`OCR re-executed (${formatOcrBadge(detail.document.ocr_status)}).`);
      await loadDocuments();
    } catch (err) {
      setError(err.message);
    } finally {
      setRetryingOcr(false);
    }
  }

  async function handleDownload(doc) {
    setError("");
    try {
      await apiDownloadFile(`/api/documents/${doc.id}/download`, doc.name);
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / DOCUMENTS</div>
          <h1>Document Management</h1>
        </div>
        <Link className="btn" to="/completeness">
          Check Completeness
        </Link>
      </div>

      {error && (
        <div className="notice" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}
      {notice && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {notice}
        </div>
      )}

      <div className="toolbar">
        <input
          className="field"
          placeholder="Filter table by Claim ID..."
          value={claimFilter}
          onChange={(e) => setClaimFilter(e.target.value)}
        />
        <select
          className="select"
          value={uploadClaimId}
          onChange={(e) => setUploadClaimId(e.target.value)}
        >
          <option value="">Select claim for upload...</option>
          {accessibleClaims.map((c) => (
            <option key={c.id} value={c.claim_number}>
              {c.claim_number} — {c.policyholder_name || c.policy_number}
            </option>
          ))}
        </select>
        <select
          className="select"
          value={uploadDocTypeCode}
          onChange={(e) => setUploadDocTypeCode(e.target.value)}
        >
          <option value="">Auto-classify (ML)</option>
          {documentTypes.map((dt) => (
            <option key={dt.id} value={dt.code}>
              {dt.name}
            </option>
          ))}
        </select>
        <select
          className="select"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
        >
          <option>All document types</option>
          <option>Death Certificate</option>
          <option>Identity Proof</option>
          <option>Policy Document</option>
          <option>Claim Form</option>
          <option>Bank Proof</option>
          <option>Medical Record</option>
        </select>
        <label className="btn primary" style={{ cursor: "pointer" }}>
          {uploading ? "Processing PDF/OCR..." : "Upload Files"}
          <input
            type="file"
            multiple
            accept=".pdf,.jpg,.jpeg,.png"
            disabled={uploading}
            onChange={handleFileChange}
            style={{ display: "none" }}
          />
        </label>
      </div>

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Document</th>
                <th>Claim ID</th>
                <th>Type</th>
                <th>OCR / Cls Conf.</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody>
              {filteredDocuments.length === 0 ? (
                <tr>
                  <td colSpan={6} className="muted">
                    No documents available yet.
                  </td>
                </tr>
              ) : (
                filteredDocuments.map((doc) => (
                  <tr key={doc.id}>
                    <td>{doc.name}</td>
                    <td>
                      <Link to={`/claims/${doc.claimId}`}>{doc.claimId}</Link>
                    </td>
                    <td>{doc.type}</td>
                    <td>
                      {doc.ocrConfidence ?? "—"}% / {doc.clsConfidence ?? "—"}%
                    </td>
                    <td>
                      {formatOcrBadge(doc.ocrStatus)} · {doc.verificationStatus}
                    </td>
                    <td>
                      <div style={{ display: "flex", gap: 6 }}>
                        {isStaff && (
                          <button type="button" className="btn" onClick={() => handleInspect(doc)}>
                            Inspect OCR
                          </button>
                        )}
                        <button type="button" className="btn" onClick={() => handleDownload(doc)}>
                          Download
                        </button>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>

      {isStaff && selectedDocDetail && (
        <section className="panel" style={{ marginTop: 16 }}>
          <div className="page-head">
            <div>
              <h2>
                Document Processing Result:{" "}
                {selectedDocDetail.document.original_filename}
              </h2>
              <p className="small muted">
                Claim: {selectedDocDetail.document.claim_number} · Predicted Type:{" "}
                <strong>{selectedDocDetail.document.document_type_name}</strong> ·
                Upload: <strong>UPLOADED</strong> · OCR:{" "}
                <strong>
                  {formatOcrBadge(selectedDocDetail.document.ocr_status)}
                </strong>
              </p>
            </div>
            <div style={{ display: "flex", gap: 8 }}>
              {isStaff &&
                ["FAILED", "UNREADABLE"].includes(
                  selectedDocDetail.document.ocr_status
                ) && (
                  <button
                    type="button"
                    className="btn"
                    disabled={retryingOcr}
                    onClick={() => handleRetryOcr(selectedDocDetail.document.id)}
                  >
                    {retryingOcr ? "Retrying OCR..." : "Retry OCR"}
                  </button>
                )}
              <button
                type="button"
                className="btn"
                onClick={() =>
                  handleDownload({
                    id: selectedDocDetail.document.id,
                    name: selectedDocDetail.document.original_filename,
                  })
                }
              >
                Download
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => setSelectedDocDetail(null)}
              >
                Close
              </button>
            </div>
          </div>

          <div className="grid stats" style={{ marginBottom: 14 }}>
            <div className="stat">
              <div className="label">OCR Confidence</div>
              <div className="value">
                {selectedDocDetail.latest_ocr?.ocr_confidence ?? "—"}
                {selectedDocDetail.latest_ocr?.ocr_confidence != null ? "%" : ""}
              </div>
              <div className="note">
                Pages: {selectedDocDetail.latest_ocr?.page_count ?? "—"} · Runs:{" "}
                {selectedDocDetail.ocr_runs_count}
              </div>
            </div>
            <div className="stat">
              <div className="label">Classification Conf.</div>
              <div className="value">
                {selectedDocDetail.analysis?.classification_confidence ?? "—"}
                {selectedDocDetail.analysis?.classification_confidence != null ? "%" : ""}
              </div>
              <div className="note">
                Method: {selectedDocDetail.analysis?.classification_method || "—"}
              </div>
            </div>
            <div className="stat">
              <div className="label">Flags</div>
              <div className="value">
                {selectedDocDetail.document.is_duplicate
                  ? "DUPLICATE"
                  : selectedDocDetail.document.is_suspicious
                    ? "FLAGGED"
                    : "CLEAR"}
              </div>
              <div className="note">
                {(selectedDocDetail.analysis?.suspicious_flags || []).join(", ") ||
                  "No suspicious flags"}
              </div>
            </div>
            <div className="stat">
              <div className="label">Missing Fields</div>
              <div className="value">
                {(selectedDocDetail.analysis?.missing_required_fields || []).length}
              </div>
              <div className="note">
                {(selectedDocDetail.analysis?.missing_required_fields || []).join(", ") ||
                  "None detected"}
              </div>
            </div>
          </div>

          {selectedDocDetail.latest_ocr?.error_message && (
            <div className="notice" style={{ marginBottom: 12 }}>
              OCR Error: {selectedDocDetail.latest_ocr.error_message}
            </div>
          )}
          {selectedDocDetail.analysis?.summary && (
            <div className="notice info" style={{ marginBottom: 12 }}>
              <strong>Verification Summary:</strong>{" "}
              {selectedDocDetail.analysis.summary} (Decision-support only — final
              claim decision requires human authorization.)
            </div>
          )}

          <div className="grid two-col" style={{ marginBottom: 16 }}>
            <div>
              <h3>Extracted Fields</h3>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Field</th>
                      <th>Value</th>
                      <th>State</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(selectedDocDetail.extracted_fields || []).length === 0 ? (
                      <tr>
                        <td colSpan={3} className="muted">
                          No structured fields extracted from this document.
                        </td>
                      </tr>
                    ) : (
                      (selectedDocDetail.extracted_fields || []).map((f) => (
                        <tr key={f.field_name}>
                          <td>{f.field_name}</td>
                          <td>{f.normalized_value || f.field_value || "—"}</td>
                          <td>
                            {f.is_missing
                              ? "Missing"
                              : f.is_unreadable
                                ? "Unreadable"
                                : "Extracted"}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
            <div>
              <h3>Latest Extracted Text</h3>
              <pre
                style={{
                  whiteSpace: "pre-wrap",
                  background: "#f8fafc",
                  border: "1px solid #e2e8f0",
                  borderRadius: 8,
                  padding: 12,
                  maxHeight: 280,
                  overflow: "auto",
                  fontSize: 12,
                }}
              >
                {selectedDocDetail.latest_ocr?.cleaned_text ||
                  selectedDocDetail.latest_ocr?.error_message ||
                  "No readable OCR text could be extracted from this document."}
              </pre>
            </div>
          </div>

          <div>
            <h3>Verification Results (Expected DB vs Extracted)</h3>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Check</th>
                    <th>Expected (DB)</th>
                    <th>Extracted</th>
                    <th>Status</th>
                    <th>Explanation</th>
                  </tr>
                </thead>
                <tbody>
                  {(selectedDocDetail.verification_results || []).length === 0 ? (
                    <tr>
                      <td colSpan={5} className="muted">
                        No verification checks recorded for this document yet.
                      </td>
                    </tr>
                  ) : (
                    (selectedDocDetail.verification_results || []).map((vr) => (
                      <tr key={vr.id}>
                        <td>{vr.check_name}</td>
                        <td>{vr.expected_value || "—"}</td>
                        <td>{vr.extracted_value || "—"}</td>
                        <td>
                          <span
                            className={
                              vr.verification_status === "MATCH"
                                ? "badge blue"
                                : "badge"
                            }
                          >
                            {vr.verification_status}
                          </span>
                        </td>
                        <td>{vr.explanation || "—"}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </section>
      )}
    </>
  );
}

export default Documents;
