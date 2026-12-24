# Google Drive backup and restore for ChessNow

Status: approved by the user on a voice call, 2026-12-24 (relayed by the coordinating session).

## What it does

My games gets a Google Drive section with two buttons:

- **Back up to Drive** copies this device's recorded games to a ChessNow folder in the person's own Drive.
- **Restore from Drive** brings games from that folder to this device.

Drive is off by default. Nothing is sent to Google, and no Google script loads, until the person taps Connect.

It works on the website and in the iPhone app. Games are still saved on the device first. Without Drive, or offline, everything works as it does today.

Chosen by the user on 2026-12-23: backup and restore rather than sync, a visible folder, explored lines included, website and iPhone app.

Not included: automatic or background backup, the Android app, Chess.com or pasted games that were only analysed, engine scores, voice games.

## What people see

- Not connected: "Back up your games to your own Google Drive" and **Connect Google Drive**.
- Connected: **Back up**, **Restore**, **Disconnect**, the last backup time, and "3 games not backed up yet". That count needs no network.
- After a backup: "5 backed up, 12 already up to date", plus a line for anything skipped or kept twice.
- Before a restore changes anything, a summary: "3 new games, 2 updated, 1 changed in both places (both versions will be kept)", then **Restore** or **Cancel**. If Drive has games that were deleted on this device, an unticked box offers to bring them back.
- Deleting a game says its Drive copy stays. ChessNow never deletes anything from Drive.

## Rules when copies differ

After each transfer the device remembers, per game and per ChessNow folder, the Drive file's ID and checksum and a hash of the local PGN including explored lines. "Changed" below means changed since then. The folder ID differs per Google account, so connecting another account never mixes the two. Deleting a game leaves a small marker; "deleted here" always means that marker, never just a missing game.

| Situation | Back up | Restore |
| --- | --- | --- |
| Only on this device | Upload | Nothing |
| Only in Drive, new to this device | Nothing | Add |
| Only in Drive, deleted here | Nothing | Only if the box is ticked |
| Same on both | Nothing | Nothing |
| Changed here only | Update the Drive file | Nothing |
| Changed in Drive only | Leave it, say Drive is newer | Update this device |
| Changed in both, or no memory of a transfer and they differ | Keep both | Keep both |
| Backed up before, but its Drive file is gone or in the trash | Upload again as a new file | Nothing |
| Two Drive files with the same game ID | Use the newest; leave the other | Same content: use one. Different: add both |
| Can't be read as a chess game | Skip and name it | Skip and name it |

**Keep both:** this device's version moves to a new game ID, and the Drive version keeps the original ID. On a backup, the moved version is uploaded as its own file. On a restore, the Drive version is added beside it. Neither is overwritten.

The move to a new ID happens in a fixed order: write the new copy, move its lines, reviews and "open game" pointers, clear the old ID's transfer memory, then write or remove the old one. A crash in between leaves a duplicate, never a loss.

**Checks right before writing:** a restore re-reads the local game and a backup re-reads the Drive file's checksum. If either moved since the comparison, the game is treated as changed in both. Google's docs describe no "update only if unchanged" option, so two devices backing up the same game at the same moment could still collide.

**Games already open:** restore writes go through the same save queue as recording, then drop any copy of that game held in memory or in an open review. Otherwise the next move would save the old version over the restored one.

**Interruptions:** each game is transferred and remembered separately, so a dropped connection or full storage leaves finished games finished. The message says how many were done. Running it again continues. Before creating a file, it looks for one with the same game ID, so a lost reply doesn't create a duplicate.

## File format

One PGN file per game in a folder named ChessNow, called for example `Asha Rao vs Ben Cole 2026-12-20.pgn`. Any chess program can open it.

- The normal tags, plus the ones the app already uses (`Description`, `ChessNowAnalysis`, `ChessNowBoard`) and a new `ChessNowId`. The ID is also stored as a private property on the Drive file, so listing doesn't need every file downloaded.
- Explored lines are standard PGN variations. PGN has no place for alternatives after the last move, so those go in a single comment, `{[%line 31. Kf2 Kg7 (31... Kh8)]}`, which ChessNow reads back and other programs show as a comment. Lines are always written in the same order, so unchanged games give unchanged files.
- **Explored lines get their own saved record per game.** Today they exist only inside cached reviews, which are cleared when the engine changes and abandoned when a move is corrected. The record is updated whenever a line is explored, and backup reads it rather than the cache. A missing review never counts as "lines deleted". On first use it is filled from existing reviews.
- After a move correction, lines before the corrected move are kept. Lines after it no longer fit and are dropped, as happens today.
- Opening a review, cached or fresh, adds the record's lines to it. Lines are combined, never replaced: a shared start is merged and the rest branches.
- Moves added past the end of the game by tapping an engine line are treated as an explored line, never as played moves. The app stores them among the played moves today, so this corrects that.
- The scoresheet itself stays main line only. Reading variations back needs a small new parser, because the chess library discards them.
- IDs read from Drive files are untrusted: anything other than letters, digits, `-` and `_` gets a new ID, remembered against that Drive file so it isn't imported twice. If the private property is missing or unreadable, the ID is read from the PGN.

## Sign-in

**Permission:** `drive.file` only. ChessNow can see files it created, not the rest of the Drive. Google lists it as non-sensitive, so no security review is needed.

**Website:** Google's own sign-in script, loaded only when someone taps Connect. It returns an access token and no refresh token. The token is held in memory, never written to storage. Tokens are short-lived (about an hour), and a page reload clears it, so Back up and Restore open Google's window again when needed.

**iPhone:** Google blocks sign-in inside app web views. A small Swift plugin opens Apple's system sign-in sheet (`ASWebAuthenticationSession`) and uses an authorization code with PKCE. iOS clients have no secret. The refresh token stays in the iPhone's Keychain, and only short-lived access tokens reach the JavaScript. No new package. The bundle ID does not change.

- Redirect: the reversed iOS client ID, `com.googleusercontent.apps.<id>:/oauth2redirect`, with a random `state` that is checked on return. Swift exchanges the code for tokens.
- The plugin offers `getToken({ interactive })`, returning a token and its expiry, or `cancelled` / `needsSignIn`; and `signOut()`, which clears the Keychain.
- If Google rejects the refresh token, the Keychain entry is cleared and the page shows Connect again. During Testing this happens every seven days.
- Registration: a subclass of `CAPBridgeViewController` registers the plugin in `capacitorDidLoad()`, and `Main.storyboard` points to that subclass.

**Disconnect** forgets the token on this device. It does not revoke the permission at Google, because Google's docs say revoking affects every client in the project, which would also sign out the person's other devices. The page links to Google's own permissions page for that.

**Android, later:** the shared JavaScript asks one function for a token. The Android app supplies its own through Google's `AuthorizationClient`. Until then the section is hidden there.

Client IDs are public by design and go in the code. If the ID for a platform is blank, the Drive section is hidden, so this can merge before setup is finished.

## Code

- New `client/static/js/drive-backup.js`: comparison rules (plain functions, no network), Drive calls, sign-in, and the section's UI.
- New `client/static/js/game-lines.js`: reads and writes explored lines as PGN variations.
- `club-games.js`: lets the new file read, write and re-ID games, and adds lines to PGN import and export.
- `app.js`: small hooks to save explored lines to the record, add them when a review opens, and keep engine lines out of the played moves.
- `index.html`: one container in My games and one script tag. `style.css`: a few rules in the existing style.
- iPhone: the Swift plugin and view controller subclass, the storyboard change, and project file entries.
- New `client/static/pages/privacy.html`, which Google asks for before the app is verified.

**Website copy to update when this ships.** The site now promises that games stay on the device with no cloud copy (branch `claude/website-features-d3b844`, PR 14, not merged). That stays true by default, because Drive is off until the person connects it. Once Drive works with a real client ID and that branch has merged, these need to mention the option:

- `client/static/index.html`: hero, `#section-local` (the "Stays on your device" and "Uses the internet" lists), the club games note, `#section-questions`, About, the page descriptions and the FAQ structured data.
- `client/static/pages/faq.html`: the questions on sharing, internet use, where games are saved and losing games.

## Tests

Run with Node's built-in test runner, no new packages, with Drive calls faked: every row of the rules table, keep-both in both directions, interrupted transfers and re-IDs, a game open during a restore, a move correction, a cleared review cache, two accounts, expired token, full storage, damaged and hand-edited files, duplicate files, unsafe IDs, and lines surviving a round trip including nested and after the last move. The screen is checked in the browser against the fake.

**Cannot be tested without a real client ID:** Google's sign-in window on web and iPhone, real uploads, and the biggest open question below.

## Biggest risk

A game backed up on the website must be restorable on the iPhone. The two use different client IDs in one Google Cloud project. I found no Google page confirming that `drive.file` lets one see the other's files, and one forum report suggests it might not. The private property holding the game ID has the same doubt. This is the first thing to test once the IDs exist. If it fails, web-to-web and iPhone-to-iPhone still work, and crossing over needs a further design decision, such as having the person pick the folder in Google's file picker.

## What you do in Google Cloud Console

Menu names may differ slightly.

1. Create a project named ChessNow at console.cloud.google.com.
2. APIs & Services, Library: enable **Google Drive API**.
3. Google Auth Platform, Branding: app name ChessNow, your support email, home page `https://chessnow.app`, authorized domain `chessnow.app`.
4. Audience: choose **External**, leave it in **Testing**, and add your Google address as a test user. Testing allows 100 test users, and each approval lasts seven days.
5. Data Access: add only `https://www.googleapis.com/auth/drive.file`.
6. Clients, Create client, **Web application**. Authorized JavaScript origins: `https://chessnow.app`, `http://localhost` and `http://localhost:5180`. No redirect address. Copy the client ID. If a client secret is shown, don't use or share it.
7. Clients, Create client, **iOS**. Bundle ID `com.abhisheknagaraja.chesslens`. Copy the client ID.
8. Put the two client IDs in `CLIENT_IDS` at the top of `client/static/js/drive-backup.js` (`web` and `ios`), or send them to Claude to add. Nothing else from the console is needed.
9. Before everyone can use it: publish the privacy page, verify `chessnow.app` in Google Search Console, then switch Audience to **In production** and submit branding for verification.
