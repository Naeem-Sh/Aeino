import { describe, expect, it } from 'vitest'

import { listProvinces } from '@shared/data/provinces_cities'
import { PROVINCE_COORDS } from '@shared/data/province_city_coords'
import { nearestRegion, regionCentroid } from './regionCoords'

describe('regionCentroid (box → map)', () => {
  it('returns a known city its own coordinate', () => {
    const c = regionCentroid('فارس', 'شیراز')
    expect(c).not.toBeNull()
    // Shiraz sits near 29.6, 52.4.
    expect(c!.lat).toBeCloseTo(29.58, 1)
    expect(c!.lng).toBeCloseTo(52.37, 1)
  })

  it('falls back to the province centre for a city we have no point for', () => {
    const c = regionCentroid('فارس', 'یک‌شهر‌ناموجود')
    expect(c).toEqual(PROVINCE_COORDS['فارس'])
  })

  it('returns the province centre when no city is given', () => {
    expect(regionCentroid('تهران', null)).toEqual(PROVINCE_COORDS['تهران'])
  })

  it('folds ی/ک spelling variants before lookup', () => {
    // Arabic ي/ك should resolve to the same Shiraz coordinate.
    expect(regionCentroid('فارس', 'شيراز')).toEqual(
      regionCentroid('فارس', 'شیراز'),
    )
  })

  it('returns null for an unknown province', () => {
    expect(regionCentroid('ناکجاآباد', null)).toBeNull()
  })
})

describe('nearestRegion (map → box)', () => {
  it('resolves a Tehran pin to Tehran province', () => {
    const r = nearestRegion(35.6892, 51.389)
    expect(r).not.toBeNull()
    expect(r!.province).toBe('تهران')
  })

  it('resolves a pin on a city point back to that exact city', () => {
    // Query Mashhad's own stored coordinate — the nearest point must be itself.
    const mashhad = regionCentroid('خراسان رضوی', 'مشهد')!
    expect(nearestRegion(mashhad.lat, mashhad.lng)).toEqual({
      province: 'خراسان رضوی',
      city: 'مشهد',
    })
  })

  it('returns null for a point implausibly far from any Iranian city', () => {
    // Gulf of Guinea (0,0) — thousands of km from Iran.
    expect(nearestRegion(0, 0)).toBeNull()
  })
})

describe('coord data integrity', () => {
  it('every canonical province has a centre coordinate', () => {
    for (const province of listProvinces()) {
      expect(PROVINCE_COORDS[province], province).toBeDefined()
    }
  })
})
