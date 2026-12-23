"use strict";

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const read = file => fs.readFileSync(path.join(__dirname, "..", file), "utf8");

// The iOS app is built from the Swift pins, not from node_modules. An npm update
// alone leaves the shipped app on the old Capacitor.
test("the iOS project uses the Capacitor version npm installs", () => {
  const { version } = JSON.parse(read("package-lock.json")).packages["node_modules/@capacitor/ios"];
  const hint = "run `npx cap sync ios` in client/, open the project in Xcode once, and commit both files";
  const pin = read("ios/App/CapApp-SPM/Package.swift").match(/capacitor-swift-pm\.git", exact: "([^"]+)"/);
  assert.equal(pin?.[1], version, hint);
  const resolved = JSON.parse(read("ios/App/App.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved"));
  assert.equal(resolved.pins.find(p => p.identity === "capacitor-swift-pm")?.state.version, version, hint);
});
