-- =============================================================================
-- ClaimSync Phase 1 Migration (DOWN / Rollback) — Five-Role RBAC Extension
-- Target: PostgreSQL 19
-- Safety:
--   * Only removes objects introduced by 001_phase1_five_role_rbac_up.sql.
--   * Never modifies or drops any original column/row from the 15 base tables.
--   * Refuses to remove the SUPER_ADMIN role if any user still references it.
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- 1. Drop system_settings table
-- -----------------------------------------------------------------------------
DROP INDEX IF EXISTS ix_system_settings_scope;
DROP TABLE IF EXISTS system_settings;

-- -----------------------------------------------------------------------------
-- 2. Drop audit_logs table
-- -----------------------------------------------------------------------------
DROP INDEX IF EXISTS ix_audit_logs_created_at;
DROP INDEX IF EXISTS ix_audit_logs_target;
DROP INDEX IF EXISTS ix_audit_logs_event_created;
DROP INDEX IF EXISTS ix_audit_logs_actor_created;
DROP TABLE IF EXISTS audit_logs;

-- -----------------------------------------------------------------------------
-- 3. Remove Phase 1 columns/index from verification_results
-- -----------------------------------------------------------------------------
DROP INDEX IF EXISTS ix_verification_reviewed_by;
ALTER TABLE verification_results
    DROP COLUMN IF EXISTS reviewer_notes,
    DROP COLUMN IF EXISTS reviewed_at,
    DROP COLUMN IF EXISTS reviewed_by_user_id;

-- -----------------------------------------------------------------------------
-- 4. Remove Phase 1 columns/constraint/index from claims
-- -----------------------------------------------------------------------------
DROP INDEX IF EXISTS ix_claims_assigned_verifier;
ALTER TABLE claims
    DROP CONSTRAINT IF EXISTS ck_claims_recommended_action,
    DROP COLUMN IF EXISTS recommendation_remarks,
    DROP COLUMN IF EXISTS recommended_at,
    DROP COLUMN IF EXISTS recommended_by_user_id,
    DROP COLUMN IF EXISTS recommended_action,
    DROP COLUMN IF EXISTS assigned_verifier_id;

-- -----------------------------------------------------------------------------
-- 5. Remove SUPER_ADMIN role ONLY if no users reference it
-- -----------------------------------------------------------------------------
DELETE FROM roles
WHERE role_code = 'SUPER_ADMIN'
  AND NOT EXISTS (
      SELECT 1
      FROM users u
      WHERE u.role_id = roles.id
  );

COMMIT;
