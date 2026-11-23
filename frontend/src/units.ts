// Mirrors backend/app/geometry/units.py. Internal unit: millimetre.
import type { Units } from "./types";

export const MM_PER_INCH = 25.4;
export const MM_PER_FOOT = 304.8;
export const SQFT_PER_M2 = 10.763910416709722;

export function formatLength(mm: number, units: Units): string {
  if (units === "ft-in") {
    const sign = mm < 0 ? "-" : "";
    const totalIn = Math.abs(mm) / MM_PER_INCH;
    let feet = Math.floor(totalIn / 12);
    let inches = Math.round((totalIn - feet * 12) * 2) / 2;
    if (inches >= 12) { feet += 1; inches = 0; }
    return `${sign}${feet}'-${inches}"`;
  }
  return (mm / 1000).toFixed(2);
}

export function formatArea(mm2: number, units: Units): string {
  const m2 = mm2 / 1e6;
  return units === "ft-in" ? `${(m2 * SQFT_PER_M2).toFixed(1)} sq ft` : `${m2.toFixed(2)} m²`;
}

const FT_IN = /^\s*(-?\d+(?:\.\d+)?)\s*(?:'|ft|feet|foot)\s*-?\s*(?:(\d+(?:\.\d+)?)\s*(?:"|in|inch|inches)?)?\s*$/i;
const IN = /^\s*(-?\d+(?:\.\d+)?)\s*(?:"|in|inch|inches)\s*$/i;
const METRIC = /^\s*(-?\d+(?:\.\d+)?)\s*(mm|cm|m)?\s*$/i;

/** Parse "12'6\"", "12 ft 6 in", "3.6 m", "3600mm". A bare number uses the display units. */
export function parseLength(text: string, units: Units): number {
  let m = FT_IN.exec(text);
  if (m) return parseFloat(m[1]) * MM_PER_FOOT + parseFloat(m[2] ?? "0") * MM_PER_INCH;
  m = IN.exec(text);
  if (m) return parseFloat(m[1]) * MM_PER_INCH;
  m = METRIC.exec(text);
  if (m) {
    const v = parseFloat(m[1]);
    const u = (m[2] ?? "").toLowerCase();
    if (u === "mm") return v;
    if (u === "cm") return v * 10;
    if (u === "m") return v * 1000;
    return units === "ft-in" ? v * MM_PER_FOOT : v * 1000;
  }
  throw new Error(`Cannot read "${text}" as a length`);
}

export function snapModule(units: Units): number {
  return units === "ft-in" ? 3 * MM_PER_INCH : 50;
}

export function snap(v: number, module: number): number {
  return Math.round(v / module) * module;
}
