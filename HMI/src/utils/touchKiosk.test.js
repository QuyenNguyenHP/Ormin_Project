import { describe, expect, it } from "vitest";
import { shouldBlockContextMenu } from "./touchKiosk";

const fakeTarget = (editable) => ({ closest: () => (editable ? {} : null) });

describe("touch kiosk context menu", () => {
  it("blocks a touch long-press", () => {
    expect(shouldBlockContextMenu({ pointerType: "touch", target: fakeTarget(false) }, false)).toBe(true);
  });

  it("blocks any context menu on a touch-only screen", () => {
    expect(shouldBlockContextMenu({ pointerType: "", target: fakeTarget(false) }, true)).toBe(true);
  });

  it("keeps the menu inside form fields", () => {
    expect(shouldBlockContextMenu({ pointerType: "touch", target: fakeTarget(true) }, true)).toBe(false);
  });

  it("keeps the mouse context menu on a desktop", () => {
    expect(shouldBlockContextMenu({ pointerType: "mouse", target: fakeTarget(false) }, false)).toBe(false);
  });
});
