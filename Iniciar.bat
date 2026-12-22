@echo off
setlocal
title Control por mano
cd /d "%~dp0"
set "UV_PYTHON_INSTALL_DIR=%~dp0.herramientas\python"
set "UV_CACHE_DIR=%~dp0.herramientas\cache"
set "UV=%~dp0.herramientas\uv.exe"
set "PY=%~dp0.venv\Scripts\python.exe"
set "UV_SHA=4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f"

fc /b requirements.txt ".venv\instalado.txt" >nul 2>&1
if not errorlevel 1 goto abrir

echo Primera vez: descargando lo necesario. Puede tardar unos minutos.
echo Todo queda dentro de esta carpeta.
if not exist ".herramientas" mkdir ".herramientas"
if exist "%UV%" goto python

curl.exe -fL --retry 3 -o ".herramientas\uv.zip" https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip
if errorlevel 1 goto error
certutil -hashfile ".herramientas\uv.zip" SHA256 | findstr /i "%UV_SHA%" >nul
if errorlevel 1 goto error
"%SystemRoot%\System32\tar.exe" -xf ".herramientas\uv.zip" -C ".herramientas"
if errorlevel 1 goto error

:python
if exist "%PY%" goto librerias
"%UV%" venv --clear --managed-python --python 3.12 .venv
if errorlevel 1 goto error
:librerias
"%UV%" pip install --python "%PY%" -r requirements.txt
if errorlevel 1 goto error
"%PY%" -c "import tkinter, cv2, cv2_enumerate_cameras, PIL.ImageTk; from mediapipe.tasks.python import vision"
if errorlevel 1 goto error
copy /y requirements.txt ".venv\instalado.txt" >nul

:abrir
if "%~1"=="--solo-instalar" exit /b 0
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0app.py"
exit /b 0

:error
echo.
echo Algo fallo. Copia el texto de esta ventana y pasaselo a Claude.
if not "%~1"=="--solo-instalar" pause
exit /b 1
