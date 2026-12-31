import { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  type Contact,
  fetchMilitary,
  type MilitaryKind,
  type MilitaryLayer,
  NoPositionsError,
} from "../api/military.ts";
import {
  contactsInView,
  knotsToKmh,
  MILITARY_COLORS,
  MILITARY_KINDS,
  typeName,
} from "../globe/military.ts";
import type { Bounds, GlobeView } from "../globe/types.ts";
import type { Language } from "../i18n.ts";
import { formatDate } from "../stories/localize.ts";
import { useLanguage } from "../useLanguage.ts";
import { ExternalLink } from "./SourceLink.tsx";

const POLL_MS = 60_000;
/** As long as the API itself calls positions current. */
const MAX_AGE_MS = 15 * 60_000;

type FeedState =
  | { kind: "loading" }
  | { kind: "missing" }
  | { kind: "error" }
  | { kind: "ready"; layer: MilitaryLayer };

/** Switches for military planes and ships, with a list of what is in the map's view. */
export function MilitaryControls({
  view,
  bounds,
}: {
  view: GlobeView | null;
  bounds: Bounds | null;
}) {
  const { t } = useTranslation();
  const [shown, setShown] = useState<Record<MilitaryKind, boolean>>({
    aircraft: false,
    ships: false,
  });
  const [selected, setSelected] = useState<string | null>(null);

  useEffect(() => view?.onMilitaryClick((_kind, id) => setSelected(id)), [view]);
  useEffect(() => view?.setSelectedMilitary(selected), [view, selected]);

  return (
    <fieldset className="weather-layers military-layers">
      <legend>{t("military.title")}</legend>
      {MILITARY_KINDS.map((kind) => (
        <div key={kind}>
          <label className="toggle">
            <input
              type="checkbox"
              checked={shown[kind]}
              disabled={view === null}
              onChange={(event) => setShown({ ...shown, [kind]: event.target.checked })}
            />
            <span className="swatch" style={{ background: MILITARY_COLORS[kind] }} />
            <span>{t(`military.${kind}`)}</span>
          </label>
          {view && shown[kind] && (
            <MilitaryFeed
              kind={kind}
              view={view}
              bounds={bounds}
              selected={selected}
              onSelect={setSelected}
            />
          )}
        </div>
      ))}
    </fieldset>
  );
}

interface MilitaryFeedProps {
  kind: MilitaryKind;
  view: GlobeView;
  bounds: Bounds | null;
  selected: string | null;
  onSelect: (id: string | null) => void;
}

/** One switched-on layer: it polls our cache and draws, and clears the map when unmounted. */
function MilitaryFeed({ kind, view, bounds, selected, onSelect }: MilitaryFeedProps) {
  const { t } = useTranslation();
  const language = useLanguage();
  const [state, setState] = useState<FeedState>({ kind: "loading" });

  useEffect(() => {
    const controller = new AbortController();
    const load = () =>
      fetchMilitary(kind, controller.signal).then(
        (layer) => setState({ kind: "ready", layer }),
        (error: unknown) => {
          if (controller.signal.aborted) return;
          // One missed update doesn't clear the map; positions that have grown old do.
          setState((last) =>
            last.kind === "ready" && Date.now() - Date.parse(last.layer.fetched_at) < MAX_AGE_MS
              ? last
              : { kind: error instanceof NoPositionsError ? "missing" : "error" },
          );
        },
      );
    void load();
    const timer = setInterval(() => {
      if (!document.hidden) void load();
    }, POLL_MS);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [kind]);

  const contacts = useMemo(() => (state.kind === "ready" ? state.layer.contacts : []), [state]);
  useEffect(() => view.setMilitary(kind, contacts), [view, kind, contacts]);
  useEffect(() => () => view.setMilitary(kind, []), [view, kind]);
  const inView = useMemo(() => contactsInView(contacts, bounds), [contacts, bounds]);

  if (state.kind === "loading") return <p className="hint">{t("military.loading")}</p>;
  if (state.kind === "missing") return <p className="hint">{t("military.missing")}</p>;
  if (state.kind === "error") return <p className="hint">{t("military.failed")}</p>;
  const { layer } = state;

  return (
    <div className="military-feed">
      {layer.stale ? (
        <p className="hint">{t("military.stale")}</p>
      ) : (
        <p className="hint">
          {t("military.inView", { shown: inView.length, total: contacts.length })}{" "}
          {t("military.updated", { time: formatTime(layer.fetched_at, language) })}
        </p>
      )}
      {inView.length > 0 && (
        <ul className="military-list">
          {inView.map((contact) => (
            <ContactItem
              key={contact.id}
              kind={kind}
              contact={contact}
              open={contact.id === selected}
              onToggle={() => onSelect(contact.id === selected ? null : contact.id)}
            />
          ))}
        </ul>
      )}
      <p className="hint">{t(`military.limits_${kind}`)}</p>
      <p className="hint">
        {t("military.source")} <ExternalLink href={layer.source_url}>{layer.source}</ExternalLink> (
        <ExternalLink href={layer.license_url}>{layer.license}</ExternalLink>)
      </p>
    </div>
  );
}

function formatTime(value: string, language: Language): string {
  return new Intl.DateTimeFormat(language === "lv" ? "lv-LV" : "en-GB", {
    timeStyle: "short",
    timeZone: "Europe/Riga",
  }).format(new Date(value));
}

interface ContactItemProps {
  kind: MilitaryKind;
  contact: Contact;
  open: boolean;
  onToggle: () => void;
}

function ContactItem({ kind, contact, open, onToggle }: ContactItemProps) {
  const { t } = useTranslation();
  const language = useLanguage();
  const [item, setItem] = useState<HTMLLIElement | null>(null);
  // Picked on the map: bring its row into sight in the list.
  useEffect(() => {
    if (open) item?.scrollIntoView?.({ block: "nearest" });
  }, [open, item]);

  const number = (value: number) => new Intl.NumberFormat(language).format(value);
  const country = contact.country
    ? new Intl.DisplayNames([language], { type: "region" }).of(contact.country)
    : null;
  const type = typeName(contact.type);
  const speed =
    contact.speed_kn === null
      ? null
      : kind === "ships"
        ? t("military.knots", { value: number(contact.speed_kn) })
        : t("military.kmh", { value: number(knotsToKmh(contact.speed_kn)) });
  const altitude = contact.on_ground
    ? t("military.onGround")
    : contact.altitude_m === null
      ? null
      : t("military.metres", { value: number(contact.altitude_m) });

  const facts: [string, string | null | undefined][] = [
    [t("military.country"), country ?? t("military.unknown")],
    [t("military.type"), type],
    [kind === "ships" ? t("military.callsign") : t("military.registration"), contact.registration],
    [t("military.altitude"), altitude],
    [t("military.speed"), speed],
    [t("military.heading"), contact.heading === null ? null : `${contact.heading}°`],
    [t("military.seen"), formatDate(contact.seen_at, language, true)],
  ];

  return (
    <li ref={setItem}>
      <button type="button" aria-expanded={open} onClick={onToggle}>
        <strong>{contact.name ?? contact.registration ?? t("military.unnamed")}</strong>{" "}
        <span className="muted">{[type, country].filter(Boolean).join(", ")}</span>
      </button>
      {open && (
        <dl>
          {facts
            .filter(([, value]) => value)
            .map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
        </dl>
      )}
    </li>
  );
}
