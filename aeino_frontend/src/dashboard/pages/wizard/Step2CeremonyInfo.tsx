import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  CalendarDays,
  Clock,
  Loader2,
  Lock,
  MapPin,
  ShieldCheck,
  User,
  Users,
} from 'lucide-react'

import { useAuthContext } from '@providers/AuthProvider'
import { publicApi } from '@api/client'
import { mapBackendError } from '@api/errors'
import MapPicker from '@shared/ui/MapPicker'
import Combobox from '@shared/ui/Combobox'
import { nearestRegion, regionCentroid } from '@shared/utils/regionCoords'
import {
  isValidIranianNationalId,
  normalizeDigits,
} from '@shared/utils/validators'
import { toLatinDigits } from '@shared/utils/format'
import {
  citiesOf,
  listProvinces,
  normalizeName,
} from '@shared/data/provinces_cities'
import {
  ceremonyTypeIcon,
  type CeremonyDraftStep2In,
  type CeremonyDraftStep2Out,
  type CeremonyType,
  type CeremonyTypeConfig,
} from '@shared/types/ceremony'

import type { WizardStep2 } from '../../hooks/useCeremonyWizard'
import { useCeremonyTypeConfig } from '../../hooks/useCeremonyTypeConfig'
import JalaliDateInput from './JalaliDateInput'

interface Props {
  value: WizardStep2
  onChange: (patch: Partial<WizardStep2>) => void
  onCompleted: (ceremonyId: number, setupFeeAmount: number) => void
}

type ErrorMap = Partial<Record<string, string>>
type Phase = 'select' | 'details'

// UX-only picker ceiling for past-window (funeral-style) types. The authoritative
// date rule lives in the type config and is enforced server-side; this just keeps
// the picker from scrolling indefinitely into the future.
const PAST_WINDOW_FUTURE_CEILING_DAYS = 365 * 3

// Map zoom when a picked region recenters the venue map. A province alone gets a
// wider frame than a city; both stay looser than a precise pin so the host can
// pan in and drop the exact venue. UX constants (tier 3), like MapPicker's own.
const PROVINCE_ZOOM = 10
const CITY_ZOOM = 12

function addDays(d: Date, days: number): Date {
  const c = new Date(d)
  c.setDate(c.getDate() + days)
  return c
}

// Diacritic/Yeh-Kaf-tolerant match — same folding the backend uses to
// canonicalize province/city spellings (`normalizeName`), so typing an
// alternate character variant still finds the right option.
function filterByNormalizedName(option: string, query: string): boolean {
  return normalizeName(option).includes(normalizeName(query))
}

function Step2CeremonyInfo({ value, onChange, onCompleted }: Props) {
  const { t } = useTranslation()
  const { user } = useAuthContext()
  const [errs, setErrs] = useState<ErrorMap>({})
  const [phase, setPhase] = useState<Phase>(
    value.ceremonyTypeCode ? 'details' : 'select',
  )
  const provinces = useMemo(() => listProvinces(), [])
  const cities = useMemo(() => citiesOf(value.province), [value.province])

  // Coordinate the venue map should recenter on after the host picks a
  // province/city. Only the view moves — the venue pin (`venueLocation`) is
  // never fabricated from a region centroid; the host still drops the exact
  // pin. Zoom widens for a province, tightens for a city.
  const [regionView, setRegionView] = useState<{
    lat: number
    lng: number
    zoom: number
  } | null>(null)

  // Recenter the map on the picked region using the offline coord table (no
  // network, no key). A known city gives its exact point; an unknown one falls
  // back to the province centre. This fires ONLY from the two Combobox handlers
  // below (an explicit host gesture) — never from the reverse fill — so the two
  // directions cannot form a feedback loop: a pin fills the fields, a field
  // pick moves the map.
  function recenterMapOnRegion(province: string, city: string | null) {
    const coord = regionCentroid(province, city)
    if (!coord) return
    setRegionView({ ...coord, zoom: city ? CITY_ZOOM : PROVINCE_ZOOM })
  }

  // Host picked a province in the Combobox → reset the dependent city and fly
  // the map to the province.
  function handleProvinceChange(next: string) {
    onChange({ province: next, city: '' })
    setErrs((e) => ({ ...e, province: undefined, city: undefined }))
    recenterMapOnRegion(next, null)
  }

  // Host picked a city → fly the map to that city at a tighter zoom.
  function handleCityChange(next: string) {
    onChange({ city: next })
    setErrs((e) => ({ ...e, city: undefined }))
    recenterMapOnRegion(value.province, next)
  }

  // Pin moved (locate button, map click, or marker drag). Store the coordinate,
  // then derive استان/شهر from the nearest known city and pre-fill both
  // Comboboxes — offline, so it always works. A pin implausibly far from any
  // city (offshore / mis-tap) resolves to null and leaves the fields for the
  // host to set by hand.
  function handleVenueLocationChange(
    next: { lat: number; lng: number } | null,
  ) {
    onChange({ venueLocation: next })
    if (!next) return

    const region = nearestRegion(next.lat, next.lng)
    if (!region) return

    onChange({ province: region.province, city: region.city })
    setErrs((e) => ({ ...e, province: undefined, city: undefined }))
    toast.success(t('map.region_autofilled'))
  }

  // The host is the logged-in account itself — read-only here and never sent
  // to the backend, which derives it from the authenticated user's profile.
  const hostName = user?.full_name ?? ''

  // Active ceremony types — drives the dynamic type-selector grid (ADR 0025).
  const typesQuery = useQuery<CeremonyType[]>({
    queryKey: ['ceremony', 'types'],
    queryFn: () =>
      publicApi.get<CeremonyType[]>('/ceremonies/types').then((r) => r.data),
    staleTime: 5 * 60_000,
  })

  // Roles + rules for the selected type — drives the dynamic beneficiary inputs,
  // date bounds, and the death-inquiry toggle.
  const configQuery = useCeremonyTypeConfig(value.ceremonyTypeCode)

  const mutation = useMutation({
    mutationFn: (body: CeremonyDraftStep2In) =>
      publicApi
        .post<CeremonyDraftStep2Out>('/ceremonies/wizard/step2', body)
        .then((r) => r.data),
    onSuccess: (data) => {
      onChange({
        ceremonyId: data.ceremony_id,
        setupFeeAmount: data.setup_fee_amount,
      })
      onCompleted(data.ceremony_id, data.setup_fee_amount)
    },
    onError: (err) => {
      toast.error(mapBackendError(err, t))
    },
  })

  function patchPrimary(p: Partial<WizardStep2['beneficiaryPrimary']>) {
    onChange({ beneficiaryPrimary: { ...value.beneficiaryPrimary, ...p } })
  }
  function patchSecondary(p: Partial<WizardStep2['beneficiarySecondary']>) {
    onChange({
      beneficiarySecondary: { ...value.beneficiarySecondary, ...p },
    })
  }

  // ----------------------------------------------------------------
  // Phase 2a — type selection (dynamic, from the active-types list)
  // ----------------------------------------------------------------
  if (phase === 'select') {
    const types = typesQuery.data ?? []
    const selectedCode = value.ceremonyTypeCode
    return (
      <div className="space-y-5">
        <div className="text-center mb-2">
          <h2 className="text-lg font-bold text-gray-900">
            {t('ceremony.wizard.step2.phase_select_title')}
          </h2>
          <p className="text-sm text-gray-400 mt-1 leading-relaxed">
            {t('ceremony.wizard.step2.phase_select_desc')}
          </p>
        </div>

        {typesQuery.isLoading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-gray-400">
            <Loader2 size={18} className="animate-spin" />
            {t('ceremony.wizard.step2.loading_types')}
          </div>
        ) : typesQuery.isError ? (
          <p className="py-8 text-center text-sm text-red-500">
            {t('ceremony.wizard.step2.types_error')}
          </p>
        ) : types.length === 0 ? (
          <p className="py-8 text-center text-sm text-gray-400">
            {t('ceremony.wizard.step2.no_types')}
          </p>
        ) : (
          <div className="grid grid-cols-2 gap-3">
            {types.map((type) => {
              const selected = selectedCode === type.code
              const TypeIcon = ceremonyTypeIcon(type.code)
              return (
                <button
                  key={type.code}
                  type="button"
                  // Picking a type IS the step — there is nothing else to
                  // decide on this screen, so a separate «ادامه» button was
                  // one tap of pure ceremony. The type is the ceremony's
                  // primary axis: once picked it is committed, and the header
                  // back arrow leaves the wizard rather than returning here.
                  onClick={() => {
                    onChange({ ceremonyTypeCode: type.code })
                    setPhase('details')
                  }}
                  className={`relative flex flex-col items-center justify-center gap-3 rounded-2xl p-6 border-2 transition-all active:scale-95 ${
                    selected
                      ? 'border-primary bg-amber-50'
                      : 'border-gray-100 bg-white hover:border-gray-200'
                  }`}
                >
                  <TypeIcon size={32} className={selected ? 'text-primary' : 'text-gray-500'} />
                  <span
                    className={`text-sm font-semibold ${
                      selected ? 'text-ink' : 'text-gray-700'
                    }`}
                  >
                    {type.name_fa}
                  </span>
                </button>
              )
            })}
          </div>
        )}
      </div>
    )
  }

  // ----------------------------------------------------------------
  // Phase 2b — details. Gate the whole form on the type config so the
  // beneficiary inputs, date bounds, and death-inquiry toggle all render
  // from a definitely-loaded config (ADR 0025).
  // ----------------------------------------------------------------
  if (configQuery.isLoading || !value.ceremonyTypeCode) {
    return (
      <div className="flex items-center justify-center gap-2 py-16 text-sm text-gray-400">
        <Loader2 size={18} className="animate-spin" />
        {t('ceremony.wizard.step2.loading_config')}
      </div>
    )
  }
  if (configQuery.isError || !configQuery.data) {
    return (
      <div className="py-12 text-center space-y-3">
        <p className="text-sm text-red-500">
          {t('ceremony.wizard.step2.config_error')}
        </p>
        <button
          type="button"
          onClick={() => configQuery.refetch()}
          className="text-sm font-semibold text-primary"
        >
          {t('buttons.retry')}
        </button>
      </div>
    )
  }

  const config: CeremonyTypeConfig = configQuery.data
  const LockedTypeIcon = ceremonyTypeIcon(config.code)
  // sort_order 0 → primary slot, 1 → secondary slot (at most two — ADR 0025).
  const roles = [...config.roles]
    .sort((a, b) => a.sort_order - b.sort_order)
    .slice(0, 2)
  const primaryRole = roles[0]
  const secondaryRole = roles[1]
  const showDeathInquiry = config.date_rule === 'past_window'
  const windowDays = config.date_past_window_days ?? 0

  // Date picker bounds derived from the type's date rule (server-authoritative).
  const today = new Date()
  let dateMin: Date | null = null
  let dateMax: Date | null = null
  if (config.date_rule === 'future_only') {
    dateMin = today
  } else if (config.date_rule === 'past_window') {
    dateMin = addDays(today, -windowDays)
    dateMax = addDays(today, PAST_WINDOW_FUTURE_CEILING_DAYS)
  }

  const dateHint =
    config.date_rule === 'future_only'
      ? t('ceremony.wizard.step2.event_date_hint_future_only')
      : config.date_rule === 'past_window'
      ? t('ceremony.wizard.step2.event_date_hint_past_window', {
          days: windowDays,
        })
      : ''

  function validate(): boolean {
    const e: ErrorMap = {}
    if (!value.ceremonyTypeCode) e['type'] = 'ceremony_type_required'

    if (primaryRole) {
      if (primaryRole.is_required && !value.beneficiaryPrimary.name.trim()) {
        e['primaryName'] = 'full_name_required'
      }
      if (
        primaryRole.needs_national_id &&
        !isValidIranianNationalId(value.beneficiaryPrimary.nationalId)
      ) {
        e['primaryNid'] = 'national_id.invalid'
      }
    }

    if (secondaryRole) {
      if (
        secondaryRole.is_required &&
        !value.beneficiarySecondary.name.trim()
      ) {
        e['secondaryName'] = 'full_name_required'
      }
      if (
        secondaryRole.needs_national_id &&
        !isValidIranianNationalId(value.beneficiarySecondary.nationalId)
      ) {
        e['secondaryNid'] = 'national_id.invalid'
      }
    }

    // Same national-ID can't fill two NID-bearing slots (e.g. bride === groom).
    if (
      primaryRole?.needs_national_id &&
      secondaryRole?.needs_national_id &&
      value.beneficiaryPrimary.nationalId &&
      value.beneficiaryPrimary.nationalId ===
        value.beneficiarySecondary.nationalId
    ) {
      e['secondaryNid'] = 'ceremony.beneficiary_nid_duplicate'
    }

    if (showDeathInquiry && !value.deathInquiryVerifiedToggle) {
      e['deathInquiry'] = 'ceremony.death_inquiry_not_verified'
    }
    if (!value.eventDate) e['eventDate'] = 'ceremony_date_required'
    if (!value.province) e['province'] = 'ceremony.province_invalid'
    if (!value.city) e['city'] = 'ceremony.city_invalid'
    if (!value.venueName.trim()) e['venueName'] = 'venue_name_required'
    setErrs(e)
    return Object.keys(e).length === 0
  }

  function handleSubmit() {
    if (!validate()) return
    if (!value.ceremonyTypeCode) return // refined for TS
    const body: CeremonyDraftStep2In = {
      ceremony_type_code: value.ceremonyTypeCode,
      beneficiary_primary: {
        name: value.beneficiaryPrimary.name.trim(),
        national_id: value.beneficiaryPrimary.nationalId,
      },
      beneficiary_secondary: secondaryRole
        ? {
            name: value.beneficiarySecondary.name.trim(),
            national_id: value.beneficiarySecondary.nationalId,
          }
        : null,
      event_date: value.eventDate,
      // Backend expects a time or null — never an empty string.
      event_time: value.eventTime || null,
      event_province: value.province,
      event_city: value.city,
      event_venue_name: value.venueName.trim(),
      event_venue_location: value.venueLocation,
      cover_image_url: null,
      death_inquiry_verified_toggle: showDeathInquiry
        ? value.deathInquiryVerifiedToggle
        : false,
    }
    mutation.mutate(body)
  }

  return (
    <div className="space-y-5">
      <div className="text-center mb-2">
        <h2 className="text-lg font-bold text-gray-900">
          {t('ceremony.wizard.step2.title')}
        </h2>
        <p className="text-sm text-gray-400 mt-1">
          {t('ceremony.wizard.step2.desc')}
        </p>
      </div>

      {/* Committed-type badge — INFORMATIONAL only. The ceremony type is the
          ceremony's primary axis (drives validation rules, theme, beneficiary
          count, allowed date window), so once chosen in 2a it is committed for
          the rest of the wizard. There is no inline "تغییر" button, and the
          header back arrow now leaves the wizard entirely — a host who
          mis-tapped the type discards the draft and starts over. */}
      <div className="flex items-center gap-2 rounded-2xl p-3 border-2 border-amber-200 bg-amber-50">
        <LockedTypeIcon size={20} className="flex-shrink-0 text-primary" />
        <span className="text-sm min-w-0">
          <span className="text-gray-500">
            {t('ceremony.wizard.step2.type_locked_label')}
          </span>
          <span className="font-bold text-ink">{config.name_fa}</span>
        </span>
      </div>

      {/* host name — LOCKED. Identity of the host is the logged-in account
          itself; it is neither editable nor submitted. The backend reads it
          from the authenticated user, so tampering with the request cannot
          change it either. */}
      <div className="bg-white border border-gray-100 rounded-2xl p-4 space-y-2">
        <label htmlFor="wizard-host-name" className="flex items-center gap-2 text-sm font-bold text-gray-800">
          <User size={16} className="text-slate-500" />
          {t('ceremony.wizard.step2.host_name_label')}
        </label>
        <div className="relative">
          <input
            id="wizard-host-name"
            value={hostName}
            readOnly
            disabled
            aria-readonly="true"
            tabIndex={-1}
            className="w-full border-2 border-gray-200 bg-gray-50 text-gray-500 rounded-xl px-4 py-3 pe-11 text-sm cursor-not-allowed"
          />
          <Lock
            size={16}
            className="absolute inset-y-0 my-auto end-4 text-gray-400 pointer-events-none"
          />
        </div>
        <p className="text-xs text-gray-400">
          {t('ceremony.wizard.step2.host_name_locked_hint')}
        </p>
      </div>

      {/* beneficiaries — one row per configured role (ADR 0025) */}
      <div className="bg-white border border-gray-100 rounded-2xl p-4 space-y-4">
        <div className="flex items-center gap-2 text-sm font-bold text-gray-800">
          <Users size={16} className="text-slate-500" />
          <span>{t('ceremony.wizard.step2.beneficiary_section_generic')}</span>
        </div>

        {primaryRole && (
          <BeneficiaryRow
            label={primaryRole.label_fa}
            showNationalId={primaryRole.needs_national_id}
            name={value.beneficiaryPrimary.name}
            nationalId={value.beneficiaryPrimary.nationalId}
            onNameChange={(name) => patchPrimary({ name })}
            onNationalIdChange={(nid) => patchPrimary({ nationalId: nid })}
            errorName={errs.primaryName}
            errorNid={errs.primaryNid}
          />
        )}

        {secondaryRole && (
          <BeneficiaryRow
            label={secondaryRole.label_fa}
            showNationalId={secondaryRole.needs_national_id}
            name={value.beneficiarySecondary.name}
            nationalId={value.beneficiarySecondary.nationalId}
            onNameChange={(name) => patchSecondary({ name })}
            onNationalIdChange={(nid) => patchSecondary({ nationalId: nid })}
            errorName={errs.secondaryName}
            errorNid={errs.secondaryNid}
          />
        )}

        {showDeathInquiry && (
          <div className="bg-amber-50 border border-amber-200 rounded-xl p-3">
            <label className="flex items-start gap-3 cursor-pointer">
              <button
                type="button"
                onClick={() =>
                  onChange({
                    deathInquiryVerifiedToggle:
                      !value.deathInquiryVerifiedToggle,
                  })
                }
                className={`mt-0.5 w-12 h-6 rounded-full transition-colors flex items-center flex-shrink-0 ${
                  value.deathInquiryVerifiedToggle
                    ? 'bg-primary'
                    : 'bg-gray-300'
                }`}
                aria-pressed={value.deathInquiryVerifiedToggle}
              >
                {/* RTL: `translate-x-*` is a CSS transform — it does NOT mirror
                    with dir="rtl". The `rtl:-translate-x-6` variant overrides
                    to a negative value so the knob slides LEFT (the "on" side
                    in Persian flow) instead of right. */}
                <div
                  className={`w-5 h-5 bg-white rounded-full shadow-sm transition-transform mx-0.5 ${
                    value.deathInquiryVerifiedToggle
                      ? 'translate-x-6 rtl:-translate-x-6'
                      : 'translate-x-0'
                  }`}
                />
              </button>
              <div className="flex-1 min-w-0">
                <p className="text-sm font-semibold text-gray-800 flex items-center gap-1.5">
                  <ShieldCheck size={14} className="text-amber-600" />
                  {t('ceremony.wizard.step2.death_inquiry_toggle_label')}
                </p>
                <p className="text-xs text-gray-500 mt-1 leading-relaxed">
                  {t('ceremony.wizard.step2.death_inquiry_toggle_desc')}
                </p>
              </div>
            </label>
            {errs.deathInquiry && (
              <p className="mt-2 text-xs text-red-500">
                {t(`errors.${errs.deathInquiry}`)}
              </p>
            )}
          </div>
        )}
      </div>

      {/* venue / date */}
      <div className="bg-white border border-gray-100 rounded-2xl p-4 space-y-4">
        <div className="flex items-center gap-2 text-sm font-bold text-gray-800">
          <MapPin size={16} className="text-primary" />
          <span>{t('ceremony.wizard.step2.venue_section')}</span>
        </div>

        {/* date */}
        <div>
          <label htmlFor="wizard-event-date" className="block text-sm font-medium text-gray-700 mb-1.5">
            <span className="flex items-center gap-1.5">
              <CalendarDays size={14} className="text-gray-400" />
              {t('ceremony.wizard.step2.event_date_label')}
              <span className="text-red-500">*</span>
            </span>
          </label>
          <JalaliDateInput
            id="wizard-event-date"
            value={value.eventDate}
            onChange={(iso) => onChange({ eventDate: iso })}
            minDate={dateMin}
            maxDate={dateMax}
          />
          {dateHint && (
            <p className="mt-1 text-xs text-gray-400">{dateHint}</p>
          )}
          {errs.eventDate && (
            <p className="mt-1 text-xs text-red-500">
              {t(`errors.${errs.eventDate}`)}
            </p>
          )}
        </div>

        {/* start time — optional. Shown verbatim to guests on the
            confirmation screen next to the date; the row is omitted there
            when left blank. */}
        <div>
          <label htmlFor="wizard-event-time" className="block text-sm font-medium text-gray-700 mb-1.5">
            <span className="flex items-center gap-1.5">
              <Clock size={14} className="text-gray-400" />
              {t('ceremony.wizard.step2.event_time_label')}
            </span>
          </label>
          <input
            id="wizard-event-time"
            type="text"
            maxLength={50}
            placeholder={t('ceremony.wizard.step2.event_time_placeholder')}
            value={value.eventTime}
            onChange={(e) => onChange({ eventTime: toLatinDigits(e.target.value) })}
            className="w-full bg-gray-50 rounded-xl px-3 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-green-200"
          />
          <p className="mt-1 text-xs text-gray-400">
            {t('ceremony.wizard.step2.event_time_hint')}
          </p>
        </div>

        {/* province + city */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="wizard-province" className="block text-sm font-medium text-gray-700 mb-1.5">
              {t('ceremony.wizard.step2.province_label')}
              <span className="text-red-500 mr-1">*</span>
            </label>
            <Combobox
              id="wizard-province"
              value={value.province}
              onChange={handleProvinceChange}
              options={provinces}
              placeholder={t('ceremony.wizard.step2.province_placeholder')}
              searchPlaceholder={t(
                'ceremony.wizard.step2.province_search_placeholder',
              )}
              noResultsText={t('ceremony.wizard.step2.combobox_no_results')}
              invalid={!!errs.province}
              filterFn={filterByNormalizedName}
            />
            {errs.province && (
              <p className="mt-1 text-xs text-red-500">
                {t(`errors.${errs.province}`)}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="wizard-city" className="block text-sm font-medium text-gray-700 mb-1.5">
              {t('ceremony.wizard.step2.city_label')}
              <span className="text-red-500 mr-1">*</span>
            </label>
            <Combobox
              id="wizard-city"
              value={value.city}
              onChange={handleCityChange}
              options={cities}
              placeholder={t(
                value.province
                  ? 'ceremony.wizard.step2.city_placeholder_ready'
                  : 'ceremony.wizard.step2.city_placeholder',
              )}
              searchPlaceholder={t(
                'ceremony.wizard.step2.city_search_placeholder',
              )}
              noResultsText={t('ceremony.wizard.step2.combobox_no_results')}
              disabled={!value.province}
              invalid={!!errs.city}
              filterFn={filterByNormalizedName}
            />
            {errs.city && (
              <p className="mt-1 text-xs text-red-500">
                {t(`errors.${errs.city}`)}
              </p>
            )}
          </div>
        </div>

        {/* venue name — funeral drops the "hall" framing entirely, since a
            memorial rarely happens at a تالار; it just asks for the location. */}
        <div>
          <label htmlFor="wizard-venue-name" className="block text-sm font-medium text-gray-700 mb-1.5">
            {t(
              value.ceremonyTypeCode === 'funeral'
                ? 'ceremony.wizard.step2.venue_name_label_funeral'
                : 'ceremony.wizard.step2.venue_name_label',
            )}
            <span className="text-red-500 mr-1">*</span>
          </label>
          <input
            id="wizard-venue-name"
            value={value.venueName}
            onChange={(e) => onChange({ venueName: e.target.value })}
            placeholder={t(
              value.ceremonyTypeCode === 'funeral'
                ? 'ceremony.wizard.step2.venue_name_placeholder_funeral'
                : 'ceremony.wizard.step2.venue_name_placeholder',
            )}
            className="w-full border-2 border-gray-200 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-primary transition-colors"
          />
          {errs.venueName && (
            <p className="mt-1 text-xs text-red-500">
              {t(`errors.${errs.venueName}`)}
            </p>
          )}
        </div>

        {/* map (optional) */}
        <div>
          <label className="block text-sm font-medium text-gray-700 mb-1.5">
            <span className="flex items-center gap-1.5">
              <MapPin size={14} className="text-gray-400" />
              {t('ceremony.wizard.step2.venue_map_label')}
            </span>
          </label>
          {/* Pass the stable `regionView` reference (not a fresh literal) so
              the recenter effect fires only when the picked region actually
              changes, never on every unrelated re-render. MapPicker reads only
              lat/lng from it; the extra `zoom` is handed to `centerZoom`. */}
          <MapPicker
            value={value.venueLocation}
            onChange={handleVenueLocationChange}
            centerOn={regionView}
            centerZoom={regionView?.zoom}
            height={220}
          />
        </div>
      </div>

      <button
        onClick={handleSubmit}
        disabled={mutation.isPending}
        className="w-full flex items-center justify-center gap-2 bg-primary text-primary-fg font-bold text-sm rounded-2xl py-4 disabled:opacity-60 active:scale-[0.98] transition-transform"
      >
        {mutation.isPending ? (
          <Loader2 size={18} className="animate-spin" />
        ) : (
          t('ceremony.next_step')
        )}
      </button>
    </div>
  )
}

export default Step2CeremonyInfo

interface BeneficiaryRowProps {
  label: string
  showNationalId: boolean
  name: string
  nationalId: string
  onNameChange: (s: string) => void
  onNationalIdChange: (s: string) => void
  errorName?: string
  errorNid?: string
}

function BeneficiaryRow({
  label,
  showNationalId,
  name,
  nationalId,
  onNameChange,
  onNationalIdChange,
  errorName,
  errorNid,
}: BeneficiaryRowProps) {
  const { t } = useTranslation()
  return (
    <div className="space-y-2">
      <p className="text-xs font-semibold text-gray-500">{label}</p>
      <input
        value={name}
        onChange={(e) => onNameChange(e.target.value)}
        placeholder={t('ceremony.wizard.step2.beneficiary_name_placeholder')}
        aria-label={`${label} — ${t('ceremony.wizard.step2.beneficiary_name_placeholder')}`}
        className="w-full border-2 border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-primary transition-colors"
      />
      {errorName && (
        <p className="text-xs text-red-500">{t(`errors.${errorName}`)}</p>
      )}
      {showNationalId && (
        <>
          <input
            value={nationalId}
            onChange={(e) =>
              onNationalIdChange(normalizeDigits(e.target.value).slice(0, 10))
            }
            inputMode="numeric"
            maxLength={10}
            dir="ltr"
            placeholder={t('ceremony.wizard.step2.beneficiary_nid_label')}
            aria-label={`${label} — ${t('ceremony.wizard.step2.beneficiary_nid_label')}`}
            className="w-full border-2 border-gray-200 rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:border-primary transition-colors text-left tracking-wider"
          />
          {errorNid && (
            <p className="text-xs text-red-500">{t(`errors.${errorNid}`)}</p>
          )}
        </>
      )}
    </div>
  )
}
