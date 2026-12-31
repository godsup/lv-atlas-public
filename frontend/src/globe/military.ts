import type { FeatureCollection, Point } from "geojson";
import type { Contact, MilitaryKind } from "../api/military.ts";
import { pointInside } from "./bounds.ts";
import type { Bounds } from "./types.ts";

/** Military planes and ships on the globe, as plain logic (tested without WebGL). */

export const MILITARY_KINDS: readonly MilitaryKind[] = ["aircraft", "ships"];

export const MILITARY_COLORS: Record<MilitaryKind, string> = {
  aircraft: "#6fe3ff",
  ships: "#c9f26b",
};

export const militarySource = (kind: MilitaryKind) => `military-${kind}`;
export const militaryLayer = (kind: MilitaryKind) => `military-${kind}-icons`;
export const militaryRing = (kind: MilitaryKind) => `military-${kind}-selected`;
/** The icon for a known heading, and a plain diamond when the direction isn't known. */
export const militaryIcon = (kind: MilitaryKind, directed: boolean) =>
  `military-${kind}-${directed ? "directed" : "still"}`;

/** Silhouettes seen from above, nose or bow up, in a 24 by 24 box. */
export const ICON_PATHS: Record<MilitaryKind | "still", string> = {
  aircraft:
    "M12 1.5 C13 1.5 13.6 3 13.6 5 L13.6 8.6 L22.5 14 L22.5 16.4 L13.6 13.8 L13.3 18.6 L16.4 21 L16.4 22.7 L12 21.5 L7.6 22.7 L7.6 21 L10.7 18.6 L10.4 13.8 L1.5 16.4 L1.5 14 L10.4 8.6 L10.4 5 C10.4 3 11 1.5 12 1.5 Z",
  ships: "M12 1.5 C15 5 16.3 8.5 16.3 12 L15.6 22 L8.4 22 L7.7 12 C7.7 8.5 9 5 12 1.5 Z",
  still: "M12 4 L20 12 L12 20 L4 12 Z",
};

export interface ContactProperties {
  id: string;
  icon: string;
  heading: number;
  label: string;
}

export function contactFeatures(
  kind: MilitaryKind,
  contacts: Contact[],
): FeatureCollection<Point, ContactProperties> {
  return {
    type: "FeatureCollection",
    features: contacts.map((contact) => ({
      type: "Feature",
      geometry: { type: "Point", coordinates: [contact.lon, contact.lat] },
      properties: {
        id: contact.id,
        icon: militaryIcon(kind, contact.heading !== null),
        heading: contact.heading ?? 0,
        label: contact.name ?? contact.registration ?? "",
      },
    })),
  };
}

/** The contacts on screen, in a steady order: by name, the nameless last. */
export function contactsInView(contacts: Contact[], bounds: Bounds | null): Contact[] {
  const key = (contact: Contact) => contact.name ?? contact.registration ?? "\uffff";
  return contacts
    .filter((contact) => !bounds || pointInside([contact.lon, contact.lat], bounds))
    .sort((a, b) => key(a).localeCompare(key(b)) || a.id.localeCompare(b.id));
}

/** Names for common military types by ICAO code; others show the code itself. */
const TYPE_NAMES: Record<string, string> = {
  A109: "AW109",
  A139: "AW139",
  A332: "Airbus A330 (MRTT)",
  A400: "Airbus A400M Atlas",
  B52: "B-52 Stratofortress",
  C130: "C-130 Hercules",
  C17: "C-17 Globemaster III",
  C27J: "C-27J Spartan",
  C295: "Airbus C295",
  C30J: "C-130J Super Hercules",
  C390: "Embraer C-390 Millennium",
  C5M: "C-5M Super Galaxy",
  CN35: "CN-235",
  E3CF: "E-3 Sentry (AWACS)",
  E3TF: "E-3 Sentry (AWACS)",
  EH10: "AW101 Merlin",
  EUFI: "Eurofighter Typhoon",
  F16: "F-16 Fighting Falcon",
  F18S: "F/A-18 Super Hornet",
  F35: "F-35 Lightning II",
  GLEX: "Bombardier Global Express",
  H60: "H-60 Black Hawk",
  H64: "AH-64 Apache",
  H47: "CH-47 Chinook",
  K35R: "KC-135R Stratotanker",
  P8: "P-8 Poseidon",
  Q4: "RQ-4 Global Hawk",
  Q9: "MQ-9 Reaper",
  R135: "RC-135",
  RFAL: "Dassault Rafale",
  SB39: "Saab JAS 39 Gripen",
  V22: "V-22 Osprey",
};

export function typeName(code: string | null): string | null {
  return code === null ? null : (TYPE_NAMES[code] ?? code);
}

const KMH_PER_KNOT = 1.852;
export const knotsToKmh = (knots: number) => Math.round(knots * KMH_PER_KNOT);
