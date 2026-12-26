@echo off
chcp 65001 >nul
echo ============================================
echo   HTD AI MARKETING OFFICE V1.0 - STARTING
echo ============================================
cd /d "%~dp0"

if not exist ".env" (
    copy ".env.example" ".env" >nul
)

echo [1/3] Kiem tra Ollama Local AI (1 model, 1 worker)...
set OLLAMA_NUM_PARALLEL=1
set OLLAMA_MAX_LOADED_MODELS=1
start /min cmd /c "ollama serve"
timeout /t 2 >nul

echo [2/3] Khoi dong Backend FastAPI (127.0.0.1:8000)...
start "HTD-Backend" cmd /k "cd /d "%~dp0" && .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000"
timeout /t 3 >nul

echo [3/3] Khoi dong Frontend Vite (127.0.0.1:5173)...
start "HTD-Frontend" cmd /k "cd /d "%~dp0\frontend" && npm run dev"
timeout /t 3 >nul

echo Mo trinh duyet tai http://127.0.0.1:5173
start http://127.0.0.1:5173
echo He thong da san sang!
