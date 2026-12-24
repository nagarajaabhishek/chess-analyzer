# Android sizes compared with iPhone

Audited 2026-12-24, before any change. Findings 1 to 3 were fixed the same day, after the repository split; see [What was changed](#what-was-changed). Findings 4 and 5 are open.

**Cause:** every size on the phone screens is fixed, so buttons and sections are exactly as big on every phone. On a smaller screen the same sizes take up more of it. The code is the same on Android and iPhone.

Home page, as a share of the usable screen (below the status bar):

| Part | Fixed size | Small Android (360 × 640) | Tall, narrow Android (360 × 800) | Large Android (448 × 997) | iPhone (402 × 874) |
| --- | --- | --- | --- | --- | --- |
| "Continue review" card, height | 158 | 27% | 21% | 17% | 19% |
| Rating card, width | 104 | 29% | 29% | 23% | 26% |
| Rating card, height | 103 | 17% | 14% | 11% | 13% |
| Game row, height | 64 | 11% | 9% | 7% | 8% |
| "Record a game" bar, height | 73 | 12% | 10% | 8% | 9% |
| Menu bar, height | 56 | 9% | 7% | 6% | 7% |
| Games fully visible without scrolling | | 0 | 2 | 5 | 3 |

Measured in a browser at these sizes, allowing 48 to 62 for the system bars. The small and large sizes were also opened on Android emulators. No real Android phone was tested.

## Findings, most noticeable first

1. **Small phones feel oversized.** With "Continue review" showing, no whole game fits on the home page at 360 × 640.
2. **"Record a game" and the menu bar are heavy.** Together they cover a fifth of a small screen, before Android's own bar.
3. **Rating cards show three and a sliver** at 360 wide, against three and a half on iPhone, so it is less clear that they scroll.
4. **Large phones look sparse.** At 448 wide nothing grows, so there is more empty space than on iPhone.
5. **The text font can change.** Inter is downloaded from Google when the app opens. On the first start, or offline, Android shows Roboto instead, with different text widths. Including the font in the app would fix this on both phones, and suits an app that works locally.

No page scrolls sideways at 360 wide.

## What was changed

Below 380 wide, the home page and menu bar are smaller, and everything to tap there is still at least 40 high. The rule is in `client/static/style.css`, so it also reaches small iPhones (375 wide). From 380 wide up, nothing changes.

At 360 × 640, usable height 592:

| Part | Before | After |
| --- | --- | --- |
| "Continue review" card, height | 158 | 130 |
| Rating card, width × height | 104 × 103 | 92 × 87 |
| Game row, height | 64 | 56 |
| "Record a game" bar, height | 73 | 61 |
| Menu bar, height | 56 | 50 |
| Games fully visible without scrolling | 0 | 2 |

At 360 × 800, four games are fully visible instead of two. Checked on the small Android emulator and in a browser, not on a real phone.
