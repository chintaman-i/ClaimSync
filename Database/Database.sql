CREATE TABLE roles (
    role_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_name   VARCHAR(50) NOT NULL UNIQUE,
    description TEXT NULL
);

CREATE TABLE users (
    user_id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_id       BIGINT NOT NULL REFERENCES roles(role_id) ON DELETE RESTRICT,
    first_name    VARCHAR(50) NOT NULL,
    last_name     VARCHAR(50) NOT NULL,
    email         VARCHAR(100) NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    phone         VARCHAR(15) NULL,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE policyholders (
    policyholder_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    first_name      VARCHAR(50) NOT NULL,
    last_name       VARCHAR(50) NOT NULL,
    date_of_birth   DATE NOT NULL,
    gender          VARCHAR(20) NULL,
    email           VARCHAR(100) NULL,
    phone           VARCHAR(15) NOT NULL,
    alternate_phone VARCHAR(15) NULL,
    address         TEXT NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE policies (
    policy_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    policyholder_id   BIGINT NOT NULL REFERENCES policyholders(policyholder_id) ON DELETE RESTRICT,
    policy_number     VARCHAR(50) NOT NULL UNIQUE,
    policy_name       VARCHAR(100) NOT NULL,
    policy_type       VARCHAR(50) NOT NULL,
    sum_assured       NUMERIC(15,2) NOT NULL CHECK (sum_assured > 0),
    premium_amount    NUMERIC(12,2) NOT NULL CHECK (premium_amount >= 0),
    premium_frequency VARCHAR(20) NOT NULL,
    start_date        DATE NOT NULL,
    end_date          DATE NOT NULL CHECK (end_date >= start_date),
    policy_status     VARCHAR(20) NOT NULL DEFAULT 'ACTIVE',
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE nominees (
    nominee_id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    policy_id        BIGINT NOT NULL REFERENCES policies(policy_id) ON DELETE CASCADE,
    first_name       VARCHAR(50) NOT NULL,
    last_name        VARCHAR(50) NOT NULL,
    relationship     VARCHAR(50) NOT NULL,
    date_of_birth    DATE NULL,
    gender           VARCHAR(20) NULL,
    phone            VARCHAR(15) NULL,
    email            VARCHAR(100) NULL,
    share_percentage NUMERIC(5,2) NOT NULL CHECK (share_percentage > 0 AND share_percentage <= 100),
    created_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_nominees_nominee_policy UNIQUE (nominee_id, policy_id)
);


CREATE TABLE claims (
    claim_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    policy_id       BIGINT NOT NULL REFERENCES policies(policy_id) ON DELETE RESTRICT,
    nominee_id      BIGINT NULL,
    claim_number    VARCHAR(50) NOT NULL UNIQUE,
    claim_type      VARCHAR(50) NOT NULL,
    claim_amount    NUMERIC(15,2) NOT NULL CHECK (claim_amount > 0),
    incident_date   DATE NOT NULL,
    submission_date TIMESTAMP NULL,
    claim_status    VARCHAR(30) NOT NULL DEFAULT 'DRAFT',
    description     TEXT NULL,
    assigned_to     BIGINT NULL REFERENCES users(user_id) ON DELETE SET NULL,
    created_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_claims_nominee_policy
        FOREIGN KEY (nominee_id, policy_id)
        REFERENCES nominees(nominee_id, policy_id)
        ON DELETE RESTRICT
);

CREATE TABLE document_types (
    document_type_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    type_name        VARCHAR(100) NOT NULL UNIQUE,
    description      TEXT NULL,
    is_active        BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE claim_requirements (
    requirement_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    claim_type       VARCHAR(50) NOT NULL,
    document_type_id BIGINT NOT NULL REFERENCES document_types(document_type_id) ON DELETE RESTRICT,
    is_mandatory     BOOLEAN NOT NULL DEFAULT TRUE,
    description      TEXT NULL,
    CONSTRAINT uq_claim_requirements_type_doc UNIQUE (claim_type, document_type_id)
);

CREATE TABLE documents (
    document_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    claim_id         BIGINT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    document_type_id BIGINT NULL REFERENCES document_types(document_type_id) ON DELETE SET NULL,
    document_name    VARCHAR(255) NOT NULL,
    file_path        TEXT NOT NULL,
    file_type        VARCHAR(50) NOT NULL,
    file_size        BIGINT NOT NULL CHECK (file_size > 0),
    file_hash        VARCHAR(255) NOT NULL,
    uploaded_by      BIGINT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    upload_date      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    document_status  VARCHAR(30) NOT NULL DEFAULT 'UPLOADED'
);

CREATE TABLE ocr_results (
    ocr_result_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id       BIGINT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    extracted_text    TEXT NULL,
    ocr_engine        VARCHAR(100) NOT NULL DEFAULT 'Tesseract',
    language          VARCHAR(50) NOT NULL DEFAULT 'eng',
    confidence_score  NUMERIC(5,2) NULL CHECK (confidence_score BETWEEN 0 AND 100),
    processing_status VARCHAR(30) NOT NULL DEFAULT 'PENDING',
    processed_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE extracted_fields (
    field_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    ocr_result_id    BIGINT NOT NULL REFERENCES ocr_results(ocr_result_id) ON DELETE CASCADE,
    field_name       VARCHAR(100) NOT NULL,
    field_value      TEXT NULL,
    confidence_score NUMERIC(5,2) NULL CHECK (confidence_score BETWEEN 0 AND 100),
    created_at       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE verification_results (
    verification_id  BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id      BIGINT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    field_id         BIGINT NULL REFERENCES extracted_fields(field_id) ON DELETE SET NULL,
    expected_value   TEXT NULL,
    actual_value     TEXT NULL,
    match_status     VARCHAR(30) NOT NULL,
    confidence_score NUMERIC(5,2) NULL CHECK (confidence_score BETWEEN 0 AND 100),
    explanation      TEXT NULL,
    verified_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE document_analysis_results (
    analysis_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id         BIGINT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    related_document_id BIGINT NULL REFERENCES documents(document_id) ON DELETE SET NULL,
    analysis_type       VARCHAR(50) NOT NULL,
    result_status       VARCHAR(30) NOT NULL,
    confidence_score    NUMERIC(5,2) NULL CHECK (confidence_score BETWEEN 0 AND 100),
    similarity_score    NUMERIC(5,2) NULL CHECK (similarity_score BETWEEN 0 AND 100),
    detection_method    VARCHAR(50) NULL,
    findings            TEXT NULL,
    analyzed_at         TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE claim_status_history (
    history_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    claim_id        BIGINT NOT NULL REFERENCES claims(claim_id) ON DELETE CASCADE,
    previous_status VARCHAR(30) NULL,
    new_status      VARCHAR(30) NOT NULL,
    action_type     VARCHAR(30) NOT NULL,
    changed_by      BIGINT NOT NULL REFERENCES users(user_id) ON DELETE RESTRICT,
    remarks         TEXT NULL,
    changed_at      TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);


INSERT INTO roles (role_name, description) VALUES
    ('ADMIN', 'System administrator with full access'),
    ('CLAIMS_OFFICER', 'Reviews and processes insurance claims'),
    ('VERIFIER', 'Checks OCR extraction and document verification'),
    ('CLAIMANT', 'Submits claims and uploads supporting documents');

INSERT INTO document_types (type_name, description, is_active) VALUES
    ('ID_PROOF', 'Government-issued identity document', TRUE),
    ('POLICY_DOCUMENT', 'Insurance policy certificate or schedule', TRUE),
    ('MEDICAL_REPORT', 'Hospital or doctor report supporting a claim', TRUE),
    ('CLAIM_FORM', 'Completed and signed claim application form', TRUE),
    ('PROOF_OF_LOSS', 'Invoice, receipt, or incident proof for the claim', TRUE);


-- SELECT table_name
-- FROM information_schema.tables
-- WHERE table_schema = 'public'
-- ORDER BY table_name;


-- SELECT COUNT(*) FROM roles;

-- SELECT * FROM roles;
-- SELECT * FROM document_types;