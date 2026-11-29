/**
 * Vertical exaggeration of the terrain. Latvia is flat (highest point about 312 m), so
 * relief is exaggerated by default; the UI always shows the factor ("Reljefs ×N") so nobody
 * mistakes it for real scale.
 */
export const RELIEF = { min: 1, max: 10, step: 1, default: 3 } as const;

export function clampRelief(value: number): number {
  if (!Number.isFinite(value)) return RELIEF.default;
  return Math.min(RELIEF.max, Math.max(RELIEF.min, Math.round(value / RELIEF.step) * RELIEF.step));
}

/** Hillshade strength that grows with the exaggeration, so flat terrain still reads from above. */
export function hillshadeFor(factor: number): number {
  return Math.round((0.15 + 0.05 * (clampRelief(factor) - 1)) * 100) / 100;
}
