const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

test("the built Electron main bundle has no unresolved relative requires", () => {
  const builtMainPath = path.resolve(__dirname, "..", "..", ".vite", "build", "main.js");
  assert.ok(fs.existsSync(builtMainPath), "Build the Electron main process before running this test.");

  const source = fs.readFileSync(builtMainPath, "utf-8");
  const relativeRequires = Array.from(source.matchAll(/require\(["'](\.\.?\/[^"']+)["']\)/g));

  for (const match of relativeRequires) {
    const requiredPath = path.resolve(path.dirname(builtMainPath), match[1]);
    const candidates = [
      requiredPath,
      `${requiredPath}.js`,
      `${requiredPath}.cjs`,
      path.join(requiredPath, "index.js")
    ];
    assert.ok(
      candidates.some((candidate) => fs.existsSync(candidate)),
      `Built main bundle contains unresolved relative require: ${match[1]}`
    );
  }
});
