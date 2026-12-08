# Android app (tiny WebView)

One screen that shows https://mandi-kaka.vercel.app with the microphone and location.
Website changes appear in the app without a new APK.

```powershell
powershell -ExecutionPolicy Bypass -File .\build-apk.ps1
```

Needs the Android SDK (platform 35, build-tools 35.0.0) and a JDK.

- **Signing key:** back up `release.keystore` and `keystore-password.txt`. Git ignores both.
  An update signed with another key cannot be installed over the old app.
- **New version:** raise `versionCode` in `AndroidManifest.xml`, then build.
- **New domain:** change `HOST` in `MainActivity.java` and the link in `assets/offline.html`.

This is for sharing the APK directly. Google may reject a simple website wrapper on the Play Store.
