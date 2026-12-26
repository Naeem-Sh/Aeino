/**
 * Aeino brand mark — the green disc with two embracing hands.
 *
 * Single source of truth for logo placement across the public and dashboard
 * surfaces.
 *
 * The asset URL comes from the brand barrel, which imports the file so Vite
 * content-hashes it — see the note there on why nothing brand-related lives
 * in `public/`.
 */
import { aeinoMarkUrl } from "@shared/assets/brand";

type AeinoLogoProps = {
  /** Rendered edge length in pixels. */
  size?: number;
  className?: string;
};

export default function AeinoLogo({ size = 28, className = "" }: AeinoLogoProps) {
  return (
    <img
      src={aeinoMarkUrl}
      alt=""
      aria-hidden="true"
      width={size}
      height={size}
      className={`shrink-0 select-none ${className}`.trim()}
      style={{ width: size, height: size }}
      draggable={false}
    />
  );
}
