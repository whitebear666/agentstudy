import assert from "node:assert/strict";
import test from "node:test";

import { resolveAccountProfile } from "../src/accountProfile.mjs";

const defaults = { common_cuisine: "家常", preferred_time: "30分钟" };

test("saved account profile replaces stale data and fills taste defaults", () => {
  const resolved = resolveAccountProfile({
    account: { display_name: "新用户" },
    tasteProfile: { common_cuisine: "粤菜" },
    favoriteRecipes: ["清蒸鱼"],
  }, true, defaults);

  assert.deepEqual(resolved.account, { display_name: "新用户" });
  assert.deepEqual(resolved.tasteProfile, { common_cuisine: "粤菜", preferred_time: "30分钟" });
  assert.deepEqual(resolved.favoriteRecipes, ["清蒸鱼"]);
  assert.deepEqual(resolved.menuHistory, []);
});

test("a fresh browser can retain its one-time legacy import", () => {
  assert.equal(resolveAccountProfile({}, false, defaults), null);
});

test("a later account with no saved profile starts without the previous account data", () => {
  const resolved = resolveAccountProfile({}, true, defaults);

  assert.deepEqual(resolved.account, {});
  assert.deepEqual(resolved.tasteProfile, defaults);
  assert.deepEqual(resolved.favoriteRecipes, []);
  assert.deepEqual(resolved.menuHistory, []);
});
