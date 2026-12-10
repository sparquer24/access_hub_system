@echo off
REM Sets COMPOSE_FILES for this engine. Engines without GPU support (Kiri) need
REM docker-compose.cpu.yml; set COMPOSE_CPU=true to force CPU mode elsewhere.
set "COMPOSE_FILES=-f docker-compose.yml"
set "ENGINE_OS="
for /f "usebackq delims=" %%o in (`docker info --format "{{.OperatingSystem}}" 2^>nul`) do set "ENGINE_OS=%%o"
if /i "%ENGINE_OS%"=="Kiri" set "COMPOSE_CPU=true"
REM Not an if ( ... ) block: an engine name with parentheses would end it early.
if /i not "%COMPOSE_CPU%"=="true" exit /b 0
set "COMPOSE_FILES=-f docker-compose.yml -f docker-compose.cpu.yml"
echo No GPU on this engine (%ENGINE_OS%): AI services run in CPU mode.
exit /b 0
