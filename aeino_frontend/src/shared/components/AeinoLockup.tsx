/**
 * Aeino wordmark lockup — the brand mark together with the «آیینو» logotype,
 * in the designer's own letterforms.
 *
 * Two variants ship because the logotype is a fixed colour, not `currentColor`:
 * `on-light` carries the dark-grey logotype, `on-dark` the white one. Pick by
 * the background the lockup sits on, NOT by the app's colour scheme.
 *
 * Use the lockup only where the brand introduces itself — landing hero, login,
 * OTP, the offline page. In compact chrome (sticky headers, sidebars, anything
 * under ~36px tall) the logotype stops being legible: use `AeinoLogo` plus a
 * real text node there instead, so the name stays selectable and crisp.
 *
 * Both URLs come from the brand barrel, which imports the files so Vite
 * content-hashes them — see the note there on why nothing brand-related lives
 * in `public/`.
 */
import { aeinoLockupOnDarkUrl, aeinoLockupOnLightUrl } from "@shared/assets/brand";

type AeinoLockupProps = {
  /** Background polarity the lockup sits on. */
  variant: "on-light" | "on-dark";
  /** Rendered height in pixels. Width follows the artwork's 2.207:1 ratio. */
  height: number;
  /**
   * Accessible name. The lockup *is* the brand name, so it needs one unless an
   * adjacent text node already says «آیینو» — pass `""` in that case.
   */
  alt: string;
  className?: string;
};

const SOURCES: Record<AeinoLockupProps["variant"], string> = {
  "on-light": aeinoLockupOnLightUrl,
  "on-dark": aeinoLockupOnDarkUrl,
};

/** Intrinsic size of the generated lockup PNGs. */
const ASPECT_RATIO = 794 / 360;

export default function AeinoLockup({
  variant,
  height,
  alt,
  className = "",
}: AeinoLockupProps) {
  const width = Math.round(height * ASPECT_RATIO);

  return (
    <img
      src={SOURCES[variant]}
      alt={alt}
      aria-hidden={alt === "" ? true : undefined}
      width={width}
      height={height}
      className={`shrink-0 select-none ${className}`.trim()}
      style={{ width, height }}
      draggable={false}
    />
  );
}
