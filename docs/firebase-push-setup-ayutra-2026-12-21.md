# Firebase setup for My Trial Board push notifications (Ayutra)

**Date:** 21 December 2026
**Purpose:** let the Android app receive notifications while it is closed. Firebase Cloud Messaging (FCM) is Google's delivery service for Android. The app's server sends through Expo, and Expo hands each message to FCM.
**Owner:** Ayutra. Every account and key below belongs to Ayutra, not to a person.

| Item | Value |
|---|---|
| Organisation | Ayutra |
| Android app ID (package) | `com.ayutra.mytrialboard` (changed from `com.gdforce.mytrialboard` on 21 Dec 2026) |
| Expo project | `@my_trail_board/my-trial-board` (ID `7e47abe3-bbf9-4687-8dd2-1254aa4dda8a`) |
| Firebase project name (proposed) | Ayutra My Trial Board |
| Firebase project ID (proposed) | `ayutra-mytrialboard` (if taken, Firebase suggests one with a suffix) |

## Before you start

- Sign in with **Ayutra's Google account**: a Google Workspace admin or a shared Ayutra account, not a personal Gmail. The person who creates the project owns it.
- If Ayutra uses Google Workspace, create the project inside Ayutra's Google Cloud organisation. Firebase offers this choice when the account belongs to one.
- Have a place ready to store a secret file, such as Ayutra's password manager or a restricted shared drive.

## Part 1: Create the Firebase project (about 5 minutes)

1. Open <https://console.firebase.google.com> and choose **Create a project**.
2. **Name:** `Ayutra My Trial Board`. Check the project ID under the name, ideally `ayutra-mytrialboard`.
3. **Google Analytics: turn it off.** The app is a clinical-trials app, and push needs no analytics.
4. Accept the terms and choose **Create project**.
5. **Add a second owner:** go to **Project settings** (the gear icon), then **Users and permissions**, then **Add member**. Add a second Ayutra admin with the role **Owner**, so access never depends on one person.

## Part 2: Register the Android app

1. On the project overview, choose the **Android** icon (**Add app**).
2. **Android package name:** `com.ayutra.mytrialboard`. It must match exactly.
3. **App nickname:** `My Trial Board (Android)`.
4. **Debug signing certificate SHA-1:** leave it empty. Push doesn't need it.
5. Choose **Register app**, then **Download google-services.json**.
6. Skip the "Add Firebase SDK" steps. Expo handles them.

`google-services.json` identifies the app to Firebase. It is not a password, but keep it inside Ayutra's project files.

## Part 3: Create the server key for Expo (FCM V1)

1. Go to **Project settings**, then **Cloud Messaging**, and check that **Firebase Cloud Messaging API (V1)** shows **Enabled**. New projects have it on.
2. Go to **Project settings**, then **Service accounts**, then **Generate new private key**, then **Generate key**. A JSON file downloads, named like `ayutra-mytrialboard-firebase-adminsdk-xxxxx.json`.
3. **This file is a secret.** It lets anyone send notifications as Ayutra.
   - Store it in Ayutra's password manager.
   - Never email it, paste it in chat or commit it. The repository now ignores `*firebase-adminsdk*.json`.

## Part 4: Give both files to Expo

Do this signed in to the Expo account that owns the project (`my_trail_board`).

**The server key (step 3's file):**
1. Open <https://expo.dev>, then the project **my-trial-board**, then **Credentials**, then **Android**.
2. Choose the app ID `com.ayutra.mytrialboard`. If it is not listed, it appears after the first build (Part 5); you can also add it here.
3. Open **FCM V1 service account key**, choose **Upload**, and pick the JSON file.
4. After uploading, the local copy can be deleted. The password-manager copy stays.

**The app file (`google-services.json`):**
- Put it in `frontend/google-services.json` and tell Claude. Claude registers it with EAS as a private file variable named `GOOGLE_SERVICES_JSON`, which the build reads (`frontend/app.config.js`).
- Or run this yourself from `frontend/`:

```text
npx eas-cli env:create --name GOOGLE_SERVICES_JSON --type file --value ./google-services.json --environment preview --environment production --visibility sensitive
```

## Part 5: Build and test

Claude does this part once Parts 1–4 are done.

1. Build a new Android APK (the `preview` profile).
   - The app ID changed, so EAS asks to create a new signing key for `com.ayutra.mytrialboard`. Let EAS generate and keep it.
   - Phones with the old test APK need to uninstall it once. The new app ID is a different app to Android.
2. Install the APK, sign in, and allow notifications when asked.
3. **Test sends:**
   - a visit reminder for a test patient;
   - a chat message with the app closed;
   - an event logged by a CRC, which reaches the PI immediately as a safety event;
   - a medicine alarm.
4. On the server (Render), nothing needs to be set: sending is on by default (`PUSH_SEND=1`).

## Privacy notes for Ayutra

- **What Google and Expo carry:** only the notification's short text. It never names the trial, condition, medicine or (for staff) the patient. Staff alerts show the study ID only, and details appear after opening the app.
- **Analytics:** none. Firebase Analytics stays off, and the app does not include the Firebase analytics SDK.
- **Revoking access:** if the server key leaks, delete it under **Service accounts** in Firebase, generate a new one and upload it to Expo again. Old keys stop working at once.

## What changed in the code for this setup

- `frontend/app.json`: the Android package is now `com.ayutra.mytrialboard`, and the `expo-notifications` plugin is added.
- `frontend/app.config.js`: adds `google-services.json` to the build from the EAS variable or from the file.
- `.gitignore` and `frontend/.easignore`: Firebase service-account keys are never committed or uploaded with the app.
- `backend/.env.example`, `docs/remote-audit/play-integrity-setup.md`: the Play Integrity package name now reads `com.ayutra.mytrialboard`. If `GOOGLE_PLAY_INTEGRITY_PACKAGE_NAME` is set on Render, update it to the new ID at the same time as the new build.
- The app's own internal code modules keep their `com.gdforce.mytrialboard.*` Java names. These are internal names that users never see, and they don't affect the app ID.
