"use strict";

// The app's files are plain browser scripts, not modules. Run them in order in one
// fresh sandbox whose `window` is its own global, as the <script> tags do.
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const JS = path.join(__dirname, "..", "static", "js");

module.exports = function load(...files) {
  const context = vm.createContext({ console });
  vm.runInContext("var window = globalThis;", context);
  for (const file of files) {
    vm.runInContext(fs.readFileSync(path.join(JS, file), "utf8"), context, { filename: file });
  }
  return context;
};
