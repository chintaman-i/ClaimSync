<#
.SYNOPSIS
    ClaimSync Phase 1 Live Migration Pre-Flight Checklist (READ-ONLY + BACKUP).

.DESCRIPTION
    Performs pre-migration safety checks against claimsync_db using PostgreSQL 19 CLI tools:
      1. Verifies PostgreSQL 19 executables exist.
      2. Prompts securely for the PostgreSQL password (never printed or saved).
      3. Tests connectivity to PostgreSQL.
      4. Confirms claimsync_db exists.
      5. Creates a fresh timestamped custom-format pg_dump backup in D:\ClaimSync\backups.
      6. Verifies the backup archive using pg_restore --list.
      7. Displays current table count, table list, role IDs/codes, and row counts for all 15 original tables.
      8. Checks for any conflicting Phase 1 tables, columns, constraints, indexes, or SUPER_ADMIN role.
         Stops with exit code 1 if unexpected Phase 1 objects already exist.
      9. Prints the exact manual UP migration command (NEVER executes the migration).

    Strict safety:
      - Never executes SQL migrations.
      - Never modifies or deletes database records.
      - Never exposes or writes database passwords.
#>

[CmdletBinding()]
param(
    [string]$DbHost = "localhost",
    [int]$DbPort = 5432,
    [string]$DbUser = "postgres",
    [string]$DbName = "claimsync_db",
    [string]$BackupDir = "D:\ClaimSync\backups",
    [string]$MigrationSql = "D:\ClaimSync\ClaimSync\Backend\migrations\001_phase1_five_role_rbac_up.sql",
    [string]$PgBinDir = "C:\Program Files\PostgreSQL\19\bin"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$PsqlExe      = Join-Path $PgBinDir "psql.exe"
$PgDumpExe    = Join-Path $PgBinDir "pg_dump.exe"
$PgRestoreExe = Join-Path $PgBinDir "pg_restore.exe"

$Original15Tables = @(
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
    "users",
    "verification_results"
)

function Invoke-PsqlScalar {
    param(
        [Parameter(Mandatory = $true)][string]$Database,
        [Parameter(Mandatory = $true)][string]$Sql
    )
    $out = & $PsqlExe -h $DbHost -p $DbPort -U $DbUser -d $Database -v ON_ERROR_STOP=1 -tAc $Sql 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "psql failed (exit $LASTEXITCODE) on database '$Database': $($out -join [Environment]::NewLine)"
    }
    return (($out | Out-String).Trim())
}

function Invoke-PsqlTable {
    param(
        [Parameter(Mandatory = $true)][string]$Database,
        [Parameter(Mandatory = $true)][string]$Sql
    )
    & $PsqlExe -h $DbHost -p $DbPort -U $DbUser -d $Database -v ON_ERROR_STOP=1 -c $Sql
    if ($LASTEXITCODE -ne 0) {
        throw "psql query failed (exit $LASTEXITCODE) on database '$Database'."
    }
}

$passwordWasSet = $false
$hadPriorPgPass = Test-Path Env:PGPASSWORD

try {
    Write-Host "=== ClaimSync Phase 1 Pre-Migration Checklist ===" -ForegroundColor Cyan
    Write-Host "Target: $DbUser@${DbHost}:$DbPort/$DbName"
    Write-Host "Mode  : Read-only checks + pg_dump backup (NO migration will be executed)`n"

    # 1. Verify PostgreSQL 19 executables
    foreach ($exe in @($PsqlExe, $PgDumpExe, $PgRestoreExe)) {
        if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
            throw "Required PostgreSQL 19 executable not found: $exe"
        }
    }
    if (-not (Test-Path -LiteralPath $MigrationSql -PathType Leaf)) {
        throw "Migration SQL file not found: $MigrationSql"
    }
    Write-Host "[OK] PostgreSQL 19 executables and migration SQL file located." -ForegroundColor Green

    # 2. Secure password prompt (only in memory for child PostgreSQL processes)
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

    # 3. Check PostgreSQL connectivity (via maintenance DB 'postgres')
    $serverVersion = Invoke-PsqlScalar -Database "postgres" -Sql "SHOW server_version;"
    Write-Host "[OK] Connected to PostgreSQL server version: $serverVersion" -ForegroundColor Green

    # 4. Confirm claimsync_db exists
    $escapedDbName = $DbName.Replace("'", "''")
    $dbExists = Invoke-PsqlScalar -Database "postgres" -Sql "SELECT 1 FROM pg_database WHERE datname = '$escapedDbName';"
    if ($dbExists -ne "1") {
        throw "Target database '$DbName' does not exist on ${DbHost}:$DbPort."
    }
    Write-Host "[OK] Confirmed database '$DbName' exists." -ForegroundColor Green

    # 5. Create fresh timestamped pg_dump backup
    if (-not (Test-Path -LiteralPath $BackupDir)) {
        New-Item -ItemType Directory -Path $BackupDir -Force | Out-Null
    }
    $timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
    $backupFile = Join-Path $BackupDir "${DbName}_${timestamp}.dump"
    Write-Host "`nCreating backup: $backupFile ..."
    & $PgDumpExe -h $DbHost -p $DbPort -U $DbUser -d $DbName -Fc -f $backupFile
    if ($LASTEXITCODE -ne 0) {
        throw "pg_dump failed with exit code $LASTEXITCODE."
    }
    $backupInfo = Get-Item -LiteralPath $backupFile
    if ($backupInfo.Length -le 0) {
        throw "Backup file was created but is empty: $backupFile"
    }
    Write-Host "[OK] Backup created ($($backupInfo.Length) bytes)." -ForegroundColor Green

    # 6. Verify backup readability using pg_restore --list
    $listOutput = & $PgRestoreExe --list $backupFile 2>&1
    if ($LASTEXITCODE -ne 0) {
        throw "pg_restore --list failed (exit $LASTEXITCODE): $($listOutput -join [Environment]::NewLine)"
    }
    $entryCount = ($listOutput | Where-Object { $_ -and -not $_.ToString().StartsWith(";") }).Count
    if ($entryCount -le 0) {
        throw "Backup archive contains zero restorable entries."
    }
    Write-Host "[OK] Backup verified with pg_restore --list ($entryCount entries)." -ForegroundColor Green

    # 7. Display current table count and list
    Write-Host "`n--- Current Public Schema Tables ---" -ForegroundColor Yellow
    $tableCount = [int](Invoke-PsqlScalar -Database $DbName -Sql "SELECT COUNT(*) FROM pg_tables WHERE schemaname = 'public';")
    Write-Host "Table count: $tableCount"
    Invoke-PsqlTable -Database $DbName -Sql "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename;"

    # 8. Display existing role IDs and role codes
    Write-Host "--- Existing Roles ---" -ForegroundColor Yellow
    Invoke-PsqlTable -Database $DbName -Sql "SELECT id, role_code, role_name FROM roles ORDER BY id;"

    # 9. Display row counts for all 15 original tables
    Write-Host "--- Row Counts (15 Original Tables) ---" -ForegroundColor Yellow
    $existingTablesRaw = Invoke-PsqlScalar -Database $DbName -Sql "SELECT string_agg(tablename, ',' ORDER BY tablename) FROM pg_tables WHERE schemaname = 'public';"
    $existingTables = @()
    if ($existingTablesRaw) {
        $existingTables = $existingTablesRaw.Split(",")
    }

    $missingBaseTables = @($Original15Tables | Where-Object { $existingTables -notcontains $_ })
    if ($missingBaseTables.Count -gt 0) {
        throw "STOP: Missing expected base table(s): $($missingBaseTables -join ', ')"
    }

    $unionParts = $Original15Tables | ForEach-Object { "SELECT '$_' AS table_name, COUNT(*) AS row_count FROM public.$_" }
    $countSql = ($unionParts -join " UNION ALL ") + " ORDER BY table_name;"
    Invoke-PsqlTable -Database $DbName -Sql $countSql

    # 10. Check for conflicting Phase 1 objects (STOP if any exist)
    Write-Host "--- Checking for Conflicting Phase 1 Objects ---" -ForegroundColor Yellow
    $conflicts = New-Object System.Collections.Generic.List[string]

    $p1Tables = Invoke-PsqlScalar -Database $DbName -Sql @"
SELECT COALESCE(string_agg(tablename, ', ' ORDER BY tablename), '')
FROM pg_tables
WHERE schemaname = 'public' AND tablename IN ('audit_logs', 'system_settings');
"@
    if ($p1Tables) {
        $conflicts.Add("Table(s) already exist: $p1Tables")
    }

    $p1Cols = Invoke-PsqlScalar -Database $DbName -Sql @"
SELECT COALESCE(string_agg(table_name || '.' || column_name, ', ' ORDER BY table_name, column_name), '')
FROM information_schema.columns
WHERE table_schema = 'public'
  AND (
      (table_name = 'claims' AND column_name IN ('assigned_verifier_id', 'recommended_action', 'recommended_by_user_id', 'recommended_at', 'recommendation_remarks'))
      OR (table_name = 'verification_results' AND column_name IN ('reviewed_by_user_id', 'reviewed_at', 'reviewer_notes'))
  );
"@
    if ($p1Cols) {
        $conflicts.Add("Column(s) already exist: $p1Cols")
    }

    $p1Constraints = Invoke-PsqlScalar -Database $DbName -Sql @"
SELECT COALESCE(string_agg(conrelid::regclass::text || '.' || conname, ', ' ORDER BY conname), '')
FROM pg_constraint
WHERE conname IN ('ck_claims_recommended_action', 'ck_system_settings_scope');
"@
    if ($p1Constraints) {
        $conflicts.Add("Constraint(s) already exist: $p1Constraints")
    }

    $p1Indexes = Invoke-PsqlScalar -Database $DbName -Sql @"
SELECT COALESCE(string_agg(indexname, ', ' ORDER BY indexname), '')
FROM pg_indexes
WHERE schemaname = 'public'
  AND indexname IN (
      'ix_claims_assigned_verifier',
      'ix_verification_reviewed_by',
      'ix_audit_logs_actor_created',
      'ix_audit_logs_event_created',
      'ix_audit_logs_target',
      'ix_audit_logs_created_at',
      'ix_system_settings_scope'
  );
"@
    if ($p1Indexes) {
        $conflicts.Add("Index(es) already exist: $p1Indexes")
    }

    $superAdminRole = Invoke-PsqlScalar -Database $DbName -Sql "SELECT COALESCE(string_agg(id::text, ','), '') FROM roles WHERE role_code = 'SUPER_ADMIN';"
    if ($superAdminRole) {
        $conflicts.Add("Role 'SUPER_ADMIN' already exists (id=$superAdminRole)")
    }

    if ($conflicts.Count -gt 0) {
        Write-Host "[STOP] Unexpected Phase 1 object(s) already present in '$DbName':" -ForegroundColor Red
        foreach ($c in $conflicts) {
            Write-Host "  - $c" -ForegroundColor Red
        }
        Write-Host "Aborting checklist. Inspect the database manually before proceeding." -ForegroundColor Red
        exit 1
    }

    if ($tableCount -ne 15) {
        Write-Host "[STOP] Expected exactly 15 tables in 'public' schema before migration, found $tableCount." -ForegroundColor Red
        exit 1
    }

    Write-Host "[OK] Zero conflicting Phase 1 objects detected. Ready for manual UP migration." -ForegroundColor Green

    # 11. Display exact manual UP migration command (DO NOT EXECUTE)
    Write-Host "`n=== Pre-Flight Checklist PASSED ===" -ForegroundColor Cyan
    Write-Host "Backup saved at : $backupFile"
    Write-Host "No migration has been executed.`n"
    Write-Host "Next manual step — run the UP migration yourself:" -ForegroundColor Yellow
    Write-Host "& `"$PsqlExe`" -h $DbHost -p $DbPort -U $DbUser -d $DbName -v ON_ERROR_STOP=1 -f `"$MigrationSql`"" -ForegroundColor White
    Write-Host "`nAfter running the UP migration, run the read-only verification script:" -ForegroundColor Yellow
    Write-Host "powershell -ExecutionPolicy Bypass -File `"D:\ClaimSync\ClaimSync\Backend\scripts\phase1_live_migration_verify.ps1`"" -ForegroundColor White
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
