# ClaimSync

AI-Powered Life Insurance Claims Management & Document Verification System

ClaimSync simplifies life insurance claim processing with centralized policyholder, policy, nominee, claim, and document management, backed by explainable AI-assisted document processing (OpenCV, Tesseract OCR, rule-based classification, regex extraction, and RapidFuzz comparison).

> **Decision-support only:** AI checks never automatically approve or reject a claim, and OCR output alone is never proof of document authenticity. Final claim decisions remain strictly under human control (`ADMIN` / `CLAIMS_OFFICER`) and are enforced by a PostgreSQL `CHECK` constraint.

---

## Architecture Overview

- **Backend**: FastAPI, SQLAlchemy 2.x, PostgreSQL 19 (`psycopg` v3), Firebase Admin SDK
- **OCR / AI Pipeline**: OpenCV (`cv2`), Pillow, `pdf2image`, Tesseract OCR (`pytesseract`), NumPy, Pandas, Scikit-learn (`TfidfVectorizer` + `LogisticRegression` classifier saved in `ml_artifacts/doc_classifier.joblib`), `joblib`, and RapidFuzz *(with transparent keyword fallback only if the model artifact is missing or OCR text is empty)*
- **Frontend**: React 19, Vite 8, React Router 7, Firebase Authentication (`Frontend/react-frontend`)

---

## Backend Setup & Execution

### 1. Activate Virtual Environment
```powershell
cd D:\ClaimSync\ClaimSync\Backend
.\venv\Scripts\Activate.ps1
```

### 2. Configure `Backend\.env`
Copy `.env.example` to `.env` (never commit `.env`):
```env
DATABASE_URL=postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/claimsync_db
FIREBASE_CREDENTIALS_PATH=firebase-adminsdk.json
FIREBASE_PROJECT_ID=claimsync-559bc
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
POPPLER_PATH=C:\poppler\Library\bin
```

### 3. Database Initialization (Already Completed for `claimsync_db`)
All 15 approved tables exist in PostgreSQL 19 and lookup rows are seeded via:
```powershell
python -m scripts.seed_lookups
```

### 4. Promote Initial Administrator (One-Time Manual CLI)
Public Firebase registration **always** assigns `CLAIMANT` (even for the very first user). After signing in once via the frontend so your user syncs into `users`, run:
```powershell
python -m scripts.bootstrap_admin --email your.admin@example.com --confirm
```

### 5. Run Backend Tests
```powershell
python -m pytest tests -v
```

### 6. Start Backend Server
```powershell
uvicorn main:app --reload
```
Interactive API docs: `http://localhost:8000/docs`

### 7. Start React Frontend
```powershell
cd D:\ClaimSync\ClaimSync\Frontend\react-frontend
npm run dev
```
Open `http://localhost:5173`.

---

## API Route Modules

- `/api/auth` — `POST /register`, `GET /me`
- `/api/customers` & `/api/policyholders` — policyholder lookup & management
- `/api/policies` — policy viewing & management (ownership-scoped)
- `/api/nominees` — nominee management (transactional `SUM(share_percentage) <= 100%`)
- `/api/claims` — `DRAFT` & `SUBMITTED` workflow, completeness checklist, review queue, human status/decision updates
- `/api/documents` — secure PDF/JPG/JPEG/PNG upload (SHA-256 duplicates accepted & flagged), OCR history (`SELECT ... FOR UPDATE`)
- `/api/verification` — rule-based checks keeping `ocr_confidence`, `classification_confidence`, `similarity_score`, and `verification_confidence` separate
- `/api/admin`, `/api/users`, `/api/audit-logs`, `/api/dashboard/summary`, `/api/reports/summary`

---

## Limitations & External Tools

- **Tesseract OCR** and **Poppler (`pdftoppm`)** must be installed locally for real OCR on images/PDFs. If missing, uploads still succeed and record `ocr_status = 'FAILED'` with a clear message.
- **Firebase Admin SDK** requires a local service-account JSON file matching the frontend Firebase project; without it, protected routes fail closed with HTTP `503`.
- **Classification & extraction**: Uses a reproducible Scikit-learn `TfidfVectorizer` + `LogisticRegression` model trained on a curated synthetic academic dataset (`python scripts\train_classifier.py`) plus regex field extraction and RapidFuzz comparison. Always describe these metrics as academic synthetic-split results rather than real-world insurance accuracy.
