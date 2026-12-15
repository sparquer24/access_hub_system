@echo off
setlocal enabledelayedexpansion
echo =======================================================
echo Verifying Access Hub backup via test restore
echo =======================================================

cd /d "%~dp0\.."
call "%~dp0ensure_docker.bat"
if errorlevel 1 exit /b 1
call "%~dp0compose_files.bat"

set "DUMP_FILE=%~1"
if "%DUMP_FILE%"=="" (
    for /f "delims=" %%f in ('dir /b /o-d "backups\*.dump" 2^>nul') do (
        set "DUMP_FILE=backups\%%f"
        goto :found_dump
    )
)
:found_dump
if "%DUMP_FILE%"=="" (
    echo [ERROR] No .dump file found in backups\.
    exit /b 1
)
if not exist "%DUMP_FILE%" (
    echo [ERROR] Backup file not found: %DUMP_FILE%
    exit /b 1
)

set "DB_USER=admin"
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%a in (".env") do (
        if "%%a"=="POSTGRES_USER" if not "%%b"=="" set "DB_USER=%%b"
    )
)
set "VERIFY_DB=access_hub_verify"

echo Backup file: %DUMP_FILE%
echo.
echo [1/3] Checking archive TOC (pg_restore -l)...
docker compose %COMPOSE_FILES% exec -T accesshub-db pg_restore -l < "%DUMP_FILE%" >nul
if errorlevel 1 (
    echo [ERROR] pg_restore -l failed for %DUMP_FILE%.
    exit /b 1
)

echo [2/3] Creating temporary database %VERIFY_DB% and restoring...
docker compose %COMPOSE_FILES% exec -T accesshub-db sh -c "PGPASSWORD=\"$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"%DB_USER%\" -d postgres -c \"DROP DATABASE IF EXISTS %VERIFY_DB% WITH (FORCE);\"" >nul 2>&1
docker compose %COMPOSE_FILES% exec -T accesshub-db sh -c "PGPASSWORD=\"$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"%DB_USER%\" -d postgres -c \"CREATE DATABASE %VERIFY_DB%;\""
if errorlevel 1 goto :cleanup_fail

docker compose %COMPOSE_FILES% exec -T accesshub-db sh -c "PGPASSWORD=\"$POSTGRES_PASSWORD\" pg_restore -U \"%DB_USER%\" -d \"%VERIFY_DB%\" --no-owner --no-privileges --exit-on-error" < "%DUMP_FILE%"
if errorlevel 1 goto :cleanup_fail

echo [3/3] Sanity-checking restored schema and counts...
docker compose %COMPOSE_FILES% exec -T accesshub-db sh -c "PGPASSWORD=\"$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"%DB_USER%\" -d \"%VERIFY_DB%\" -Atc \"SELECT 'alembic_version=' || COALESCE((SELECT string_agg(version_num, ',') FROM alembic_version), 'missing'); SELECT 'public_tables=' || count(*) FROM information_schema.tables WHERE table_schema = 'public'; SELECT 'roles=' || count(*) FROM roles; SELECT 'users=' || count(*) FROM users; SELECT 'organizations=' || count(*) FROM organizations;\""
if errorlevel 1 goto :cleanup_fail

docker compose %COMPOSE_FILES% exec -T accesshub-db sh -c "PGPASSWORD=\"$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"%DB_USER%\" -d postgres -c \"DROP DATABASE IF EXISTS %VERIFY_DB% WITH (FORCE);\"" >nul 2>&1
echo.
echo [OK] Backup verified successfully via restore into %VERIFY_DB% (cleaned up).
exit /b 0

:cleanup_fail
docker compose %COMPOSE_FILES% exec -T accesshub-db sh -c "PGPASSWORD=\"$POSTGRES_PASSWORD\" psql -v ON_ERROR_STOP=1 -U \"%DB_USER%\" -d postgres -c \"DROP DATABASE IF EXISTS %VERIFY_DB% WITH (FORCE);\"" >nul 2>&1
echo [ERROR] Backup verification failed.
exit /b 1
