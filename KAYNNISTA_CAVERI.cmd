@echo off
setlocal
cd /d "%~dp0"
set "CAVERI_PY=%~dp0.venv\Scripts\python.exe"

if exist "%CAVERI_PY%" goto dependencies

where py >nul 2>nul
if errorlevel 1 goto python_alias
py -3 -m venv "%~dp0.venv"
if not errorlevel 1 goto dependencies

:python_alias
where python >nul 2>nul
if errorlevel 1 goto no_python
python -m venv "%~dp0.venv"
if errorlevel 1 goto error

:dependencies
"%CAVERI_PY%" -c "import openpyxl, pypdf" >nul 2>nul
if not errorlevel 1 goto run_app
"%CAVERI_PY%" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 goto error

:run_app
"%CAVERI_PY%" "%~dp0caveri_ui.py"
if errorlevel 1 goto error
exit /b 0

:no_python
echo Asenna Python 3.11 tai uudempi ja kokeile uudelleen.
goto wait

:error
echo Caverin kaynnistys epaonnistui. Katso tulostettu virhe.
:wait
pause
exit /b 1
