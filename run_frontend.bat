@echo off
REM run_frontend.bat — Launch the Mini Compiler Web Playground
echo ========================================================
echo   Mini Compiler — Interactive Playground UI
echo ========================================================
echo.
echo Opening browser at http://localhost:8080 ...
start http://localhost:8080
echo.
echo Starting Python backend server...
python "%~dp0frontend\server.py"
