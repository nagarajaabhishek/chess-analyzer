/* ChessNow: is this the iPhone, iPad or Android app, or the website, and how much room is there?
   Loaded first, in <head>, so text and layouts for the other one never flash up.
   Mark HTML with class "web-only" or "app-only"; style.css hides the wrong one. */

"use strict";

window.IS_APP = !!window.Capacitor?.isNativePlatform?.();

/* Two questions, each with its own class on <html> for style.css:
   tabs     the menu bar at the bottom, with the app's Home and Settings. Phones, and the apps at any size.
   stacked  a review with the moves under the board instead of beside it. Phones, and tablets held upright in the apps. */
window.Layout = {
  get tabs() { return window.IS_APP || window.innerWidth <= 900; },
  get stacked() { return window.innerWidth <= 900 || (window.IS_APP && window.innerHeight > window.innerWidth); },
  /** A tablet: lists show their games as cards with a board. */
  get cards() { return this.tabs && window.innerWidth >= 700; },
  apply() {
    const { classList } = document.documentElement;
    classList.toggle("is-app", window.IS_APP);
    classList.toggle("tabs", window.Layout.tabs);
    classList.toggle("stacked", window.Layout.stacked);
    // An iPad app made narrower or wider: the lists draw themselves again
    const { cards } = window.Layout;
    if (cards !== this.hadCards && this.hadCards !== undefined) document.dispatchEvent(new Event("cardschange"));
    this.hadCards = cards;
  },
};

/* The review buttons beside Previous and Next, chosen in Settings. Both are off until then. */
window.ReviewButtons = {
  names: ["ends", "mistakes"],
  isOn: name => localStorage.getItem(`chessnow_button_${name}`) === "1",
  set(name, on) {
    localStorage.setItem(`chessnow_button_${name}`, on ? "1" : "0");
    window.ReviewButtons.apply();
  },
  apply() {
    for (const name of window.ReviewButtons.names)
      document.documentElement.classList.toggle(`show-${name}`, window.ReviewButtons.isOn(name));
  },
};

window.Layout.apply();
window.ReviewButtons.apply();
window.addEventListener("resize", () => window.Layout.apply()); // first, so later listeners measure the new layout
document.addEventListener("DOMContentLoaded", () => window.Layout.apply()); // the width can be wrong this early
