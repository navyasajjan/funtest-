import { describe, expect, it } from "vitest";

import { SLUG_RE, slugify } from "./slugify";

describe("slugify", () => {
  it.each([
    ["YuppTV Web (staging)", "yupptv-web-staging"],
    ["  Shop   demo  ", "shop-demo"],
    ["Café Ünïcode", "cafe-unicode"],
    ["---", ""],
    ["a".repeat(59) + " b", "a".repeat(59)], // cut at 60 must not leave a trailing dash
  ])("%s → %s", (name, slug) => {
    expect(slugify(name)).toBe(slug);
  });

  it("every non-empty result passes the backend rule", () => {
    for (const n of ["Hello World!", "x--y", "12 Monkeys", "ÀÉÎ õü"]) {
      expect(slugify(n)).toMatch(SLUG_RE);
    }
  });
});
