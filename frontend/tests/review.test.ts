import { describe, expect, it } from "vitest";

import type { Finding } from "@/lib/checks";
import { isShown, neighbor, nextToCheck, shortcut, undoRequest } from "@/lib/review";
import type { Check } from "@/lib/types";

const check = { result: "verified", note: "", person: "", at: "" } as unknown as Check;
const item = (key: string, done = false) => ({ key, check: done ? check : null }) as Finding;
const keys = (items: (Finding | null)[]) => items.map((found) => found?.key ?? null);

describe("nextToCheck", () => {
  const list = [item("a"), item("b", true), item("c"), item(""), item("d")];

  it("goes to the next unchecked one, and then back to the top", () => {
    expect(keys(["a", "c", "d"].map((key) => nextToCheck(list, key, "all")))).toEqual(["c", "d", "a"]);
    expect(nextToCheck(list, "a", "open")?.key).toBe("c");
  });

  it("stays when nothing is left or the list shows checked ones", () => {
    expect(nextToCheck([item("a"), item("b", true)], "a", "all")).toBeNull();
    expect(nextToCheck(list, "b", "done")).toBeNull();
  });

  it("only chooses something that the filter shows", () => {
    for (const show of ["all", "open"] as const) {
      const next = nextToCheck(list, "a", show)!;
      expect(isShown(next, show, undefined)).toBe(true);
    }
  });
});

it("keeps the chosen one in view after its check", () => {
  expect(isShown(item("a", true), "open", "a")).toBe(true);
  expect(isShown(item("a", true), "open", "b")).toBe(false);
  expect(isShown(item("a"), "done", "b")).toBe(false);
  expect(isShown(item(""), "all", undefined)).toBe(true);
  expect(isShown(item(""), "open", undefined)).toBe(false);
});

it("moves up and down, and stops at the ends", () => {
  const list = [item("a"), item("b"), item("c")];
  expect(keys([neighbor(list, "b", 1), neighbor(list, "b", -1), neighbor(list, "c", 1)])).toEqual(["c", "a", null]);
  expect(neighbor(list, undefined, 1)?.key).toBe("a");
  expect(neighbor([], "a", 1)).toBeNull();
});

it("undoes a check by bringing back the one before", () => {
  expect(undoRequest(null)).toEqual({ method: "DELETE" });
  const before = { result: "wrong", note: "It says 2 million" } as Check;
  const request = undoRequest(before);
  expect(request.method).toBe("PUT");
  expect(JSON.parse(String(request.body))).toEqual({ result: "wrong", note: "It says 2 million" });
});

describe("shortcut", () => {
  const press = (key: string, change = {}) =>
    shortcut({
      key,
      ctrlKey: false,
      metaKey: false,
      altKey: false,
      repeat: false,
      defaultPrevented: false,
      target: null,
      ...change,
    });

  it("knows its keys, also with caps lock", () => {
    expect(["j", "K", "v", "x", "u", "r", "z", "toString"].map((key) => press(key))).toEqual([
      "next",
      "previous",
      "verify",
      "wrong",
      "reopen",
      "reopen",
      null,
      null,
    ]);
  });

  it("leaves typing and browser shortcuts alone", () => {
    for (const tagName of ["INPUT", "TEXTAREA", "SELECT"]) expect(press("v", { target: { tagName } })).toBeNull();
    expect(press("v", { target: { tagName: "DIV", isContentEditable: true } })).toBeNull();
    expect(press("v", { target: { tagName: "BUTTON" } })).toBe("verify");
    for (const key of ["ctrlKey", "metaKey", "altKey"]) expect(press("r", { [key]: true })).toBeNull();
  });

  it("does not check many rules while a key is held", () => {
    expect(press("v", { repeat: true })).toBeNull();
    expect(press("j", { repeat: true })).toBe("next");
  });
});
