/**
 * MapPicker — interactive Neshan map for picking a single location.
 *
 * Neshan's Leaflet SDK is loaded from CDN in index.html (bundles Leaflet 1.9.4
 * + Neshan tile presets). We read it from window.L via narrow typing. Tiles are
 * served by Neshan; the SDK overrides L.Map to accept `key`/`maptype`/`poi`/
 * `traffic` and loads tiles automatically — no separate L.tileLayer() needed.
 * See ADR 0022 for the provider decision.
 *
 * Modes:
 *   - editable (default): user clicks the map to place / move the marker
 *   - editable={false}: read-only — useful for ceremony detail pages
 *
 * Geolocation: when no initial value is given, the picker tries the browser's
 * navigator.geolocation. On failure it falls back to a Tehran-centered view.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { MapPin, Locate, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import markerIconUrl from "@shared/assets/vendor/leaflet/marker-icon.png";
import markerIconRetinaUrl from "@shared/assets/vendor/leaflet/marker-icon-2x.png";
import markerShadowUrl from "@shared/assets/vendor/leaflet/marker-shadow.png";

// ─── Minimal Leaflet typings (only what this component touches) ─────────────

interface LatLng {
  lat: number;
  lng: number;
}

interface LeafletMouseEvent {
  latlng: LatLng;
}

interface LeafletMarker {
  setLatLng(latlng: LatLng | [number, number]): LeafletMarker;
  remove(): void;
  bindTooltip(content: string, options?: { permanent?: boolean }): LeafletMarker;
}

interface LeafletMap {
  setView(latlng: LatLng | [number, number], zoom: number): LeafletMap;
  remove(): void;
  on(event: "click", handler: (e: LeafletMouseEvent) => void): void;
  invalidateSize(): void;
}

// Neshan SDK extends L.Map to accept these options on construction (with `new`).
interface NeshanMapOptions {
  key: string;
  maptype: "neshan" | "standard-day" | "standard-night" | "dreamy" | "dreamy-gold" | "osm-bright";
  poi?: boolean;
  traffic?: boolean;
  center: LatLng | [number, number];
  zoom: number;
  zoomControl?: boolean;
}

interface LeafletStatic {
  Map: new (element: HTMLElement | string, options: NeshanMapOptions) => LeafletMap;
  marker(
    latlng: LatLng | [number, number],
    options?: { draggable?: boolean },
  ): LeafletMarker & {
    addTo(map: LeafletMap): LeafletMarker;
    on(event: "dragend", handler: (e: { target: { getLatLng(): LatLng } }) => void): void;
  };
  Icon: {
    Default: {
      prototype: { _getIconUrl?: unknown };
      mergeOptions(opts: { iconUrl?: string; iconRetinaUrl?: string; shadowUrl?: string }): void;
    };
  };
}

declare global {
  interface Window {
    L?: LeafletStatic;
  }
}

// ─── Constants ──────────────────────────────────────────────────────────────

// Fallback view: Tehran, Iran.
const DEFAULT_CENTER: [number, number] = [35.6892, 51.389];
const DEFAULT_ZOOM = 11;
const PICKED_ZOOM = 15;
// Recentring the view on a picked province/city (via `centerOn`) — wider than a
// precise pin, so the whole region is in frame for the host to fine-tune from.
const REGION_ZOOM = 12;

// Neshan API key — set via VITE_NESHAN_API_KEY in `.env.local`. Without it,
// the SDK still loads but tile requests return 401. Domain allowlist for the
// key must be configured in the Neshan dashboard (aeino.ir + localhost).
const NESHAN_API_KEY = ((import.meta.env.VITE_NESHAN_API_KEY as string | undefined) ?? "").trim();

// One-shot setup of the default marker icon — needed because Leaflet's
// auto-detect breaks under Vite's hashed asset pipeline. Loaded once per page.
// Marker images are vendored under src/shared/assets/vendor/leaflet/ per the
// "no CDN for libraries" rule (see global CLAUDE.md), and imported rather than
// referenced by path so Vite content-hashes them.
let iconConfigured = false;
function configureDefaultIcon(L: LeafletStatic): void {
  if (iconConfigured) return;
  delete L.Icon.Default.prototype._getIconUrl;
  L.Icon.Default.mergeOptions({
    iconUrl: markerIconUrl,
    iconRetinaUrl: markerIconRetinaUrl,
    shadowUrl: markerShadowUrl,
  });
  iconConfigured = true;
}

// Wait for Leaflet's CDN script to load. Resolves with the global L.
function ensureLeafletLoaded(): Promise<LeafletStatic> {
  return new Promise((resolve, reject) => {
    if (typeof window === "undefined") {
      reject(new Error("Leaflet not available outside a browser"));
      return;
    }
    if (window.L) {
      resolve(window.L);
      return;
    }
    const start = Date.now();
    const interval = window.setInterval(() => {
      if (window.L) {
        window.clearInterval(interval);
        resolve(window.L);
      } else if (Date.now() - start > 8000) {
        window.clearInterval(interval);
        reject(new Error("Leaflet CDN failed to load within 8s"));
      }
    }, 50);
  });
}

// ─── Props ──────────────────────────────────────────────────────────────────

export interface MapPickerProps {
  value: { lat: number; lng: number } | null;
  onChange?: (next: { lat: number; lng: number } | null) => void;
  editable?: boolean;
  height?: number;
  /** Show the "use my location" button (editable mode only). Defaults to true. */
  showLocate?: boolean;
  /**
   * Recenter the map view on this coordinate whenever it changes, WITHOUT moving
   * the marker — used to fly to a province/city the host picked in a separate
   * field. The venue marker is driven solely by `value`; this only pans the view
   * so the host can then drop the precise pin. Zoom uses `centerZoom`.
   */
  centerOn?: { lat: number; lng: number } | null;
  /** Zoom level applied when `centerOn` changes. Defaults to REGION_ZOOM. */
  centerZoom?: number;
}

// ─── Component ──────────────────────────────────────────────────────────────

export default function MapPicker({
  value,
  onChange,
  editable = true,
  height = 280,
  showLocate = true,
  centerOn = null,
  centerZoom,
}: MapPickerProps) {
  const { t } = useTranslation();
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<LeafletMap | null>(null);
  const markerRef = useRef<LeafletMarker | null>(null);
  const onChangeRef = useRef(onChange);
  const editableRef = useRef(editable);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [locating, setLocating] = useState(false);

  // Keep refs in sync so the long-lived click handler always sees fresh props.
  onChangeRef.current = onChange;
  editableRef.current = editable;

  // Place / move / clear the marker. Used both by external value updates and
  // by interactive clicks.
  const setMarker = useCallback(
    (L: LeafletStatic, map: LeafletMap, lat: number | null, lng: number | null) => {
      if (lat === null || lng === null) {
        markerRef.current?.remove();
        markerRef.current = null;
        return;
      }
      if (markerRef.current) {
        markerRef.current.setLatLng({ lat, lng });
        return;
      }
      const m = L.marker({ lat, lng }, { draggable: editableRef.current });
      m.addTo(map);
      if (editableRef.current) {
        m.on("dragend", (evt) => {
          const ll = evt.target.getLatLng();
          onChangeRef.current?.({ lat: ll.lat, lng: ll.lng });
        });
      }
      markerRef.current = m;
    },
    [],
  );

  // Initialise the map once the CDN script is available + the container exists.
  useEffect(() => {
    let cancelled = false;
    let cleanupMap: (() => void) | null = null;

    if (!NESHAN_API_KEY) {
      setLoadError("VITE_NESHAN_API_KEY is not configured");
      return;
    }

    ensureLeafletLoaded()
      .then((L) => {
        if (cancelled || !containerRef.current) return;
        configureDefaultIcon(L);

        const center: [number, number] = value ? [value.lat, value.lng] : DEFAULT_CENTER;
        const zoom = value ? PICKED_ZOOM : DEFAULT_ZOOM;

        const map = new L.Map(containerRef.current, {
          key: NESHAN_API_KEY,
          maptype: "neshan",
          poi: false,
          traffic: false,
          center,
          zoom,
          zoomControl: true,
        });
        mapRef.current = map;

        if (value) {
          setMarker(L, map, value.lat, value.lng);
        }

        if (editableRef.current) {
          map.on("click", (e) => {
            setMarker(L, map, e.latlng.lat, e.latlng.lng);
            onChangeRef.current?.({ lat: e.latlng.lat, lng: e.latlng.lng });
          });
        }

        // Container is often hidden inside a multi-step wizard at mount —
        // ask Leaflet to recompute after one paint so tiles render correctly.
        window.setTimeout(() => map.invalidateSize(), 50);

        cleanupMap = () => {
          map.remove();
          mapRef.current = null;
          markerRef.current = null;
        };
      })
      .catch((err) => {
        if (!cancelled) setLoadError(String(err.message || err));
      });

    return () => {
      cancelled = true;
      cleanupMap?.();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []); // mount once; subsequent value changes are synced via the next effect

  // Sync external value → marker when parent updates it (e.g. after Locate).
  useEffect(() => {
    if (!mapRef.current || !window.L) return;
    setMarker(window.L, mapRef.current, value?.lat ?? null, value?.lng ?? null);
    if (value) {
      mapRef.current.setView([value.lat, value.lng], PICKED_ZOOM);
    }
  }, [value, setMarker]);

  // Recenter the view (no marker change) when the parent picks a province/city.
  // The venue pin belongs to `value`; this only pans/zooms so the picked region
  // is in frame. A move here is driven by an explicit region choice, so it is
  // allowed to override the pin's view — the host is re-locating the venue.
  useEffect(() => {
    if (!mapRef.current || !centerOn) return;
    mapRef.current.setView([centerOn.lat, centerOn.lng], centerZoom ?? REGION_ZOOM);
  }, [centerOn, centerZoom]);

  const handleLocate = () => {
    if (!navigator.geolocation) {
      setLoadError(t("map.geolocation_unavailable"));
      return;
    }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocating(false);
        onChangeRef.current?.({ lat: pos.coords.latitude, lng: pos.coords.longitude });
      },
      (err) => {
        setLocating(false);
        setLoadError(err.message || t("map.geolocation_failed"));
      },
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  };

  const handleClear = () => {
    onChangeRef.current?.(null);
  };

  return (
    <div className="relative">
      {/* `isolate` is load-bearing, not cosmetic. Leaflet paints its panes and
          controls at z-index 400–1000, and it leaves `.leaflet-container` as
          `position: relative` with no z-index — so it opens no stacking context
          and those values compete against the whole page. Anything an overlay
          portals to <body> at a sane level (the province/city Combobox popover
          at z-50, modals, sheets) loses to the map and renders behind it.
          `isolation: isolate` confines Leaflet's numbers to the map, so the map
          participates in the page at its own single level and overlays land on
          top with no z-index arms race. */}
      <div
        ref={containerRef}
        className="isolate w-full rounded-2xl overflow-hidden border border-gray-200 bg-gray-50"
        style={{ height }}
      />

      {/* Hint / coordinates row */}
      <div className="flex items-center justify-between mt-2 text-xs">
        <span className="text-gray-400 flex items-center gap-1">
          <MapPin size={12} />
          {value
            ? t("map.picked_coords", {
                lat: value.lat.toFixed(5),
                lng: value.lng.toFixed(5),
              })
            : editable
              ? t("map.tap_to_pick")
              : t("map.no_location")}
        </span>

        {editable && (
          <div className="flex items-center gap-2">
            {showLocate && (
              <button
                type="button"
                onClick={handleLocate}
                disabled={locating}
                className="flex items-center gap-1 text-green-700 font-bold disabled:opacity-50"
              >
                <Locate size={12} />
                {locating ? t("map.locating") : t("map.use_current_location")}
              </button>
            )}
            {value && (
              <button
                type="button"
                onClick={handleClear}
                className="flex items-center gap-1 text-gray-400 hover:text-red-600"
                aria-label={t("map.clear_pin")}
              >
                <X size={12} />
                {t("map.clear_pin")}
              </button>
            )}
          </div>
        )}
      </div>

      {loadError && <p className="mt-1 text-xs text-red-600">{loadError}</p>}
    </div>
  );
}
