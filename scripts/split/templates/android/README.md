# ChessNow for Android

The Android app for ChessNow: free chess analysis that stays on your device.

The product name is always **ChessNow**. The application ID `com.abhisheknagaraja.chesslens` is permanent and must never change.

## Build

Needs JDK 21, Node 24 and the Android SDK (platform 36, build-tools 36.0.0). Android Studio includes the JDK and SDK.

```bash
git clone --recurse-submodules https://github.com/@@OWNER@@/@@SELF_NAME@@.git
cd @@SELF_NAME@@
npm install
npm run sync        # after every change to web/ or to a package
cd android && ./gradlew installDebug
```

`npm test` checks the names shared with the web pages.

@@NATIVE_NOTES@@

@@COMMON@@
