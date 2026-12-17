import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Check, BookOpen } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { api, date } from './api';
import type { Stamp, Visit } from './types';
import { Modal } from './ui';
import { heraldry, PassportStamp } from './PassportStamp';

export function StampCelebration({ visit, onClose }: { visit: Visit; onClose: () => void }) {
  const result = useQuery({
    queryKey: ['/passport', 'saved-visit', visit.id, visit.version],
    queryFn: ({ signal }) => api<Stamp[]>('/passport', { signal }),
    staleTime: Infinity,
  });
  const stamp =
    result.data?.find((s) => s.place.place_id === visit.place_id) ||
    result.data?.find((s) => s.place.place_id === visit.city_id) ||
    result.data?.find((s) => s.place.place_id === visit.region_code);
  return (
    <Modal title="Посещение сохранено" onClose={onClose}>
      <div className="passport-celebration">
        {stamp ? (
          <StampImpression key={`${visit.id}-${stamp.place.place_id}`} stamp={stamp} />
        ) : (
          <div className="passport-celebration-loading" role="status">
            <Check size={36} />
            <p>{visit.name} теперь в вашей истории</p>
            {result.isPending ? (
              <span>Открываем паспорт…</span>
            ) : (
              <span>Штамп появится в паспорте при следующем открытии</span>
            )}
          </div>
        )}
        <p className="passport-celebration-caption">
          {visit.name}
          <span>{date(visit.visited_on)}</span>
        </p>
        {stamp && (
          <p className="passport-celebration-note">
            {stamp.opened_on < visit.visited_on
              ? 'Воспоминание добавлено, а на штампе осталась дата первого посещения'
              : 'Ещё одна локация стала частью вашей истории'}
          </p>
        )}
        <div className="passport-celebration-actions">
          <button className="button secondary" onClick={onClose}>
            Продолжить
          </button>
          <Link
            className="button primary"
            to={
              stamp
                ? `/passport?stamp=${encodeURIComponent(stamp.place.place_id || '')}&kind=${stamp.place.kind}`
                : '/passport'
            }
            onClick={onClose}
          >
            <BookOpen size={17} />
            Мой паспорт
          </Link>
        </div>
      </div>
    </Modal>
  );
}

function StampImpression({ stamp }: { stamp: Stamp }) {
  const [ready, setReady] = useState(false);
  const image = heraldry[stamp.place.place_id || '']?.image;
  useEffect(() => {
    if (!image) {
      setReady(true);
      return;
    }
    let active = true;
    const preload = new Image();
    const done = () => {
      if (active) setReady(true);
    };
    preload.referrerPolicy = 'no-referrer';
    preload.onload = done;
    preload.onerror = done;
    preload.src = image;
    const timer = setTimeout(done, 1800);
    return () => {
      active = false;
      clearTimeout(timer);
      preload.onload = null;
      preload.onerror = null;
    };
  }, [image]);
  return (
    <div
      className={`passport-impression ${ready ? 'impression-ready' : ''}`}
      aria-label={`Штамп ${stamp.place.name} добавлен в паспорт`}
    >
      <div className="passport-impression-paper">
        <span className="passport-impression-heading">Отметки о посещении</span>
        <div className="passport-fresh-ink">
          <PassportStamp stamp={stamp} large />
        </div>
        <span className="passport-impression-folio">Пунктир / Личная география</span>
      </div>
      <div className="passport-stamp-tool" aria-hidden="true">
        <div className="passport-stamp-handle" />
        <div className="passport-stamp-brass" />
        <div className="passport-stamp-base" />
      </div>
      <div className="passport-impact-ring" aria-hidden="true" />
    </div>
  );
}
