# Tester setup: run the app on the shared Atlas data

Everyone who follows these steps uses the **same MongoDB Atlas database** (`mtb_app`), so you see the same trials, patients and users as the rest of the team. Anything you change is visible to everyone.

## 1. Get the code

```
git clone https://github.com/GDFORCE/MTB-APP.git
cd MTB-APP
git checkout kit/protocol-rules
```

## 2. Get the backend settings file (privately)

`backend/.env` holds the Atlas password and AI keys, so it is **not** on GitHub.
Ask the project owner for it (send privately, never in a public chat or a commit) and save it as `backend/.env`.

Your IP address must also be allowed in Atlas (**Network Access**); ask the owner to add it if the backend cannot connect.

## 3. Start the backend (Python 3.11)

```
cd backend
pip install -r requirements.txt
start-backend-atlas.cmd
```

Leave it running. It listens on port 8000. Windows may ask to allow Python on the network: click **Allow**.

(`start-backend-local.cmd` uses a local MongoDB instead; don't use it if you want the shared data.)

## 4. Start the app (Node 20+)

Find your computer's IP address (`ipconfig` → IPv4 Address, e.g. `192.168.1.20`). Create `frontend/.env.local` with:

```
EXPO_PUBLIC_BACKEND_URL=http://YOUR-IP:8000
```

Then:

```
cd frontend
npm install
npx expo start --lan
```

## 5. Open it on your phone

1. Install **Expo Go** on the phone; connect the phone to the **same Wi-Fi** as the computer.
2. Scan the QR code the terminal shows (Android: in Expo Go; iPhone: with the Camera app).
3. Log in with an existing account, or ask the owner for one.

For the web version, press `w` in the Expo terminal.

## Troubleshooting

| Problem | Fix |
|---|---|
| Backend error `DNS query name does not exist` / timeout | Wrong or missing `backend/.env`, or your IP isn't allowed in Atlas Network Access |
| App loads but can't log in / no data | `frontend/.env.local` IP is wrong, the backend isn't running, or the firewall blocks port 8000 |
| QR won't open | Phone and computer on different Wi-Fi networks; try `npx expo start --tunnel` |
