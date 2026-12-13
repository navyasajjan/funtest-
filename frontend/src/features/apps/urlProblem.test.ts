import { describe, expect, it } from "vitest";

import { urlProblem } from "./AddAppForm";

describe("urlProblem (mirrors the backend rule)", () => {
  it.each(["https://shop.example.com", "http://localhost:8765", "http://127.0.0.1:3000/app"])("accepts %s", (u) => {
    expect(urlProblem(u)).toBeNull();
  });
  it.each(["http://shop.example.com", "ftp://x.com", "shop.example.com", "https://a:b@x.com", "", "javascript:alert(1)"])(
    "refuses %s", (u) => {
      expect(urlProblem(u)).not.toBeNull();
    });
});
