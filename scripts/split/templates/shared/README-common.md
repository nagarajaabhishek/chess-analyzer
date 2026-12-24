## How the screens get here

The app shows the web pages in `web/client/static`. `web/` is a link (git submodule) to one exact version of [@@WEBSITE_NAME@@](@@WEBSITE_URL@@).

- **To change a screen,** change it in @@WEBSITE_NAME@@, not here.
- Dependabot then opens a pull request here that moves `web/` to the new version and builds the app. Merge it to take the change.
- To move `web/` by hand: `git submodule update --remote web`, then `npm run sync`, test and commit.
- **A feature that needs both screens and native code:** merge the web part first, written so it does nothing when the native part is missing.

## Releases

1. Raise the version number and commit.
2. Push a tag, for example `v1.1`. A draft release appears with the full source attached: this repository, the website version and the Stockfish source.
3. Publish the draft when that version goes to the store. The GPL requires the source to be available with the app.

## License

Copyright (C) 2026 Abhishek Nagaraja. ChessNow is free software under the [GNU General Public License v3.0](LICENSE). It includes [Stockfish.js](https://github.com/nmrugg/stockfish.js), also under GPLv3.
