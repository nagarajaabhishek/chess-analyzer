/* ChessNow: the Android Back button and gesture.
   Called by MainActivity.java. Returns true when Back was used inside the app,
   false on the home screen, where Android then leaves the app.
   Loaded after app.js and uses its helpers. Never called on iPhone or the web. */

"use strict";

window.handleAndroidBack = () => {
  const visible = id => !!$(id) && !$(id).classList.contains("hidden");
  const go = hash => { window.location.hash = hash; return true; };

  // Open sheets first
  if (visible("promotion-picker")) { closePromotionPicker(null); return true; }
  if (visible("share-sheet")) { $("share-close").click(); return true; }
  if (visible("import-sheet")) { $("import-close").click(); return true; }
  if (visible("feedback-sheet")) { $("feedback-close").click(); return true; }
  if (visible("auth-overlay")) { $("btn-cancel-auth").click(); return true; }
  if (document.body.classList.contains("nav-drawer-open")) { closeNavDrawer(); return true; }

  // Then up one screen, the same way the on-screen back buttons go
  switch (window.location.hash) {
    case "":
    case "#home":
      return false;
    case "#record":
      $(visible("rec-form") ? "rec-form-cancel" : "rec-back").click();
      return true;
    case "#review":
      leaveAnalysisToGames();
      return true;
    case "#faq":
    case "#about":
    case "#accessibility":
    case "#blindfold-chess":
    case "#voice-commands":
      return go(pageParent());
    default:
      return go("home");
  }
};
