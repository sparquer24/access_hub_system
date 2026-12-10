@echo off
REM Makes sure the Docker engine is reachable. If it isn't, launches Docker Desktop
REM and waits up to 4 minutes for the engine to come up. Exit code 0 = ready.
docker info >nul 2>&1 && exit /b 0

set "DD_EXE=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not exist "%DD_EXE%" (
    echo [ERROR] The Docker engine is not running and Docker Desktop was not found at:
    echo         "%DD_EXE%"
    echo         Start your Docker engine manually and try again.
    exit /b 1
)

echo Docker Desktop is not running - starting it now. This can take a few minutes...
start "" "%DD_EXE%"
for /l %%i in (1,1,48) do (
    ping -n 6 127.0.0.1 >nul
    docker info >nul 2>&1 && (
        echo Docker engine is ready.
        exit /b 0
    )
)
echo [ERROR] Docker Desktop was started but the engine did not become ready within 4 minutes.
echo         Open Docker Desktop to see what it is waiting on, then try again.
exit /b 1
