# Publishing Brana DailyClose on Google Play Store (TWA)

This repository packages `https://branatechnology.vercel.app/app/` for Google Play using a **Trusted Web Activity (TWA)** (`com.branatechnology.dailyclose`). Android Studio does **not** need to be installed locally — `.github/workflows/build-android-twa.yml` builds the signed `.aab` in GitHub Actions, or you can use `pwabuilder.com`.

---

## 1. Store Listing Brand & Policy Checklist
- **Recommended App Name:** `Brana DailyClose — Shop & Defter POS` *(avoids collision with existing `"Daily Close"` apps on Play Store)*.
- **Package ID:** `com.branatechnology.dailyclose`
- **Category:** Finance or Business
- **Privacy Policy URL:** `https://branatechnology.vercel.app/#privacy`
- **Hi-Res App Icon (512×512):** `daily-close-pwa/public/icons/icon-512.png`
- **Data Safety Form:**
  - Account info (Phone/Email, Shop Name) + Financial/Ledger info (sales, customer balances) collected strictly for app functionality, encrypted in transit (HTTPS/TLS), isolated per shop via PostgreSQL RLS, never sold or shared with advertisers (`Proclamation No. 1321/2024`).
  - **Account Deletion URL / Request:** Mention `nohabig3@gmail.com` or provide your support email in Play Console **Data safety -> Delete account URL**.
- **Reviewer App Access:** Create a non-production pilot demo account on the live app and supply its login credentials under **App content -> App access** in Play Console so Google reviewers can test POS checkout, Inventory, Credit Defter, Reports, and Daily Close without getting blocked on registration.

---

## 2. Generate Your Permanent Android Upload Keystore (Run Once)

If using **GitHub Actions** (recommended), generate one keystore on any machine with Java `keytool` (or OpenJDK) — keep `android.keystore` private and NEVER commit it to git:

```bash
keytool -genkeypair -v \
  -keystore android.keystore \
  -alias dailyclose \
  -keyalg RSA -keysize 2048 -validity 10000
```

Print its **SHA-256 fingerprint** cleanly:
```bash
keytool -list -v -keystore android.keystore -alias dailyclose | grep SHA256
```

Encode `android.keystore` to Base64 and add 3 GitHub Repository Secrets under `Settings -> Secrets and variables -> Actions`:
1. `ANDROID_KEYSTORE_BASE64` *(base64 string of `android.keystore`)*
2. `ANDROID_KEYSTORE_PASSWORD`
3. `ANDROID_KEY_PASSWORD`

Then trigger **Actions -> Build Android Play Store Bundle (.aab) -> Run workflow** to download `app-release-bundle.aab`.

> **Quickest no-CLI alternative:** Once `https://branatechnology.vercel.app/app/` is live, you can also enter `https://branatechnology.vercel.app/app/` into `https://www.pwabuilder.com/` -> **Package for Stores -> Android (Google Play)** and download the signed `.aab` + keystore directly.

---

## 3. Connect Digital Asset Links (Remove the Chrome URL Bar)

After uploading `.aab` to Google Play Console -> **Setup -> App integrity (Play App Signing)**:
1. Copy the **SHA-256 certificate fingerprint** from **App signing key certificate** (and optionally your upload key SHA-256 separated by a comma).
2. In **Vercel Project Settings -> Environment Variables**, add:
   - `ANDROID_SHA256_CERT_FINGERPRINTS` = `<PLAY_APP_SIGNING_SHA256>,<UPLOAD_KEY_SHA256>`
3. Redeploy Vercel (`scripts/build_free_static.mjs` automatically injects those fingerprints into `https://branatechnology.vercel.app/.well-known/assetlinks.json`).
4. Verify `https://branatechnology.vercel.app/.well-known/assetlinks.json` returns `200 OK` JSON with your fingerprints before promoting to Production.

---

## 4. Closed Testing Requirement
For **new personal** Play Console accounts, Google requires **Closed testing** opted-in by testers for **14 continuous days** before unlocking Production access. Registering Play Console as an **Organization** account (with a D-U-N-S number) bypasses this 14-day waiting gate.
