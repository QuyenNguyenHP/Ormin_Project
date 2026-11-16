/**
 * On the touch screen a long press opens Chromium's context menu, and the next tap
 * only closes it, so the HMI feels stuck. Block that menu for touch long-presses
 * (and on touch-only screens), but keep it for a mouse and inside form fields.
 */
const EDITABLE = "input, textarea, [contenteditable='true']";

export const shouldBlockContextMenu = (event, isTouchScreen) => {
  if (typeof event.target?.closest === "function" && event.target.closest(EDITABLE)) return false;
  return event.pointerType === "touch" || isTouchScreen;
};

export const installTouchKioskGuards = (win = window) => {
  const touchOnly = win.matchMedia?.("(hover: none) and (pointer: coarse)");
  const onContextMenu = (event) => {
    if (shouldBlockContextMenu(event, Boolean(touchOnly?.matches))) event.preventDefault();
  };
  win.document.addEventListener("contextmenu", onContextMenu);
  return () => win.document.removeEventListener("contextmenu", onContextMenu);
};
