/** Pure helpers for the Device Status page (no React, easy to test). */

const FAULT_ROLES = new Set(["trip", "alarm"]);

/** Fixed slots of a standard motor/pump row, so their chips line up in columns. */
export const STANDARD_SLOTS = ["auto", "start", "stop", "run", "trip"];

/** {tripped, running} for one device. */
export const deviceSummary = (device) => {
  const states = device?.states ?? [];
  return {
    tripped: states.some((state) => FAULT_ROLES.has(state.role) && Boolean(state.value)),
    running: states.some((state) => state.role === "run" && Boolean(state.value)),
  };
};

/** Every section of a group, whatever column it sits in. */
export const groupSections = (group) => (group?.columns ?? []).flat();

/** Count tripped and running devices in a group. */
export const groupSummary = (group) =>
  groupSections(group).reduce(
    (totals, section) => {
      (section.devices ?? []).forEach((device) => {
        const summary = deviceSummary(device);
        if (summary.tripped) totals.tripped += 1;
        if (summary.running) totals.running += 1;
      });
      return totals;
    },
    { tripped: 0, running: 0 }
  );

/** With faultsOnly, keep only devices with an active trip/alarm and drop empty sections. */
export const filterSections = (sections, faultsOnly) =>
  faultsOnly
    ? sections
        .map((section) => ({ ...section, devices: section.devices.filter((device) => deviceSummary(device).tripped) }))
        .filter((section) => section.devices.length > 0)
    : sections;

/**
 * Chips of one device row. A device whose states each use a different standard role
 * gets the five fixed slots (empty slot = null); anything else keeps its own order.
 */
export const rowSlots = (device) => {
  const states = device?.states ?? [];
  const roles = states.map((state) => state.role);
  const standard = roles.every((role) => STANDARD_SLOTS.includes(role)) && new Set(roles).size === roles.length;
  if (!standard) return states;
  return STANDARD_SLOTS.map((role) => states.find((state) => state.role === role) ?? null);
};
