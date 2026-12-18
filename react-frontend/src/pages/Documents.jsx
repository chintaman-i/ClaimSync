import { useState } from "react";
import { Link } from "react-router-dom";

function Documents() {
  const [claimFilter, setClaimFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("All document types");
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [notice, setNotice] = useState("");

  // Replace with GET /api/documents from FastAPI
  const documents = [];

  const filteredDocuments = documents.filter((doc) => {
    const matchesClaim =
      !claimFilter.trim() ||
      doc.claimId?.toLowerCase().includes(claimFilter.trim().toLowerCase());
    const matchesType =
      typeFilter === "All document types" || doc.type === typeFilter;
    return matchesClaim && matchesType;
  });

  function handleFileChange(e) {
    const files = Array.from(e.target.files || []);
    setSelectedFiles(files.map((f) => f.name));
    setNotice(
      files.length
        ? `Selected ${files.length} file(s). Connect POST /api/documents/upload to store and run OCR.`
        : ""
    );
  }

  return (
    <>
      <div className="page-head">
        <div>
          <div className="crumb">CLAIMS OPERATIONS / DOCUMENTS</div>
          <h1>Document Management</h1>
          <p className="sub">
            Upload claim evidence, inspect OCR extraction status, and track
            verification.
          </p>
        </div>
        <Link className="btn" to="/completeness">
          Check Completeness
        </Link>
      </div>

      {notice && (
        <div className="notice info" style={{ marginBottom: 16 }}>
          {notice}
        </div>
      )}

      <div className="toolbar">
        <input
          className="field"
          placeholder="Filter by Claim ID..."
          value={claimFilter}
          onChange={(e) => setClaimFilter(e.target.value)}
        />
        <select
          className="select"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
        >
          <option>All document types</option>
          <option>Death Certificate</option>
          <option>Identity Proof</option>
          <option>Policy Document</option>
          <option>Medical Record</option>
        </select>
        <label className="btn primary" style={{ cursor: "pointer" }}>
          Upload Files
          <input
            type="file"
            multiple
            onChange={handleFileChange}
            style={{ display: "none" }}
          />
        </label>
      </div>

      {selectedFiles.length > 0 && (
        <section className="panel" style={{ marginBottom: 16 }}>
          <h2>Queued for Upload</h2>
          {selectedFiles.map((name) => (
            <div className="line-item" key={name}>
              <span className="dot" />
              <span>{name}</span>
            </div>
          ))}
        </section>
      )}

      <section className="panel">
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Document</th>
                <th>Claim ID</th>
                <th>Type</th>
                <th>OCR Status</th>
                <th>Verification</th>
                <th>Uploaded</th>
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
                    <td>{doc.claimId}</td>
                    <td>{doc.type}</td>
                    <td>{doc.ocrStatus}</td>
                    <td>{doc.verificationStatus}</td>
                    <td>{doc.uploadedAt}</td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

export default Documents;