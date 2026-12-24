<#
.SYNOPSIS
    ClaimSync Phase 1 Live Migration Post-Migration Verification (READ-ONLY).

.DESCRIPTION
    Verifies claimsync_db after manual execution of 001_phase1_five_role_rbac_up.sql:
      1. Exactly 17 expected tables exist in 'public' (including audit_logs and system_settings).
      2. Exactly 5 expected roles exist (ADMIN, CLAIMS_OFFICER, VERIFIER, CLAIMANT, SUPER_ADMIN).
      3. Original role IDs (1=ADMIN, 2=CLAIMS_OFFICER, 3=VERIFIER, 4=CLAIMANT) are preserved.
      4. Original table row counts match expected baseline counts (configurable via -ExpectedCounts).
      5. All 22 Phase 1 columns exist with exact PostgreSQL data types, lengths, and nullability.
      6. All 5 new foreign keys reference users(id) with ON DELETE SET NULL.
      7. All 9 new indexes (including PK indexes) exist.
      8. All required PK, UNIQUE, and CHECK constraints exist (including ck_claims_human_decision_required).
      9. No unexpected tables or extra columns exist on Phase 1 / modified tables.

    Strict safety:
      - 100% read-only queries (never modifies or deletes records, never runs migrations).
      - Uses PostgreSQL 19 executables by full path.
      - Prompts securely for the PostgreSQL password (never printed or saved).
#>

[CmdletBinding()]
param(
    [string]$DbHost = "localhost",
    [int]$DbPort = 5432,
    [string]$DbUser = "postgres",
    [string]$DbName = "claimsync_db",
    [string]$PgBinDir = "C:\Program Files\PostgreSQL\19\bin",
    [hashtable]$ExpectedCounts = @{
        claim_status_history             = 25
        claim_type_document_requirements = 15
        claim_types                      = 3
        claims                           = 7
        document_analysis                = 13
        document_types                   = 6
        documents                        = 13
        extracted_fields                 = 77
        nominees                         = 3
        ocr_results                      = 13
        policies                         = 5
        policyholders                    = 4
        roles                            = 5
        users                            = 4
        verification_results             = 43
        audit_logs                       = 0
        system_settings                  = 0
    }
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$PsqlExe = Join-Path $PgBinDir "psql.exe"

$Expected17Tables = @(
    "audit_logs",
    "claim_status_history",
    "claim_type_document_requirements",
    "claim_types",
    "claims",
    "document_analysis",
    "document_types",
    "documents",
    "extracted_fields",
    "nominees",
    "ocr_results",
    "policies",
    "policyholders",
    "roles",
    "system_settings",
    "users",
    "verification_results"
)

$ExpectedOriginalRoleIds = @{
    ADMIN          = 1
    CLAIMS_OFFICER = 2
    VERIFIER       = 3
    CLAIMANT       = 4
}

$ExpectedPhase1Columns = @(
    # claims (5)
    @{ table = "claims";               col = "assigned_verifier_id";   type = "integer";                  len = $null; nullable = "YES" },
    @{ table = "claims";               col = "recommended_action";     type = "character varying";        len = 30;    nullable = "YES" },
    @{ table = "claims";               col = "recommended_by_user_id"; type = "integer";                  len = $null; nullable = "YES" },
    @{ table = "claims";               col = "recommended_at";         type = "timestamp with time zone"; len = $null; nullable = "YES" },
    @{ table = "claims";               col = "recommendation_remarks"; type = "text";                     len = $null; nullable = "YES" },
    # verification_results (3)
    @{ table = "verification_results"; col = "reviewed_by_user_id";    type = "integer";                  len = $null; nullable = "YES" },
    @{ table = "verification_results"; col = "reviewed_at";            type = "timestamp with time zone"; len = $null; nullable = "YES" },
    @{ table = "verification_results"; col = "reviewer_notes";         type = "text";                     len = $null; nullable = "YES" },
    # audit_logs (9)
    @{ table = "audit_logs";           col = "id";                     type = "integer";                  len = $null; nullable = "NO"  },
    @{ table = "audit_logs";           col = "actor_user_id";          type = "integer";                  len = $null; nullable = "YES" },
    @{ table = "audit_logs";           col = "actor_role";             type = "character varying";        len = 40;    nullable = "YES" },
    @{ table = "audit_logs";           col = "event_type";             type = "character varying";        len = 100;   nullable = "NO"  },
    @{ table = "audit_logs";           col = "target_type";            type = "character varying";        len = 60;    nullable = "NO"  },
    @{ table = "audit_logs";           col = "target_id";              type = "character varying";        len = 128;   nullable = "YES" },
    @{ table = "audit_logs";           col = "metadata";               type = "jsonb";                    len = $null; nullable = "YES" },
    @{ table = "audit_logs";           col = "ip_address";             type = "character varying";        len = 45;    nullable = "YES" },
    @{ table = "audit_logs";           col = "created_at";             type = "timestamp with time zone"; len = $null; nullable = "NO"  },
    # system_settings (5)
    @{ table = "system_settings";      col = "key";                    type = "character varying";        len = 100;   nullable = "NO"  },
    @{ table = "system_settings";      col = "value";                  type = "jsonb";                    len = $null; nullable = "NO"  },
    @{ table = "system_settings";      col = "scope";                  type = "character varying";        len = 20;    nullable = "NO"  },
    @{ table = "system_settings";      col = "updated_by_user_id";     type = "integer";                  len = $null; nullable = "YES" },
    @{ table = "system_settings";      col = "updated_at";             type = "timestamp with time zone"; len = $null; nullable = "NO"  }
)

$ExpectedColumnCounts = @{
    roles                = 5
    claims               = 30
    verification_results = 19
    audit_logs           = 9
    system_settings      = 5
}

$ExpectedIndexes = @(
    "ix_claims_assigned_verifier",
    "ix_verification_reviewed_by",
    "audit_logs_pkey",
    "ix_audit_logs_actor_created",
    "ix_audit_logs_event_created",
    "ix_audit_logs_target",
    "ix_audit_logs_created_at",
    "system_settings_pkey",
    "ix_system_settings_scope"
)

$ExpectedNewFkPatterns = @(
    @{ table = "claims";               col = "assigned_verifier_id"   },
    @{ table = "claims";               col = "recommended_by_user_id" },
    @{ table = "verification_results"; col = "reviewed_by_user_id"    },
    @{ table = "audit_logs";           col = "actor_user_id"          },
    @{ table = "system_settings";      col = "updated_by_user_id"     }
)

$ExpectedConstraints = @(
    @{ table = "roles";                name = "uq_roles_role_code"                },
    @{ table = "claims";               name = "ck_claims_recommended_action"      },
    @{ table = "claims";               name = "ck_claims_human_decision_required" },
    @{ table = "audit_logs";           name = "audit_logs_pkey"                   },
    @{ table = "system_settings";      name = "system_settings_pkey"              },
    @{ table = "system_settings";      name = "ck_system_settings_scope"          }
)

$Failures = New-Object System.Collections.Generic.List[string]
$Warnings = New-Object System.Collections.Generic.List[string]

function Add-CheckResult {
    param(
        [Parameter(Mandatory = $true)][bool]$Passed,
        [Parameter(Mandatory = $true)][string]$Message
    )
    if ($Passed) {
        Write-Host "[PASS] $Message" -ForegroundColor Green
    }
    else {
        Write-Host "[FAIL] $Message" -ForegroundColor Red
        $Failures.Add($Message)
    }
}

function Invoke-PsqlJson {
    param(
        [Parameter(Mandatory = $true)][string]$Sql
    )
    $out = & $PsqlExe -h $DbHost -p $DbPort -U $DbUser -d $DbName -v ON_ERROR_STOP=1 -tAc $Sql 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "psql failed (exit $LASTEXITCODE): $($out -join [Environment]::NewLine)"
    }
    $text = ($out | Out-String).Trim()
    if (-not $text) {
        return $null
    }
    return ($text | ConvertFrom-Json)
}

$passwordWasSet = $false
$hadPriorPgPass = Test-Path Env:PGPASSWORD

try {
    Write-Host "=== ClaimSync Phase 1 Post-Migration Verification (READ-ONLY) ===" -ForegroundColor Cyan
    Write-Host "Target: $DbUser@${DbHost}:$DbPort/$DbName`n"

    if (-not (Test-Path -LiteralPath $PsqlExe -PathType Leaf)) {
        throw "PostgreSQL 19 psql.exe not found: $PsqlExe"
    }

    if (-not $hadPriorPgPass) {
        $securePwd = Read-Host -Prompt "Enter PostgreSQL password for user '$DbUser'" -AsSecureString
        $bstr = [IntPtr]::Zero
        try {
            $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePwd)
            $env:PGPASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
            $passwordWasSet = $true
        }
        finally {
            if ($bstr -ne [IntPtr]::Zero) {
                [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
            }
        }
    }

    # 1. Verify 17 expected tables (including audit_logs & system_settings)
    $actualTables = @(Invoke-PsqlJson -Sql "SELECT COALESCE(json_agg(tablename ORDER BY tablename), '[]') FROM pg_tables WHERE schemaname = 'public';")
    $missingTables = @($Expected17Tables | Where-Object { $actualTables -notcontains $_ })
    $extraTables   = @($actualTables | Where-Object { $Expected17Tables -notcontains $_ })

    Add-CheckResult ($actualTables.Count -eq 17) "Public table count is 17 (actual: $($actualTables.Count))"
    Add-CheckResult ($missingTables.Count -eq 0) "No missing tables (missing: $(if ($missingTables.Count) { $missingTables -join ', ' } else { 'none' }))"
    Add-CheckResult ($extraTables.Count -eq 0)   "No unexpected tables (extra: $(if ($extraTables.Count) { $extraTables -join ', ' } else { 'none' }))"
    Add-CheckResult ($actualTables -contains "audit_logs") "audit_logs table exists"
    Add-CheckResult ($actualTables -contains "system_settings") "system_settings table exists"

    # 2. Verify 5 expected roles & preserved original role IDs
    $roles = @(Invoke-PsqlJson -Sql "SELECT COALESCE(json_agg(row_to_json(x)), '[]') FROM (SELECT id, role_code, role_name FROM roles ORDER BY id) x;")
    $roleCodes = @($roles | ForEach-Object { $_.role_code })
    $expectedRoleCodes = @("ADMIN", "CLAIMANT", "CLAIMS_OFFICER", "SUPER_ADMIN", "VERIFIER")
    $missingRoles = @($expectedRoleCodes | Where-Object { $roleCodes -notcontains $_ })
    $extraRoles   = @($roleCodes | Where-Object { $expectedRoleCodes -notcontains $_ })

    Add-CheckResult ($roles.Count -eq 5) "Exactly 5 roles exist (actual: $($roles.Count))"
    Add-CheckResult ($missingRoles.Count -eq 0 -and $extraRoles.Count -eq 0) "Role codes match expected 5 roles (actual: $($roleCodes -join ', '))"

    foreach ($code in $ExpectedOriginalRoleIds.Keys) {
        $match = $roles | Where-Object { $_.role_code -eq $code } | Select-Object -First 1
        $expectedId = $ExpectedOriginalRoleIds[$code]
        $ok = ($null -ne $match) -and ([int]$match.id -eq $expectedId)
        Add-CheckResult $ok "Original role '$code' preserved with id=$expectedId (actual: $(if ($match) { $match.id } else { 'MISSING' }))"
    }
    $saRole = $roles | Where-Object { $_.role_code -eq "SUPER_ADMIN" } | Select-Object -First 1
    if ($saRole) {
        Write-Host "[INFO] SUPER_ADMIN role id = $($saRole.id)" -ForegroundColor Cyan
    }

    # 3. Verify row counts for all 17 tables
    Write-Host "`n--- Table Row Counts ---" -ForegroundColor Yellow
    foreach ($tbl in $Expected17Tables) {
        if ($actualTables -notcontains $tbl) {
            Add-CheckResult $false "Cannot count missing table '$tbl'"
            continue
        }
        $actualCount = [int](& $PsqlExe -h $DbHost -p $DbPort -U $DbUser -d $DbName -v ON_ERROR_STOP=1 -tAc "SELECT COUNT(*) FROM public.$tbl;")
        if ($LASTEXITCODE -ne 0) {
            throw "Failed counting rows in public.$tbl"
        }
        if ($ExpectedCounts.ContainsKey($tbl)) {
            $exp = [int]$ExpectedCounts[$tbl]
            if ($actualCount -eq $exp) {
                Add-CheckResult $true "Row count '$tbl' = $actualCount (matches baseline)"
            }
            elseif ($actualCount -gt $exp -and $tbl -notin @("roles", "audit_logs", "system_settings")) {
                $msg = "Row count '$tbl' = $actualCount (baseline was $exp; verify whether new app rows were inserted intentionally)"
                Write-Host "[WARN] $msg" -ForegroundColor Yellow
                $Warnings.Add($msg)
            }
            else {
                Add-CheckResult $false "Row count '$tbl' = $actualCount (expected $exp)"
            }
        }
    }

    # 4. Verify all 22 Phase 1 columns (name, type, max length, nullability)
    Write-Host "`n--- Phase 1 Column Definitions ---" -ForegroundColor Yellow
    $actualCols = @(Invoke-PsqlJson -Sql @"
SELECT COALESCE(json_agg(row_to_json(x)), '[]') FROM (
    SELECT table_name, column_name, data_type, character_maximum_length, is_nullable
    FROM information_schema.columns
    WHERE table_schema = 'public'
      AND table_name IN ('claims', 'verification_results', 'audit_logs', 'system_settings', 'roles')
    ORDER BY table_name, ordinal_position
) x;
"@)

    foreach ($spec in $ExpectedPhase1Columns) {
        $found = $actualCols | Where-Object { $_.table_name -eq $spec.table -and $_.column_name -eq $spec.col } | Select-Object -First 1
        if (-not $found) {
            Add-CheckResult $false "Column $($spec.table).$($spec.col) missing"
            continue
        }
        $typeOk = ($found.data_type -eq $spec.type)
        $lenOk  = ($null -eq $spec.len -and $null -eq $found.character_maximum_length) -or ([int]$found.character_maximum_length -eq [int]$spec.len)
        $nullOk = ($found.is_nullable -eq $spec.nullable)
        $allOk  = $typeOk -and $lenOk -and $nullOk
        Add-CheckResult $allOk "Column $($spec.table).$($spec.col): type=$($found.data_type), len=$($found.character_maximum_length), nullable=$($found.is_nullable)"
    }

    # 5. Check no unexpected column count changes on key tables
    foreach ($tbl in $ExpectedColumnCounts.Keys) {
        $cnt = @($actualCols | Where-Object { $_.table_name -eq $tbl }).Count
        $expCnt = $ExpectedColumnCounts[$tbl]
        Add-CheckResult ($cnt -eq $expCnt) "Column count on '$tbl' is $expCnt (actual: $cnt)"
    }

    # 6. Verify 5 new foreign keys reference users(id) ON DELETE SET NULL
    Write-Host "`n--- Foreign Keys & Constraints ---" -ForegroundColor Yellow
    $constraints = @(Invoke-PsqlJson -Sql @"
SELECT COALESCE(json_agg(row_to_json(x)), '[]') FROM (
    SELECT conrelid::regclass::text AS table_name, conname, contype, pg_get_constraintdef(oid) AS def
    FROM pg_constraint
    WHERE conrelid::regclass::text IN ('roles', 'claims', 'verification_results', 'audit_logs', 'system_settings')
      AND contype IN ('p', 'u', 'c', 'f')
    ORDER BY table_name, contype, conname
) x;
"@)

    foreach ($fk in $ExpectedNewFkPatterns) {
        $matchFk = $constraints | Where-Object {
            $_.contype -eq "f" -and
            $_.table_name -eq $fk.table -and
            $_.def -like "*($($fk.col))*REFERENCES users(id)*ON DELETE SET NULL*"
        } | Select-Object -First 1
        Add-CheckResult ($null -ne $matchFk) "FK $($fk.table).$($fk.col) -> users(id) ON DELETE SET NULL"
    }

    foreach ($c in $ExpectedConstraints) {
        $matchC = $constraints | Where-Object { $_.table_name -eq $c.table -and $_.conname -eq $c.name } | Select-Object -First 1
        Add-CheckResult ($null -ne $matchC) "Constraint $($c.table).$($c.name) exists"
    }

    # 7. Verify 9 new indexes exist
    Write-Host "`n--- Indexes ---" -ForegroundColor Yellow
    $actualIndexes = @(Invoke-PsqlJson -Sql @"
SELECT COALESCE(json_agg(indexname ORDER BY indexname), '[]')
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('claims', 'verification_results', 'audit_logs', 'system_settings');
"@)
    foreach ($idx in $ExpectedIndexes) {
        Add-CheckResult ($actualIndexes -contains $idx) "Index '$idx' exists"
    }

    # Summary
    Write-Host "`n=== Verification Summary ===" -ForegroundColor Cyan
    Write-Host "Failures: $($Failures.Count) | Warnings: $($Warnings.Count)"
    if ($Failures.Count -gt 0) {
        Write-Host "RESULT: FAIL" -ForegroundColor Red
        exit 1
    }
    Write-Host "RESULT: PASS — Phase 1 live schema matches expectations." -ForegroundColor Green
    exit 0
}
catch {
    Write-Host "`n[ERROR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
finally {
    if ($passwordWasSet) {
        Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    }
}
