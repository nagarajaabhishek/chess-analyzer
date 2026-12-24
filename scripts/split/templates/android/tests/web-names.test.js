"use strict";

// MainActivity calls this function in the web pages. The app still builds when it is
// renamed or no longer loaded, and Back then always leaves the app. So check it here.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const read = file => fs.readFileSync(path.join(__dirname, "..", file), "utf8");

test("the Back function MainActivity calls is defined by a script that index.html loads", () => {
  const activity = read("android/app/src/main/java/com/abhisheknagaraja/chesslens/MainActivity.java");
  const [, name] = activity.match(/window\.(\w+)\(\)/) || [];
  assert.ok(name, "MainActivity no longer calls a window function");
  const web = "web/client/static";
  const scripts = [...read(`${web}/index.html`).matchAll(/<script src="\/([^"?]+)/g)].map(m => read(`${web}/${m[1]}`));
  assert.ok(scripts.some(s => s.includes(`window.${name} =`)), `window.${name} is not defined in ${web}`);
});
