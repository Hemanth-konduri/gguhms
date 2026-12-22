# GGU Hostels backup and recovery

The daily job is opt-in. Shipping this code does not register a Windows task or contact Supabase. It backs up the application's public tables, schema revision and bootstrap SQL. It excludes Supabase platform settings, files outside those tables, database logins, Render and Vercel settings and encryption keys. Keep those separately in the university's approved vault.

## Run the synthetic drill first

In the repository root on Windows, use the project's virtual environment with backend test dependencies and local PostgreSQL binaries.

```powershell
.\.venv\Scripts\python.exe backend\rehearse_recovery.py
```

An optional argument selects the PostgreSQL bin directory. The default is PostgreSQL 18. This starts a new loopback-only cluster on a temporary port with random credentials. The source uses the deployment SQL and the restricted application role. The target uses Alembic. When PostGIS is unavailable the command explicitly skips creating that extension in the temporary copy. Repeat with PostGIS before signing off the hosted environment. Expect one passing recovery test. Never point the underlying pytest fixture at an existing database.

## Enable daily snapshots

1. Use a trusted, stable checkout on an access-controlled Windows machine with encrypted storage and a dedicated non-admin account. Anyone able to run code as this user can use the protected credentials. Keep this checkout and virtual environment private and review updates before putting them in service. Avoid a shared or synced working copy. The account must be signed in, powered and online at the scheduled time. If the machine cannot meet that requirement, use managed backups before relying on this for production.
2. Confirm the pinned project certificate is present at `backend\supabase.crt`. Use the restricted Render API database URL for this project. Never use the migration owner. Disable clipboard history and cloud clipboard sync. Save a unique random passphrase of at least 24 characters in a separate password vault. Keep previous passphrases for their corresponding archives.
3. From the repository root in Windows PowerShell run the command below. At the prompt copy the URL from Render, return to PowerShell and press Enter without pasting. Enter the passphrase twice. Never put either secret in a shell command.

```powershell
.\backend\scheduled-backup.ps1 -Mode Install
```

Installation performs a real read-only snapshot, encrypts the two settings with Windows DPAPI in `%LOCALAPPDATA%\GGU Hostels\daily-backup.xml`, checks the snapshot again using the stored settings and requests a 02:00 local daily Task Scheduler entry. The job retries twice at 30-minute intervals and requests a delayed start after a missed run. A failed registration can leave a valid settings file. Check for the task and use the rotation procedure before retrying. Never bypass a machine policy restricting scripts.

## Verify and monitor

```powershell
Get-ScheduledTaskInfo -TaskName 'GGU Hostels Daily Backup' |
    Select-Object LastRunTime, LastTaskResult, NextRunTime
.\backend\scheduled-backup.ps1 -Mode Check
```

Check daily and after a reboot. Confirm an actual scheduled run, a zero result and a future next run. Check mode is offline. It authenticates the newest scheduled archive, checks table counts and rejects missing files, future timestamps and snapshots older than 26 hours. A recent snapshot can coexist with a failed task. Monitor both results. No external alert is configured. On failure check sign-in, power, available disk and memory, certificate, runtime grants, schema version and task history. Retry with `-Mode Run` and check again before any migration. Do not relax certificate or database checks.

Snapshots use `%LOCALAPPDATA%\GGU Hostels\Backups\daily-*.ggu` on a volume supporting hard links such as NTFS. Only encrypted snapshots that pass verification are published. The job keeps previous copies and never prunes data automatically. Arrange an independent access-controlled offsite copy and review free space and retention against university policy. Keep a known-good recovery point before removing any old copy. The exporter buffers the snapshot in memory. Monitor duration and memory as data grows. A daily interval can lose a day's changes even when every job succeeds.

For rotation or removal, stop the named task if running, unregister only that task in Task Scheduler, and remove only the old settings XML after confirming the passphrases are held separately. Keep the archives. Reinstall with the new restricted URL or passphrase and verify the next scheduled run.

## Rehearse a real recovery

1. Obtain authorization for handling student data. Use an isolated encrypted machine with blocked outbound traffic, no application workers and no email or push delivery. Keep an untouched copy of the selected archive. Verify it using the command below and supply the matching passphrase privately.

```powershell
.\.venv\Scripts\python.exe backend\cloud_backup.py "D:\Recovery\selected.ggu"
```

2. Prepare an empty, dedicated local PostgreSQL database named `restore_test`. Use a local owner and the checked-out Alembic migrations for the same revision as the backup. For example, in a fresh Windows PowerShell session with PostgreSQL tools on PATH and a local peer you control, use these commands for revision 0018. Replace the example port and owner. Use a protected local PostgreSQL password file for Alembic if required. Stop on any error. Never reuse a populated target.

```powershell
createdb -h 127.0.0.1 -p 5433 -U drill_owner restore_test
$env:DATABASE_URL = 'postgresql+psycopg://drill_owner@127.0.0.1:5433/restore_test'
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade 0018
..\.venv\Scripts\python.exe cloud_backup.py --restore-local "D:\Recovery\selected.ggu"
```

3. Enter the passphrase, local port, local owner and local password. The restore refuses remote addresses, other database names, wrong revisions and populated application tables. It restores in one transaction, compares counts, restores placement trigger behavior and reseeds the audit, consent and placement sequences. Legacy snapshots use their original physical column order. Confirm representative records, latest finalized attendance, bed placements, access grants and audit history. Record elapsed time, revision, snapshot age and discrepancies without student identifiers. Dispose of the isolated copy under university policy.
4. For an incident pause writers, preserve the old database and logs, and reconcile any gap with the manual register. Have the authorized database owner rebuild a separate protected hosted target, restore the validated data, reapply grants and verify RLS and PostGIS. The local drill tool deliberately cannot overwrite cloud data. Before reopening invalidate restored sessions, outstanding codes and challenges, rotate affected credentials and review queued mail and push jobs against delivery logs. Keep delivery paused until duplicates are ruled out. Validate role scope and attendance totals, then cut over with approval. Retain the old target for rollback until sign-off. If validation fails keep the new target offline and continue the manual register.
