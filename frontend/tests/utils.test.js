import assert from "node:assert/strict";
import { test } from "node:test";
import { formatFieldName } from "../src/utils/format.js";
import { speechCodeFor } from "../src/utils/speech.js";

test("formatFieldName makes interview field names readable", () => {
  assert.equal(formatFieldName("aggravating_factors"), "Aggravating Factors");
  assert.equal(formatFieldName("onset"), "Onset");
});

test("speechCodeFor maps UI languages and falls back to English (India)", () => {
  assert.equal(speechCodeFor("Hindi"), "hi-IN");
  assert.equal(speechCodeFor("Marathi"), "mr-IN");
  assert.equal(speechCodeFor("Klingon"), "en-IN");
  assert.equal(speechCodeFor(""), "en-IN");
});
