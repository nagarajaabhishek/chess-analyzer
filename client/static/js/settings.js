/* ChessNow: the Settings tab on phones and in the apps.
   The computer website keeps these choices on its own pages. Loaded after app.js. */

"use strict";

window.SettingsPage = (() => {
  function say(text) {
    $("settings-player-error").textContent = text;
    $("settings-player-error").classList.toggle("hidden", !text);
  }

  async function show() {
    showView("view-settings");
    window.scrollTo(0, 0);
    say("");
    $("settings-player").value = localStorage.getItem(LAST_USERNAME_KEY) || "";
    $("settings-where").textContent = ClubGames.whereSaved();
    // One Google Drive section, shown here on phones and in My games on computers
    $("settings-drive").append($("drive-backup"));
    window.DriveBackup?.show();
    $("settings-export").disabled = !(await ClubGames.count().catch(() => 0));
  }

  /** Load another player's games, then Home shows them. */
  async function changePlayer(e) {
    e.preventDefault();
    const save = $("settings-player-save");
    if (save.disabled) return;
    say("");
    save.disabled = true;
    save.textContent = "Loading…";
    $("username-input").value = $("settings-player").value.trim();
    await loadGames(); // opens Home when it worked
    save.disabled = false;
    save.textContent = "Load games";
    say($("home-error").textContent);
  }

  $("settings-player-form").addEventListener("submit", changePlayer);
  for (const box of document.querySelectorAll("#view-settings [data-review-button]")) {
    box.checked = ReviewButtons.isOn(box.dataset.reviewButton);
    box.addEventListener("change", () => ReviewButtons.set(box.dataset.reviewButton, box.checked));
  }
  $("settings-export").addEventListener("click", () => ClubGames.exportAll());

  return { show };
})();

if (window.location.hash === "#settings") handleHashRouting(); // the page was reloaded there
