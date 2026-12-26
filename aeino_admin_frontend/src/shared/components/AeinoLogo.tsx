/**
 * Aeino brand mark — the green disc with two embracing hands.
 *
 * Admin copy of the mark component. Per ADR 0012 the admin app is a fully
 * separate project, so this duplicates `aeino_frontend`'s component instead of
 * importing across projects.
 *
 * The asset URL comes from the brand barrel, which imports the file so Vite
 * content-hashes it — see the note there on why nothing brand-related lives
 * in `public/`.
 */
import { aeinoMarkUrl } from "@shared/assets/brand";

type AeinoLogoProps = {
  /** Rendered edge length in pixels. */
  size?: number;
  style?: React.CSSProperties;
};

export default function AeinoLogo({ size = 24, style }: AeinoLogoProps) {
  return (
    <img
      src={aeinoMarkUrl}
      alt=""
      aria-hidden="true"
      width={size}
      height={size}
      draggable={false}
      style={{ width: size, height: size, flexShrink: 0, userSelect: "none", ...style }}
    />
  );
}
