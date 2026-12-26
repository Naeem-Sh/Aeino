/**
 * Offline two-way sync between the ceremony wizard's province/city Comboboxes
 * and the venue map — no network, no API key. Backed by `province_city_coords`
 * (province centres + ~1.4k city points folded onto the canonical dataset).
 *
 *   - forward (box → map): `regionCentroid(province, city)` → where to recenter.
 *   - reverse (map → box): `nearestRegion(lat, lng)` → which فیلدها to fill.
 *
 * This replaced the Neshan reverse/forward-geocode calls, which silently did
 * nothing without a separate service key. The offline data covers 96%+ of
 * cities exactly and every province, so the feature now just works.
 */
import { canonicalCity, canonicalProvince } from '@shared/data/provinces_cities'
import {
  CITY_COORDS,
  PROVINCE_COORDS,
  type LatLng,
} from '@shared/data/province_city_coords'

export type { LatLng }

/**
 * Best map centre for a picked region: the city's own coordinate when we have
 * it, otherwise the province's administrative centre. Null only when the
 * province is unknown. Spelling variants are folded to canonical labels first,
 * so a value typed with an alternate ی/ک still resolves.
 */
export function regionCentroid(
  province: string,
  city: string | null,
): LatLng | null {
  const p = canonicalProvince(province)
  if (!p) return null
  if (city) {
    const c = canonicalCity(p, city)
    const hit = c ? CITY_COORDS[p]?.[c] : undefined
    if (hit) return hit
  }
  return PROVINCE_COORDS[p] ?? null
}

export interface NearestRegion {
  /** Canonical province label (a valid Combobox value). */
  province: string
  /** Canonical city label within `province` (a valid Combobox value). */
  city: string
}

// Degrees→km factor (1° latitude ≈ 111 km). A pin farther than this from every
// known city is treated as "no match" rather than filling an implausibly distant
// city — guards against an offshore / foreign / mis-tapped point. UX constant
// (tier 3); generous so a genuine rural venue is never rejected.
const KM_PER_DEGREE = 111
const MAX_MATCH_KM = 150

/**
 * The canonical province + city whose centre is closest to a coordinate, or
 * null when the nearest known city is implausibly far (see `MAX_MATCH_KM`).
 *
 * Ranking uses an equirectangular approximation (longitude scaled by cos(lat)),
 * which is exact enough to pick the nearest of ~1.4k points at Iran's scale
 * without the cost of a full haversine.
 */
export function nearestRegion(lat: number, lng: number): NearestRegion | null {
  const cosLat = Math.cos((lat * Math.PI) / 180)
  let best: NearestRegion | null = null
  let bestSq = Infinity
  for (const province in CITY_COORDS) {
    const cities = CITY_COORDS[province]
    if (!cities) continue
    for (const city in cities) {
      const c = cities[city]
      if (!c) continue
      const dLat = c.lat - lat
      const dLng = (c.lng - lng) * cosLat
      const sq = dLat * dLat + dLng * dLng
      if (sq < bestSq) {
        bestSq = sq
        best = { province, city }
      }
    }
  }
  if (!best) return null
  const km = Math.sqrt(bestSq) * KM_PER_DEGREE
  return km <= MAX_MATCH_KM ? best : null
}
