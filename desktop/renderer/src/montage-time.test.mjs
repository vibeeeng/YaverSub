import test from "node:test";
import assert from "node:assert/strict";
import {
  formatHumanTime,
  millisecondsToTimeFields,
  timeFieldsToMilliseconds
} from "./montage-time.mjs";


test("converts minutes and decimal seconds to milliseconds", () => {
  assert.equal(timeFieldsToMilliseconds("1", "12,5"), 72_500);
  assert.equal(timeFieldsToMilliseconds("0", "12.5"), 12_500);
});


test("splits player time into minute and second fields", () => {
  assert.deepEqual(millisecondsToTimeFields(72_500), {
    minutes: "1",
    seconds: "12.5"
  });
});


test("rejects invalid field values", () => {
  const invalidValues = [
    ["-1", "0"],
    ["1,5", "0"],
    ["0", "-1"],
    ["0", "60"],
    ["0", "1,2345"]
  ];
  for (const values of invalidValues) {
    assert.ok(Number.isNaN(timeFieldsToMilliseconds(...values)));
  }
});


test("formats timeline time for display", () => {
  assert.equal(formatHumanTime(72_500), "1 min 12.5 sec");
  assert.equal(formatHumanTime(20_000), "0 min 20 sec");
});
