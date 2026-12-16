import { useEffect, useId, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { MapPin, Search } from 'lucide-react';
import { api } from './api';
import type { Place } from './types';
export const kindName = {
  region: 'Регион',
  city: 'Город',
  landmark: 'Место',
  custom: 'Своя точка',
};
export function PlaceSearch({
  onSelect,
  label = 'Найти место',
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
  const [open, setOpen] = useState(false);
  const id = useId();
  useEffect(() => {
    const t = setTimeout(() => setQ(text.trim()), 250);
    return () => clearTimeout(t);
  }, [text]);
  const result = useQuery({
    queryKey: ['places', q],
    queryFn: ({ signal }) =>
      api<Place[]>(`/places?q=${encodeURIComponent(q)}&limit=12`, { signal }),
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
      <div className="search-input">
        <Search size={18} />
        <input
          id={id}
          type="search"
          value={text}
          placeholder="Город, регион или достопримечательность"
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
            <p>Ищем места…</p>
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
                <MapPin size={18} />
                <span>
                  <strong>{p.name}</strong>
                  <small>
                    {kindName[p.kind]} · {p.region_code}
                  </small>
                </span>
              </button>
            ))
          ) : (
            <p>Место не найдено. Можно добавить свою точку.</p>
          )}
        </div>
      )}
    </div>
  );
}
