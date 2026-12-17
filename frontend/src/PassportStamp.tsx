import { useState } from 'react';
import type { CSSProperties } from 'react';
import { Compass, Landmark } from 'lucide-react';
import type { Stamp } from './types';
import heraldryData from './data/city-heraldry.json';
import './passport.css';

interface Heraldry {
  image: string;
}
export const heraldry: Record<string, Heraldry> = heraldryData;
export function stampKey(stamp: Stamp) {
  return stamp.place.place_id || `${stamp.place.latitude},${stamp.place.longitude}`;
}
export function PassportStamp({ stamp, large = false }: { stamp: Stamp; large?: boolean }) {
  const [failed, setFailed] = useState(false);
  const { place, opened_on } = stamp;
  const arms = place.kind === 'city' ? heraldry[place.place_id || ''] : undefined;
  const identity = stampKey(stamp);
  const hash = [...identity].reduce((n, c) => n + c.charCodeAt(0), 0);
  const style = {
    '--stamp-angle': `${(hash % 11) - 5}deg`,
    '--stamp-ink': ['#365b70', '#724153', '#32665b'][hash % 3],
  } as CSSProperties;
  return (
    <article
      className={`passport-stamp ${large ? 'passport-stamp-large' : ''}`}
      style={style}
      aria-label={`${place.name}, ${opened_on.split('-').reverse().join('.')}`}
    >
      <div className="passport-stamp-rim">
        <span className="passport-stamp-label">Уже были здесь?</span>
        <div className="passport-stamp-emblem">
          {arms && !failed ? (
            <img
              key={arms.image}
              src={arms.image}
              alt={`Герб города ${place.name}`}
              loading={large ? 'eager' : 'lazy'}
              decoding="async"
              referrerPolicy="no-referrer"
              onError={() => setFailed(true)}
            />
          ) : place.kind === 'city' ? (
            <span className="passport-monogram" title="Герб пока недоступен">
              {place.name.slice(0, 1)}
            </span>
          ) : place.kind === 'landmark' ? (
            <Landmark strokeWidth={1.2} />
          ) : (
            <Compass strokeWidth={1.2} />
          )}
        </div>
        <h3>{place.name}</h3>
        <time dateTime={opened_on}>{opened_on.split('-').reverse().join('.')}</time>
        <span className="passport-stamp-code">{place.region_code} / Пунктир</span>
      </div>
    </article>
  );
}
