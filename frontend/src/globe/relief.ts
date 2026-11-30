/**
 * Vertical exaggeration of the terrain. Latvia is flat (highest point about 312 m): even ×10
 * barely shows, so the owner chose ×50 as the default and up to ×100. The UI always shows the
 * factor ("Reljefs ×N") so nobody mistakes it for real scale.
 */
export const RELIEF = { min: 1, max: 100, step: 1, default: 50 } as const;

export function clampRelief(value: number): number {
  if (!Number.isFinite(value)) return RELIEF.default;
  return Math.min(RELIEF.max, Math.max(RELIEF.min, Math.round(value / RELIEF.step) * RELIEF.step));
}

/**
 * Hillshade strength that grows with the exaggeration, so flat terrain still reads from above:
 * 0.15 at ×1, rising with the logarithm of the factor to 1 (MapLibre's maximum) at ×100.
 */
export function hillshadeFor(factor: number): number {
  const strength = 0.15 + (0.85 * Math.log10(clampRelief(factor))) / 2;
  return Math.round(Math.min(1, strength) * 100) / 100;
}
