@echo off
cd /d "%~dp0"
set TEMP=D:\mtb_tmp2
set TMP=D:\mtb_tmp2
set MONGO_URL=mongodb://127.0.0.1:27017/?replicaSet=rs0
set DB_NAME=mtb_local_dev
REM Use the verified OpenAI key from backend/.env (loaded by server.py).
REM Clear inherited provider and sample settings before starting real analysis.
set "OPENAI_API_KEY="
set "OPENAI_BASE_URL=https://api.openai.com/v1"
set "KIT_EXTRACTION_MODEL=gpt-6-sol"
set "KIT_SAMPLE_MODEL="
set "KIT_FALLBACK_MODELS="
python -m uvicorn server:app --host 0.0.0.0 --port 8000
