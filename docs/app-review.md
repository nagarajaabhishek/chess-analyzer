# ChessNow phone apps: critical review

Reviewed 2026-12-24. Review only: no app code was changed.

**Update, 24 December 2026:** changes 1 to 5 in the ranked list are now made in `client/static`, one commit each. They were checked on a small Android emulator (360x640) and an iPhone SE simulator. The rest of this report describes the apps before those changes.

**Still open, Android:** in a review, the emulator (Android 16, WebView 133) draws parts of the board a second time, at 412 px width over the player and best-line rows. It happens with and without these changes. The same review is clean in Chrome 133 on that emulator, and clean in the app with `--disable-gpu-rasterization`, so the fault is in how the emulator's web view draws with its graphics chip, not in the page. That makes a real phone unlikely to show it, but none was available to confirm. Check one before a release.

## 1. Verdict

**The chess part is good enough for a real app. Everything around it is still a website.** Recording a game, analyzing it offline and stepping through mistakes work well on both phones.

- **Fewer screens, not more.** Today there are 15 screens and 7 sheets or overlays. Six screens should go or be merged: Analyze, Compare, voice games, FAQ, Voice Guide and Accessibility. The main missing one is Settings.
- **One tab too many.** Analyze is mostly a copy of Home. Use four tabs: **Home, My games, Play, Settings**.
- **The Play tab doesn't work in either app.** The code removes its "Call Thara" button, and signing in and challenging a friend can't reach any server. Only the phone number works.
- **"Local and private" is not quite true.** Every start loads a font from Google and a photo from Unsplash. Opening a review loads board pictures from Chess.com.
- **Don't rewrite the screens natively.** Keep the shared screens, fix them, and add small native pieces. The exception is talking to Thara inside the app, if you want it: that needs native code.

iPhone and Android should have the same four tabs. They should differ in how you go back, where the main button sits, and how dialogs look.

## 2. What was tested

Both apps were built from this branch, which includes the size fix for narrow phones that the published apps lack.

| Device | Used for |
| --- | --- |
| iPhone SE, 375 × 667, iOS 27 simulator | First launch, tabs, recording, sharing, back swipe, largest text, screen-reader labels |
| iPhone 18 Pro simulator, with its existing saved games | Returning user, review, a widget link |
| iPad Pro 13-inch simulator | First screen only |
| Android 16 emulator, 360 × 640 | Every screen, returning user, Back, offline (also first launch), text at 150%, long names |

Evidence labels: **[seen]** in the running app, **[measured]** in the running app, **[code]** read in the source, not seen running.

**Not tested:**

- A real iPhone or Android phone, so also touch feel, speed, heat and battery
- Real phone calls to Thara, and sign-in against a working server
- VoiceOver and TalkBack switched on (only the labels they would read, on iPhone)
- Widgets placed on a Home Screen (only that a widget link opens the right review)
- Google Drive backup, which is hidden because its Google IDs are empty
- Sending feedback, importing a file, the promotion picker, landscape, foldables, Android tablets
- Store review. Rules are quoted from the stores' own pages, but no submission was made

## 3. Proposed screen map

### Both phones

```text
Home
├── First launch: "Load my Chess.com games", "Record a game", "Import a PGN"
├── Later: Continue review, ratings, recent games, Record a game
├── Last 20 games (statistics)
└── Review
My games
├── Search, New game, Import (then "Review now")
└── Scoresheet → Finish game → Review
Play
└── Call Thara: number, call button, what you can say
Settings
├── Chess.com player, analysis depth, board
├── Backup and export
└── Help, send feedback, privacy, about and licences
```

### Where they should differ

| | iPhone | Android |
| --- | --- | --- |
| Going back | Swipe from the left edge, plus a "‹ My games" button at top left | System Back, which must also close every sheet. A plain arrow at top left |
| New game | "+" at top right of My games | Floating button at bottom right of My games |
| Sheets | Drag down to close, no "Close" button at the bottom | Drag down or Back to close |
| Delete a game | Swipe the row | Delete, then a short "Undo" message |
| Home Screen | Four widgets exist: keep | None. Add long-press shortcuts first, widgets later |
| System look | Set the app to dark, so keyboard and share sheet match | App dialogs are already dark. Keyboard and share sheet follow the phone |

## 4. Every current screen

"Shared" means `client/static` in this repository. "iPhone" and "Android" mean native code in those repositories.

### Screens

| Screen | How you get there | Decision | Why | Where |
| --- | --- | --- | --- | --- |
| **Home**, first launch | App start | **Change** | Shows the same two cards as Analyze and never says what ChessNow does. The biggest button is "Record a game", with nothing on what it means [seen] | Shared |
| **Home**, returning | App start | **Keep, small changes** | Clear and useful, and works offline from saved data. Its accuracy figures disagree with the review (section 5) [seen] | Shared |
| **Analyze** | Tab, or the player's name on Home | **Merge** into Home and Settings | Same cards as first-launch Home. Later it repeats "Continue review" as well. Its PGN box duplicates Import in My games [seen] | Shared |
| **My games** | Tab | **Keep, change** | Good empty state. Long names hide the opponent completely: "Maximiliana Featherstonehau…" [seen] | Shared |
| **New game form** | Record a game, New game, widget | **Change** | Return in the White field starts the game instead of moving to Black [seen]. Offer your own name and recent opponents | Shared |
| **Scoresheet** (recording) | After the form, or a row in My games | **Keep, change** | Rightly hides the tabs and engine. With two long names at 360 × 640 the move list is fully covered by the buttons [seen] | Shared |
| **Analysis running** | Tapping a game | **Keep** | Shows the game, progress and time left. 47 moves took about 30 seconds on the emulator [measured]. Says "runs in your browser" | Shared |
| **Review** | Home, or the Analysis switch | **Keep, fix first** | The best screen. On small phones the explanation is covered (section 5) | Shared |
| **Your stats** | "Your stats" on Home | **Keep, simplify** | Only covers 20 games, and shows items like "daily 20 (50%)". No back button. Rename it "Last 20 games" and drop Time Controls and How Games End [seen] | Shared |
| **Play** | Tab | **Replace** | "Under construction", a Call Thara card with no call button, and a friend challenge that can't work [seen] [code] | Shared |
| **Your voice games** | Link on Play | **Remove for now** | Opens a sign-in that always fails in the apps [seen] | Shared |
| **FAQ, Voice Guide, Accessibility** | More, or a link in the text | **Merge** | Three website articles. Make one short Help page, and move "what you can say" to Play | Shared |
| **Compare** | More | **Remove from the apps** | A sales page for people who already have the app. On iPhone it has no tabs and no back; only the logo leads out [seen] | Shared |
| **About** | More | **Move** to Settings | Says there is no App Store or Google Play version, inside the app [seen] [code] | Shared |

### Sheets, overlays and widgets

| Item | Decision | Why | Where |
| --- | --- | --- | --- |
| **Menu bar** | **Keep, four tabs** | Right pattern for both phones *(earlier decision: bottom bar, which I agree with)* | Shared |
| **More sheet** | **Replace** with Settings | Five website links and no settings. Apple also advises limiting a More tab | Shared |
| **Export** | **Keep, simplify** | Opens the real system share sheet. Put "Save to My games" on the review itself: it isn't an export | Shared |
| **Import** | **Keep, fix** | On Android, Back changes the page behind it and leaves the sheet open [seen] | Shared |
| **Send feedback** | **Keep**, move to Settings | Clear about what is sent. Has the same Back fault [code] | Shared |
| **Choose a promotion piece** | **Keep** | Needed. Not opened in this review | Shared |
| **Sign in by phone number** | **Remove from the apps for now** | Always answers "The ChessNow server isn't answering", even online. Promises to "save, sync", which contradicts "no account" [seen] | Shared |
| **Voice call overlay** | **Remove from the apps for now** | Can't be reached in the apps [code] | Shared |
| **Delete and other alerts** | **Change** | Plain browser dialogs with "OK". Use "Delete" and "Cancel" [seen on Android] | Shared |
| **iPhone widgets** (four) | **Keep** | The most app-like part of ChessNow | iPhone |
| **Landing page and footer** | **Never show in the apps** | Hidden on phones, but the iPad app opens on it [seen] | Shared |

## 5. The most important findings

**1. On small phones the review hides its own explanation.** "Next mistake" jumps to the mistake, but the text saying what was wrong sits behind the bottom buttons. At 360 × 640 the text starts at 516 and the buttons at 522 [measured]. Flip, Best, Retry and Export are hidden too. The iPhone 18 Pro has room for the text.

**2. Play can't work in the apps.** A comment in `voice-call.js` says the app has no server address, so the call buttons are removed. Every other server request goes to the app itself: asking for `/api/config` returned the app's own home page [measured]. Updating the live server won't fix this. Feedback is the exception, because it uses the full chessnow.app address.

Android has a second gap: its web view has no speech output [measured], and the app doesn't ask for the microphone [code]. The iPhone app has no microphone or speech permission text either [code].

**3. Three outside companies are contacted in normal use.** The app loaded a font from Google, a background photo from Unsplash, and wooden board pictures from Chess.com [measured]. This has three costs:

- It weakens the privacy promise.
- The app looks different on a first offline start: other font, no photo [seen].
- The style file calls the board pictures "from Chess.com". I found no sign of permission to use them. Replace them with ChessNow's own.

**4. Android Back is unreliable with sheets.** With Import open, one Back press moved the page behind it to Home and left the sheet on top [seen]. `android-back.js` handles Export, promotion, sign-in and More, but not Import or Feedback.

**5. iPhone has no back swipe.** Swiping from the left edge did nothing on Play and Compare [seen]. This is probably the first thing an iPhone user will notice.

**6. The board is invisible to screen readers.** The iPhone's accessibility list contains only the letters and numbers at the edge of the board, not a single piece [seen]. For an app that promotes chess without sight, this is a serious gap. Quick, Normal and Deep also don't say which is chosen.

**7. Text size is wrong in opposite ways.** The iPhone app ignores the setting completely, even at a very large size [seen]. Android follows it, but at 150% "New game" runs off the screen, tab names touch, and the scoresheet buttons cover the board [seen]. Pinch zoom is also switched off.

**8. The same game shows two accuracies.** Home said 82.7% and the review said 91.3% for the same player [seen]. Home shows Chess.com's figure without saying so.

**9. "No cloud copy" may be untrue on iPhone.** Games are stored in the app's Documents folder, and nothing excludes them from iCloud Backup [code]. Apple normally includes that folder if the owner has backup on. Android does exclude them [code]. I didn't test a backup.

**10. The iPad app is the website.** The build supports iPad, and iPad Pro opened on the marketing page, with its header under the clock [seen]. It says to open ChessNow "in your phone's browser".

## 6. What makes it feel like a website

| Area | iPhone | Android | Fix belongs in |
| --- | --- | --- | --- |
| Going back | No swipe. Boxed "← Back" even on Play, which is a main tab | Works, except for two sheets. No preview animation, because the app always takes over Back [code] | Shared, then small native parts |
| Moving between screens | Instant swap, with no sense of going deeper | Same | Shared |
| Sheets | No drag to close | Same | Shared |
| Vibration | None on moves or mistakes [code] | None [code] | Shared, plus one plugin in each app |
| Sharing | Real share sheet: good | Real share sheet: good | Nothing needed |
| Opening a `.pgn` from Mail or Files | ChessNow isn't offered [code] | ChessNow isn't offered [code] | iPhone and Android |
| Light and dark | Always dark, but with a white keyboard and light share sheet | Always dark, with dark dialogs | iPhone: one setting |
| Status bar | The board scrolls under the clock | Fine | Shared |
| Screen staying on while recording | Not handled [code] | Not handled [code] | Shared or a plugin |
| Notifications | None | None | Nothing: no feature needs them yet |
| Offline | Not tested | Recording, reviews and saved games work | Bundle the font and pictures |
| Settings | None | None | Shared |
| Website wording | "Runs in your browser", "Load Games", "Upload", "Play Lobby", "build the iPhone app" | Same | Shared |

A dark-only design is a fair choice. A light theme isn't worth doing now.

### What the platform guides say

- [Apple on tab bars](https://developer.apple.com/design/human-interface-guidelines/tab-bars): tabs are for moving between sections, not for actions, and a More tab makes things harder to find. So "Record a game" is rightly not a tab, and More should go.
- [Material on navigation bars](https://m3.material.io/components/navigation-bar/guidelines): three to five fixed destinations. Four fits.
- [Android 16](https://developer.android.com/about/versions/16/behavior-changes-16): the preview animation for Back is on by default for apps built for it.
- [Apple's review rules](https://developer.apple.com/app-store/review/guidelines/): an app should be more than a repackaged website, and needs a privacy policy that is easy to find inside the app. Recording, offline analysis and widgets help. A broken Play tab and pages about browsers hurt.

## 7. Missing screens

**Needed**

1. **Settings.** Analysis depth is on Analyze, the Chess.com player is a small name on Home, and export is under a list of games.
2. **A real first launch.** One screen with three choices, not a slideshow.
3. **Finish game.** Result, then "Review now" or "Later". Today the result is a small menu below the board.
4. **Privacy policy.** The only privacy page covers Google Drive backup, and nothing in the app links to it.
5. **Licences.** ChessNow and Stockfish are under the GPL. About names the licence, but there is no licence page in the app.

**Later**

- Set up a position, already high priority in `analysis-board-feature-list.md`
- Practise your own mistakes: the saved reviews already hold what this needs

**Not needed:** friends, a second game history, games in progress on Home *(all earlier decisions that I agree with)*, accounts, notifications, a tour. The "Challenge a Friend" card on Play goes against the no-friends decision.

## 8. Should any screen be native?

| Part | Native? | Cost |
| --- | --- | --- |
| Board, review, scoresheet, lists | **No** | Large. Two new versions of the most complex code, and every later fix made three times |
| Tab bar and page transitions | **Not yet** | Medium in each app. It would feel better, but shared screens and native tabs must stay in step. Try the shared fixes first |
| Back swipe, dark setting, vibration, opening `.pgn` files | **Yes** | Small pieces beside the shared screens |
| Android widgets | **Later** | Medium. Separate from the iPhone ones |
| Talking to Thara inside the app | **Yes, if you want it** | Large: a server address, sign-in, microphone and speech code for each phone |

Shared screens will never feel fully native. That is acceptable here, because people spend their time on the board, which every chess app draws itself.

## 9. Ranked changes

Size: **S** is a few edits in one place, **M** is one screen or one native piece, **L** is several screens or both apps.

| # | Change | Size | Where |
| --- | --- | --- | --- |
| 1 | Keep the review's explanation visible above the buttons on small phones | M | Shared |
| 2 | Include the font, background and ChessNow's own board pictures in the app | S | Shared |
| 3 | Make Android Back close Import and Feedback | S | Shared |
| 4 | Make Play an honest "Call Thara" page. Remove sign-in, challenges and voice games from the apps | S | Shared |
| 5 | Remove Compare from the apps and correct the website wording | S | Shared |
| 6 | Four tabs: merge Analyze into Home and Settings, and replace More | L | Shared |
| 7 | Back swipe on iPhone, and one consistent back button | M | iPhone and shared |
| 8 | Let screen readers read the board and make moves | L | Shared |
| 9 | Follow the iPhone text size, and fix Android layouts at 150% | M | Shared |
| 10 | Better recording: Return goes to the next field, recent names, visible moves, Finish game, screen stays on | M | Shared, maybe a plugin |
| 11 | Privacy policy and licences in the app, and correct the iPhone backup wording | S | Shared |
| 12 | Label or remove Chess.com's accuracy on Home | S | Shared |
| 13 | iPad: switch off support, or always show the app screens | S | iPhone or shared |
| 14 | iPhone dark setting, and vibration on both phones | S | iPhone, Android, shared |
| 15 | Open `.pgn` files from other apps | M | iPhone and Android |

Changes 1 to 5 fix things that are broken or untrue, so do them before any new design. Change 11 is also needed before a store release.

## 10. Decisions for the owner

Decided by the owner on 24 December 2026.

| Question | Decision |
| --- | --- |
| Replace the Analyze tab and More with Settings? | **Yes, four tabs:** Home, My games, Play, Settings. Analyze merges into Home. Settings holds the Chess.com player, analysis depth, backup, help and feedback. Phones and apps only |
| Should Play stay a main tab while only the phone call works? | **Stays**, as a simple call page. The owner was told it stays unless they object, and has not answered it separately |
| Support iPad in the first release? | **No**, iPhone only for the first App Store release |
| Should games be included in the phone's own backup? | **Yes on both**, explained in plain words. This relaxes the earlier "everything on the device" rule |
| Build talking to Thara inside the app? | **Not yet** |
