# ChessNow for iPhone

The iPhone app and Home Screen widgets for ChessNow: free chess analysis that stays on your device.

The product name is always **ChessNow**. The bundle ID `com.abhisheknagaraja.chesslens` is permanent and must never change.

## Build

Needs Xcode 27 and Node 24.

```bash
git clone --recurse-submodules https://github.com/@@OWNER@@/@@SELF_NAME@@.git
cd @@SELF_NAME@@
npm install
npm run sync        # after every change to web/ or to a package
npx cap open ios
```

`npm test` checks the Capacitor versions and the names shared with the web pages.

@@NATIVE_NOTES@@

@@COMMON@@
