import test from "node:test";
import assert from "node:assert/strict";
import {
  formatHumanTime,
  millisecondsToTimeFields,
  timeFieldsToMilliseconds
} from "./montage-time.mjs";


test("dakika ve ondalikli saniyeyi milisaniyeye donusturur", () => {
  assert.equal(timeFieldsToMilliseconds("1", "12,5"), 72_500);
  assert.equal(timeFieldsToMilliseconds("0", "12.5"), 12_500);
});


test("oynatici zamanini dakika ve saniye alanlarina ayirir", () => {
  assert.deepEqual(millisecondsToTimeFields(72_500), {
    minutes: "1",
    seconds: "12,5"
  });
});


test("gecersiz alan degerlerini reddeder", () => {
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


test("timeline zamanini okunabilir gosterir", () => {
  assert.equal(formatHumanTime(72_500), "1 dk 12,5 sn");
  assert.equal(formatHumanTime(20_000), "0 dk 20 sn");
});
