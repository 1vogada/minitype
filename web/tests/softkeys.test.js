import test from "node:test";
import assert from "node:assert/strict";
import { keysBetween } from "../src/ui/softKeys.js";

test("typing, deleting and enter", () => {
  assert.deepEqual(keysBetween("  ", "  a"), ["a"]);
  assert.deepEqual(keysBetween("  the", "  the "), [" "]);
  assert.deepEqual(keysBetween("  the", "  th"), ["BACKSPACE"]);
  assert.deepEqual(keysBetween("  the cat", "  the "), ["BACKSPACE", "BACKSPACE", "BACKSPACE"]);
  assert.deepEqual(keysBetween("a", "a\n"), ["ENTER"]);
  assert.deepEqual(keysBetween("  ", "  hello "), ["h", "e", "l", "l", "o", " "]);   // swiped
});

test("autocorrect doesn't type for you", () => {
  assert.deepEqual(keysBetween("  teh", "  the "), [" "]);
  assert.deepEqual(keysBetween("  teh", "  the"), []);
  assert.deepEqual(keysBetween("  i", "  I"), []);
  assert.deepEqual(keysBetween("  the ", "  the. "), []);      // double space on iOS
});

test("an accent finishing its letter is typing", () => {
  assert.deepEqual(keysBetween("caf´", "café"), ["BACKSPACE", "é"]);
});
