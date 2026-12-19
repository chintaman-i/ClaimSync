# ClaimSync

**AI-Powered Life Insurance Claims Management & Intelligent Document Verification System**  
*(MES IMCC FY MCA Project)*

ClaimSync streamlines life insurance claim processing with centralized policyholder, policy, nominee, claim, and document management, backed by explainable AI-assisted document processing (OpenCV preprocessing, Tesseract OCR, Poppler PDF rendering, Scikit-learn TF-IDF + LogisticRegression classification, regex field extraction, and RapidFuzz matching).

> **Decision-support only:** AI checks never automatically approve, reject, or settle a claim, and OCR output alone is never treated as proof of document authenticity. Final claim decisions remain strictly under authorized human control (`ADMIN` / `CLAIMS_OFFICER`), enforced by both backend RBAC and PostgreSQL constraints.

---

## Architecture Overview

| Layer | Technology | Location |
| --- | --- | --- |
| **Backend API** | Python, FastAPI, Uvicorn, Pydantic, SQLAlchemy 2.x | `Backend/` |
| **Database** | PostgreSQL (`psycopg` v3 driver) — approved 15-table schema | Local PostgreSQL instance (`claimsync_db`) |
| **Authentication** | Firebase Authentication (frontend) + Firebase Admin SDK (backend token verification) | `Frontend/react-frontend/src/firebase.js`, `Backend/services/firebase_auth.py` |
| **OCR & Image Pipeline** | OpenCV (`opencv-python-headless`), Pillow, `pdf2image`, Poppler (`pdftoppm`), Tesseract OCR (`pytesseract`), NumPy | `Backend/services/ocr.py` |
| **Classification & Verification** | Scikit-learn (`TfidfVectorizer` + `LogisticRegression`), `joblib`, Pandas, RapidFuzz | `Backend/services/classification.py`, `Backend/services/extraction.py`, `Backend/services/verification.py` |
| **Frontend UI** | React 19, Vite 8, React Router 7 | `Frontend/react-frontend/` |

### Project Structure

```text
ClaimSync/
├── README.md
├── Backend/
│   ├── main.py                     # FastAPI entry point & CORS setup
│   ├── database.py                 # Lazy SQLAlchemy PostgreSQL engine
│   ├── models.py                   # All 15 approved ORM models
│   ├── schemas.py                  # Pydantic request/response schemas
│   ├── requirements.txt            # Python dependencies
│   ├── .env.example                # Safe environment variable template
│   ├── .gitignore                  # Excludes venv, .env, secrets, uploads
│   ├── routes/                     # Auth, customers, policies, nominees, claims, documents, verification, admin
│   ├── services/                   # Firebase auth, OCR, ML classification, extraction, verification
│   ├── utils/                      # File validation & shared ownership/completeness helpers
│   ├── scripts/
│   │   ├── seed_lookups.py         # Idempotent seed for static lookup tables
│   │   ├── bootstrap_admin.py      # Secure one-time CLI to promote initial ADMIN
│   │   └── train_classifier.py     # Reproducible Scikit-learn training & evaluation script
│   ├── ml_artifacts/               # Trained classifier artifact & held-out evaluation report
│   ├── demo_docs/                  # Watermarked synthetic demo PDF/PNG files (no real data)
│   └── tests/                      # Offline unit & RBAC isolation test suite (pytest)
└── Frontend/
    └── react-frontend/
        ├── package.json
        ├── package-lock.json
        └── src/                    # React pages, components, AuthContext, api.js, firebase.js
```

---

## Prerequisites (Windows)

| Tool | Tested / Recommended Version | Notes |
| --- | --- | --- |
| **Python** | `3.14.7` (or `3.12+`) | Ensure `Add python.exe to PATH` is checked during installation. |
| **Node.js & npm** | Node `20+` LTS (with npm `10+`) | Required for the React / Vite frontend. |
| **PostgreSQL** | PostgreSQL `19` (or `16+`) | Remember the `postgres` superuser password set during installation. Default port: `5432`. |
| **Tesseract OCR** | `5.5.x` for Windows | Needed for real text extraction from images and scanned PDFs. |
| **Poppler** | `26.x` (Windows release) | Needed by `pdf2image` (`pdftoppm.exe`) to render PDF pages for OCR. |
| **Firebase Project** | Firebase Auth + Admin SDK | Required for login and backend Bearer ID token verification. |

---

## 1. PostgreSQL Database Setup

1. Ensure the PostgreSQL Windows service (for example, `postgresql-x64-19`) is **Running**.
2. Open **pgAdmin 4** or **SQL Shell (psql)** as the `postgres` user and create the empty database:

   ```sql
   CREATE DATABASE claimsync_db;
   ```

   *(You do **not** need to import any personal data or dump from another machine. Steps below create the clean approved 15-table schema and static lookup rows.)*

---

## 2. Backend Setup (Windows)

Open **PowerShell** or **Command Prompt** inside the `Backend` folder:

```powershell
cd Backend
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

> If PowerShell blocks activation scripts, run this once for the current session:
> ```powershell
> Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
> .\venv\Scripts\Activate.ps1
> ```
> Or use Command Prompt (`cmd`) with `venv\Scripts\activate.bat`.

### Configure Environment Variables

Copy the template to `Backend\.env` (never commit `.env`):

```powershell
copy .env.example .env
```

Edit `Backend\.env` and fill in your local values:

```env
APP_NAME=ClaimSync API
APP_ENV=development
DEBUG=true
HOST=0.0.0.0
PORT=8000

CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173

DATABASE_URL=postgresql+psycopg://postgres:YOUR_POSTGRES_PASSWORD@localhost:5432/claimsync_db

FIREBASE_CREDENTIALS_PATH=firebase-service-account.json
FIREBASE_PROJECT_ID=YOUR_FIREBASE_PROJECT_ID

UPLOAD_DIR=uploads/documents
PROCESSED_DIR=uploads/processed
MAX_UPLOAD_SIZE_MB=10
ALLOWED_EXTENSIONS=pdf,jpg,jpeg,png

TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
POPPLER_PATH=C:\poppler\Library\bin

OCR_LOW_CONFIDENCE_THRESHOLD=60
NAME_MATCH_THRESHOLD=80
DUPLICATE_TEXT_SIMILARITY_THRESHOLD=90
```

---

## 3. Tesseract OCR & Poppler Installation (Windows)

### Tesseract OCR
1. Download the Windows installer (UB Mannheim build) for Tesseract `5.x`.
2. Install to the default location: `C:\Program Files\Tesseract-OCR`.
3. Either add `C:\Program Files\Tesseract-OCR` to your Windows `PATH`, **or** set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` in `Backend\.env`.
4. Verify in a new terminal:
   ```powershell
   "C:\Program Files\Tesseract-OCR\tesseract.exe" --version
   ```

### Poppler (`pdftoppm`)
1. Download a Windows Poppler release archive (`.zip`) and extract it, e.g. to `C:\poppler`.
2. Locate the `Library\bin` folder containing `pdftoppm.exe` (for example `C:\poppler\poppler-XX.XX.0\Library\bin` or `C:\poppler\Library\bin`).
3. Either add that `Library\bin` folder to your Windows `PATH`, **or** set `POPPLER_PATH=<full path to Library\bin>` in `Backend\.env`.
4. Verify in a new terminal:
   ```powershell
   pdftoppm -v
   ```
   *(If `TESSERACT_CMD` or `POPPLER_PATH` are missing, uploads still succeed safely and record `ocr_status = 'FAILED'` with a clear error message instead of fabricating OCR text.)*

---

## 4. Firebase Configuration

Never share or commit private service-account JSON keys or passwords.

1. Go to the **Firebase Console** and open the ClaimSync Firebase project (or create your own project with **Email/Password** and **Google** sign-in enabled under **Authentication → Sign-in method**).
2. Open **Project Settings → Service accounts → Generate new private key**.
3. Save the downloaded JSON file locally inside `Backend\` as `firebase-service-account.json` (already excluded by `Backend\.gitignore`).
4. In `Backend\.env`, set:
   ```env
   FIREBASE_CREDENTIALS_PATH=firebase-service-account.json
   FIREBASE_PROJECT_ID=<your-firebase-project-id>
   ```
5. The React frontend's Firebase web configuration lives in `Frontend\react-frontend\src\firebase.js`. If you use a **new** Firebase project of your own, replace that web config object with your own Firebase Web App settings so frontend ID tokens match the backend Admin SDK project.
6. Optional: if your backend runs on a URL other than `http://localhost:8000`, create `Frontend\react-frontend\.env` with:
   ```env
   VITE_API_URL=http://localhost:8000
   ```

---

## 5. Initialize the Approved 15-Table PostgreSQL Schema

With `Backend\venv` activated and `DATABASE_URL` configured in `Backend\.env`, run:

```powershell
cd Backend
venv\Scripts\activate

# 1. Create the approved 15 tables (safe: only creates missing tables)
python -c "from database import get_engine, Base; import models; Base.metadata.create_all(bind=get_engine()); print('Created/verified tables:', len(Base.metadata.tables))"

# 2. Seed static lookup tables (idempotent)
python -m scripts.seed_lookups
```

This creates the 15 approved tables:
- `roles` (`ADMIN`, `CLAIMS_OFFICER`, `VERIFIER`, `CLAIMANT`)
- `users` *(no passwords stored in PostgreSQL)*
- `policyholders`
- `policies`
- `nominees`
- `claim_types` (`DEATH`, `MATURITY`, `CRITICAL_ILLNESS`)
- `document_types` (`DEATH_CERTIFICATE`, `POLICY_DOCUMENT`, `ID_PROOF`, `CLAIM_FORM`, `BANK_PROOF`, `MEDICAL_RECORD`)
- `claim_type_document_requirements`
- `claims`
- `documents`
- `ocr_results`
- `extracted_fields`
- `document_analysis`
- `verification_results`
- `claim_status_history`

### Optional: Re-train the Scikit-learn Document Classifier
The trained model is already included under `Backend\ml_artifacts\`. To reproduce training and regenerate real held-out evaluation metrics:

```powershell
python scripts\train_classifier.py
```

### Promote Your First Administrator (One-Time Manual CLI)
Public registration **always** assigns `CLAIMANT` (even for the very first account). After you start the app and sign in once via the frontend (so your Firebase account syncs into PostgreSQL `users`), promote that account to `ADMIN`:

```powershell
python -m scripts.bootstrap_admin --email your.admin@example.com --confirm
```

---

## 6. Frontend Setup (Windows)

Open a **second** terminal inside `Frontend\react-frontend`:

```powershell
cd Frontend\react-frontend
npm install
```

*(Both `package.json` and `package-lock.json` are committed so `npm install` installs compatible pinned versions cleanly.)*

---

## 7. Running the Application (Two Separate Terminals)

### Terminal 1 — FastAPI Backend
```powershell
cd Backend
venv\Scripts\activate
uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

### Terminal 2 — React / Vite Frontend
```powershell
cd Frontend\react-frontend
npm run dev
```

### Local URLs
| Service | URL |
| --- | --- |
| **Frontend (React / Vite)** | `http://localhost:5173` |
| **Backend API Base** | `http://127.0.0.1:8000` |
| **Backend Health Check** | `http://127.0.0.1:8000/api/health` |
| **Swagger / OpenAPI Docs** | `http://127.0.0.1:8000/docs` |

---

## 8. Running Tests & Production Build

### Backend Offline Test Suite (No live DB or Firebase needed)
```powershell
cd Backend
venv\Scripts\activate
python -m pytest tests -v
```

### Frontend Production Build
```powershell
cd Frontend\react-frontend
npm run build
```

---

## 9. Common Setup Errors & Solutions

| Problem | Cause | Solution |
| --- | --- | --- |
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Windows PowerShell execution policy | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` or use `venv\Scripts\activate.bat` in `cmd`. |
| `DATABASE_URL must use the 'postgresql+psycopg://' driver prefix` | Wrong scheme (e.g. `postgres://` or `postgresql://`) | Update `DATABASE_URL` in `Backend\.env` to start with `postgresql+psycopg://`. |
| `connection refused` / `password authentication failed` | PostgreSQL service stopped, wrong port, or wrong password | Start the PostgreSQL service in `services.msc`, verify port `5432`, and check your password in `Backend\.env`. |
| `HTTP 503: FIREBASE_CREDENTIALS_PATH is not set` | Missing local service-account JSON | Place `firebase-service-account.json` in `Backend\`, set `FIREBASE_CREDENTIALS_PATH` in `Backend\.env`, and restart uvicorn. |
| `HTTP 503: System roles are not seeded yet` | Lookups not seeded after table creation | Run `python -m scripts.seed_lookups` inside `Backend\` with `venv` active. |
| `ocr_status = FAILED` (`Tesseract` or `Poppler` not found) | OCR binary not on `PATH` or wrong `.env` path | Install Tesseract OCR / Poppler, verify exact `tesseract.exe` & `Library\bin` paths in `Backend\.env`, and restart uvicorn. |
| Browser CORS error | Frontend origin missing from `CORS_ORIGINS` | Ensure `CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173` in `Backend\.env` and restart uvicorn. |
| `Errno 10048` / port `8000` or `5173` already in use | Previous server process still running | Stop the existing process or launch on another port (and update `VITE_API_URL` / `CORS_ORIGINS` accordingly). |
| `User profile is not synced` (`404` on `/api/auth/me`) | Existing Firebase user has not synced to PostgreSQL yet | Sign in through the Login page (which auto-calls `POST /api/auth/register` as `CLAIMANT`). |
| `vite` / `npm` command errors | Dependencies not installed or wrong directory | Run `npm install` inside `Frontend\react-frontend` (not the repo root). |

---

## Security & Demo Notes

- **Never commit** `Backend\.env`, `firebase-service-account.json`, `Backend\venv\`, `Frontend\react-frontend\node_modules\`, or uploaded customer files under `Backend\uploads\`.
- `Backend\demo_docs\` contains **synthetic watermarked documents** marked `"SYNTHETIC DEMO — NOT A VALID LEGAL DOCUMENT"` for safe demonstration and OCR testing.
- `scikit-learn` evaluation metrics reported in **Reports & Analytics** (`Backend\ml_artifacts\evaluation_report.json`) come from a small curated synthetic academic corpus and should not be presented as real-world insurance accuracy.
- **Note on System Settings:** The approved 15-table schema does not include a `system_settings` table; `GET/PUT /api/settings` is `ADMIN`-only and stores preferences in server memory for the current session.
