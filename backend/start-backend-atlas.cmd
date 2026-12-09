@echo off
REM Start the backend against MongoDB Atlas (MONGO_URL / DB_NAME from backend/.env).
REM start-backend-local.cmd still uses the local database (mtb_local_dev).
cd /d "%~dp0"
REM Optional: a roomier temp folder on this developer's machine only.
if exist D:\mtb_tmp2 (
  set TEMP=D:\mtb_tmp2
  set TMP=D:\mtb_tmp2
)
REM Clear any inherited database settings so backend/.env is used.
set "MONGO_URL="
set "DB_NAME="
REM Use the verified OpenAI key from backend/.env (loaded by server.py).
set "OPENAI_API_KEY="
set "OPENAI_BASE_URL=https://api.openai.com/v1"
set "KIT_EXTRACTION_MODEL=gpt-6-sol"
set "KIT_SAMPLE_MODEL="
set "KIT_FALLBACK_MODELS="
python -m uvicorn server:app --host 0.0.0.0 --port 8000
