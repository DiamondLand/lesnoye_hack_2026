import { useId } from 'react';
import './TravelBadge.css';

const artwork: Record<string, string> = {
  first: 'achievement-first-v2',
  cities: 'achievement-cities-v2',
  regions: 'achievement-regions-v2',
  landmarks: 'achievement-landmarks-v2',
  districts: 'achievement-districts-v2',
  collection: 'achievement-collection-v2',
  country: 'achievement-country-v2',
  compass: 'premium-compass-v2',
  crest: 'premium-crest-v2',
};

/** Decorative emblem; the adjacent heading provides its accessible name. */
export function TravelBadge({ kind = 'first' }: { kind?: string }) {
  const paletteId = `badge-palette-${useId().replace(/:/g, '')}`;
  return (
    <svg className="travel-badge" viewBox="0 0 512 512" aria-hidden="true" focusable="false">
      <defs>
        {/* The metal is rich in red, the enamel in green. Keep their highlights separate. */}
        <filter
          id={paletteId}
          x="0"
          y="0"
          width="100%"
          height="100%"
          colorInterpolationFilters="sRGB"
        >
          <feColorMatrix
            type="matrix"
            values="
            .8 .2 0 0 0
            .6 .4 0 0 0
            .2 .8 0 0 0
             0  0 0 1 0"
          />
          <feComponentTransfer>
            <feFuncR type="table" tableValues=".025 .16 .54 .83 1" />
            <feFuncG type="table" tableValues=".05 .28 .67 .91 1" />
            <feFuncB type="table" tableValues=".14 .64 .91 1 1" />
          </feComponentTransfer>
        </filter>
      </defs>
      <image
        href={`/assets/${artwork[kind] || artwork.landmarks}.webp`}
        width="512"
        height="512"
        preserveAspectRatio="xMidYMid meet"
        filter={`url(#${paletteId})`}
      />
    </svg>
  );
}
