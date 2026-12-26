/**
 * Deep links into a maps app for a ceremony venue.
 *
 * Two shapes, because a host may pin a precise point OR only name an address:
 *   - coordinates → Neshan's public web map (the exact format the host detail
 *     page already shares), which resolves on desktop and mobile browsers alike.
 *   - free-text address → a `geo:` URI (RFC 5870) handing the query to the
 *     device's default maps app. This is the guest-majority (mobile) path; a
 *     desktop browser with no `geo:` handler simply ignores it, and the
 *     copyable address text on the card stays as the fallback.
 *
 * Both host (dashboard) and guest (public) surfaces import from here so the two
 * never drift to different URL formats again.
 */

/**
 * Neshan web-map centered on a coordinate. Zoom 17; no pin parameter is needed —
 * the centered dot is the location being shared.
 */
export function neshanMapUrl(lat: number, lng: number): string {
  return `https://neshan.org/maps#c${lat}-${lng}-17z-0p`
}

/** `geo:` search URI opening the device's maps app on the given address text. */
export function geoSearchUrl(address: string): string {
  return `geo:0,0?q=${encodeURIComponent(address)}`
}
