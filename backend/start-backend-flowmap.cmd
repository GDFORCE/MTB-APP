@echo off
REM The local backend with Add Trial's upload drawing a FLOW MAP (paid model calls when "Analyse protocol" is pressed).
REM Same as start-backend-local.cmd plus FLOWMAP_UPLOAD=1. Kit trials are unchanged; new uploads use the flow map.
REM Check first:  python -m app.flowmap.preflight   (no call, nothing paid)
cd /d "%~dp0"
set TEMP=D:\mtb_tmp2
set TMP=D:\mtb_tmp2
set MONGO_URL=mongodb://127.0.0.1:27017/?replicaSet=rs0
set DB_NAME=mtb_local_dev
REM Use the verified OpenAI and LlamaParse keys from backend/.env (loaded by server.py).
set "OPENAI_API_KEY="
set "OPENAI_BASE_URL=https://api.openai.com/v1"
set "KIT_EXTRACTION_MODEL=gpt-6-sol"
set "KIT_SAMPLE_MODEL="
set "KIT_FALLBACK_MODELS="
set FLOWMAP_UPLOAD=1
REM Saved replies (already paid for) live here, one folder per PDF; keep it. Default: <repo>\.tmp\flowmap-uploads
REM set FLOWMAP_WORK_DIR=D:\mtb_flowmap_work
python -m uvicorn server:app --host 0.0.0.0 --port 8000
