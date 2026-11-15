/** Pure helpers for the Device Status page (no React, easy to test). */

const FAULT_ROLES = new Set(["trip", "alarm"]);

/** {tripped, running} for one device card. */
export const deviceSummary = (device) => {
  const states = device?.states ?? [];
  return {
    tripped: states.some((state) => FAULT_ROLES.has(state.role) && Boolean(state.value)),
    running: states.some((state) => state.role === "run" && Boolean(state.value)),
  };
};

/** Count tripped and running devices in a group ({sections: [...]}). */
export const groupSummary = (group) =>
  (group?.sections ?? []).reduce(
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
