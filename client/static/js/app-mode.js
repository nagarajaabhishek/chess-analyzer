/* ChessNow: is this the iPhone or Android app, or the website?
   Loaded first, in <head>, so text for the other one never flashes up.
   Mark HTML with class "web-only" or "app-only"; style.css hides the wrong one. */

"use strict";

window.IS_APP = !!window.Capacitor?.isNativePlatform?.();
document.documentElement.classList.toggle("is-app", window.IS_APP);
