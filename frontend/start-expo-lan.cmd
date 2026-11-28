@echo off
cd /d "%~dp0"
title MTB Expo Go
set REACT_NATIVE_PACKAGER_HOSTNAME=192.168.85.134
set EXPO_PUBLIC_BACKEND_URL=http://192.168.85.134:8000
set EXPO_NO_TELEMETRY=1
set TEMP=D:\mtb_tmp2
set TMP=D:\mtb_tmp2
npx expo start --go --lan --port 8081 --max-workers 1
