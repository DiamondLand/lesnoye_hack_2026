import { useEffect, useId, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Landmark, MapPin, Search } from 'lucide-react';
import { api } from './api';
import type { Place } from './types';

export const kindName: Record<Place['kind'], string> = {
  region: 'Регион',
  city: 'Город',
  landmark: 'Локация',
  custom: 'Локация',
};

type SearchScope = 'all' | 'city' | 'landmark';

export function PlaceSearch({
  onSelect,
  label = 'Найти локацию',
  initial = '',
  onInputChange,
}: {
  onSelect: (place: Place) => void;
  label?: string;
  initial?: string;
  onInputChange?: () => void;
}) {
  const [text, setText] = useState(initial);
  const [q, setQ] = useState('');
  const [scope, setScope] = useState<SearchScope>('all');
  const [open, setOpen] = useState(false);
  const id = useId();
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const result = useQuery({
    queryKey: ['places', q, scope],
    queryFn: ({ signal }) => {
      const kind = scope === 'all' ? '' : `&kind=${scope}`;
      return api<Place[]>(`/places?q=${encodeURIComponent(q)}${kind}&limit=12`, { signal });
    },
    enabled: q.length >= 2,
  });
  return (
    <div
      className="place-search"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      <label htmlFor={id}>{label}</label>
      <div className="place-search-scope" aria-label="Тип локации">
        {(
          [
            ['all', 'Все'],
            ['city', 'Города'],
            ['landmark', 'Локации'],
          ] as const
        ).map(([value, name]) => (
          <button
            type="button"
            key={value}
            className={scope === value ? 'selected' : ''}
            onClick={() => {
              setScope(value);
              setOpen(true);
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="search-input">
        <Search size={18} />
        <input
          id={id}
          type="search"
          value={text}
          placeholder="Город, регион или локация"
          maxLength={200}
          autoComplete="off"
          onFocus={() => setOpen(true)}
          onChange={(e) => {
            setText(e.target.value);
            onInputChange?.();
            setOpen(true);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Escape') setOpen(false);
          }}
        />
      </div>
      {open && q.length >= 2 && (
        <div className="search-results" aria-live="polite">
          {result.isFetching ? (
            <p>Ищем локации…</p>
          ) : result.error ? (
            <p role="alert">{result.error.message}</p>
          ) : result.data?.length ? (
            result.data.map((p) => (
              <button
                type="button"
                key={p.place_id}
                onClick={() => {
                  onSelect(p);
                  setText(p.name);
                  setOpen(false);
                }}
              >
                {p.kind === 'landmark' ? <Landmark size={18} /> : <MapPin size={18} />}
                <span>
                  <strong>{p.name}</strong>
                  <small>
                    {kindName[p.kind]} · {p.region_code}
                  </small>
                </span>
              </button>
            ))
          ) : (
            <p>Локация не найдена — попробуйте другое название</p>
          )}
        </div>
      )}
    </div>
  );
}
