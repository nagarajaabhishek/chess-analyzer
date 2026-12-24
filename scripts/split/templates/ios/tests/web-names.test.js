"use strict";

// The Swift plugins and the web pages find each other by name. The app still builds
// when a name changes on one side, so check it here.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const read = file => fs.readFileSync(path.join(root, file), "utf8");
const under = (dir, ext) => fs.readdirSync(path.join(root, dir), { recursive: true })
  .filter(f => f.endsWith(ext) && !/(^|\/)(public|build|DerivedData)\//.test(f)).map(f => path.join(dir, f));

test("every Swift plugin is used by a script that index.html loads", () => {
  const plugins = under("ios/App", ".swift").flatMap(f => [...read(f).matchAll(/let jsName = "([^"]+)"/g)].map(m => m[1]));
  assert.ok(plugins.length, "no Swift plugins found");
  const web = "web/client/static";
  const scripts = [...read(`${web}/index.html`).matchAll(/<script src="\/([^"?]+)/g)].map(m => read(`${web}/${m[1]}`)).join("\n");
  for (const name of plugins) assert.match(scripts, new RegExp(`\\b${name}\\b`), `${name} is not used in ${web}`);
});
