import { useEffect, useMemo, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, BookOpen, Compass, Plus } from 'lucide-react';
import { date, useApi } from './api';
import type { Stamp, User } from './types';
import type { AddVisit } from './Journal';
import { Failure, Loading, Modal } from './ui';
import { PassportStamp, stampKey } from './PassportStamp';
import './passport.css';

function useSinglePage() {
  const [single, setSingle] = useState(() => matchMedia('(max-width: 700px)').matches);
  useEffect(() => {
    const media = matchMedia('(max-width: 700px)');
    const update = () => setSingle(media.matches);
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  return single;
}

export function Passport({ user, onAdd }: { user: User; onAdd: AddVisit }) {
  const result = useApi<Stamp[]>('/passport');
  const [params, setParams] = useSearchParams();
  const focusStamp = params.get('stamp');
  const focusKind = params.get('kind');
  const [filter, setFilter] = useState('city');
  const [opened, setOpened] = useState(false);
  const [selected, setSelected] = useState<Stamp | null>(null);
  const single = useSinglePage();
  const coverRef = useRef<HTMLButtonElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!focusStamp) return;
    setOpened(true);
    setFilter(focusKind === 'region' || focusKind === 'landmark' ? focusKind : 'city');
  }, [focusStamp, focusKind]);
  const stamps = useMemo(
    () =>
      (result.data ?? [])
        .filter((s) => s.place.kind === filter)
        .sort(
          (a, b) =>
            a.opened_on.localeCompare(b.opened_on) ||
            a.place.name.localeCompare(b.place.name, 'ru'),
        ),
    [result.data, filter],
  );
  if (result.isPending) return <Loading />;
  if (result.error) return <Failure error={result.error} retry={() => void result.refetch()} />;
  return (
    <section className="passport-experience" aria-label="Паспорт путешественника">
      <div className="passport-intro">
        <div>
          <h2>Личная география</h2>
        </div>
        <button className="button secondary" onClick={() => onAdd()}>
          <Plus size={17} />
          Добавить посещение
        </button>
      </div>
      <div className="passport-desk" data-open={opened}>
        <div className="passport-hinge">
          <button
            ref={coverRef}
            inert={opened}
            className="passport-cover"
            onClick={() => {
              setOpened(true);
              requestAnimationFrame(() => closeRef.current?.focus({ preventScroll: true }));
            }}
            aria-label="Открыть паспорт путешественника"
          >
            <span className="passport-cover-title">
              Паспорт
              <br />
              путешественника
            </span>
            <span className="passport-cover-owner">
              {user.display_name || 'Моя история путешествий'}
            </span>
            <span className="passport-partners" aria-label="При поддержке Россельхозбанка">
              <span className="passport-support-label">При поддержке:</span>
              <img className="partner-rshb" src="/assets/rshb-logo.svg" alt="Россельхозбанк" />
            </span>
            <span className="passport-cover-action">
              Открыть паспорт <ArrowRight size={17} />
            </span>
          </button>
        </div>
        <div className="passport-tools" inert={!opened}>
          <div className="segmented" aria-label="Раздел паспорта">
            {[
              ['city', 'Города'],
              ['region', 'Регионы'],
              ['landmark', 'Локации'],
            ].map(([value, name]) => (
              <button
                key={value}
                aria-pressed={filter === value}
                className={filter === value ? 'selected' : ''}
                onClick={() => {
                  setParams({}, { replace: true });
                  setFilter(value);
                }}
              >
                {name}
              </button>
            ))}
          </div>
          <button
            ref={closeRef}
            className="text-button"
            onClick={() => {
              setOpened(false);
              requestAnimationFrame(() => coverRef.current?.focus({ preventScroll: true }));
              setParams({}, { replace: true });
            }}
          >
            Закрыть паспорт
          </button>
        </div>
        <div className="passport-content" inert={!opened}>
          <PassportBook
            key={`${filter}-${single}`}
            stamps={stamps}
            user={user}
            single={single}
            focusStamp={focusStamp}
            onSelect={setSelected}
            onAdd={onAdd}
          />
        </div>
      </div>
      {selected && (
        <Modal title={selected.place.name} onClose={() => setSelected(null)}>
          <div className="passport-stamp-detail">
            <PassportStamp key={stampKey(selected)} stamp={selected} large />
            <p>Первое посещение: {date(selected.opened_on)}</p>
          </div>
        </Modal>
      )}
    </section>
  );
}

function PassportBook({
  stamps,
  user,
  single,
  focusStamp,
  onSelect,
  onAdd,
}: {
  stamps: Stamp[];
  user: User;
  single: boolean;
  focusStamp: string | null;
  onSelect: (stamp: Stamp) => void;
  onAdd: AddVisit;
}) {
  const step = single ? 1 : 2;
  const [page, setPage] = useState(0);
  useEffect(() => {
    if (!focusStamp) return;
    const index = stamps.findIndex((stamp) => stampKey(stamp) === focusStamp);
    if (index >= 0) setPage(Math.floor((1 + Math.floor(index / 4)) / step) * step);
  }, [focusStamp, stamps, step]);
  const [turn, setTurn] = useState<{ to: number; direction: 'next' | 'previous' } | null>(null);
  const turnLock = useRef(false);
  const gesture = useRef<{ id: number; x: number; y: number; captured: boolean } | null>(null);
  const suppressClick = useRef(false);
  const count = Math.max(2, 1 + Math.ceil(stamps.length / 4));
  const total = single ? count : Math.ceil(count / 2) * 2;
  useEffect(() => {
    setPage((current) => Math.min(current, total - step));
  }, [total, step]);
  const changePage = (direction: number) => {
    const to = page + direction * step;
    if (turnLock.current || to < 0 || to >= total) return;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
      setPage(to);
      return;
    }
    turnLock.current = true;
    setTurn({ to, direction: direction > 0 ? 'next' : 'previous' });
  };
  useEffect(() => {
    if (!turn) return;
    // Also finish when the browser suspends CSS animation events in a background tab.
    const timer = setTimeout(
      () => {
        setPage(turn.to);
        setTurn(null);
        turnLock.current = false;
      },
      single ? 550 : 850,
    );
    return () => clearTimeout(timer);
  }, [turn, single]);
  const finish = () => {
    if (!turn) return;
    setPage(turn.to);
    setTurn(null);
    turnLock.current = false;
  };
  const renderPage = (index: number, decorative = false) => (
    <div className={`passport-paper ${index % 2 ? 'paper-right' : 'paper-left'}`}>
      <header>
        <span>Пунктир</span>
        <span>{index === 0 ? 'Паспорт путешественника' : 'Отметки о посещении'}</span>
      </header>
      {index === 0 ? (
        <div className="passport-owner-page">
          <Compass size={58} strokeWidth={0.85} />
          <span className="passport-owner-caption">Путешественник</span>
          <h3>{user.display_name || 'Путешественнику'}</h3>
          <div className="passport-owner-rule" />
          <span className="passport-owner-count">
            <strong>{stamps.length}</strong> штампов
          </span>
          <span className="passport-owner-since">
            С вами с {new Date(user.created_at).getFullYear()} года
          </span>
        </div>
      ) : stamps.slice((index - 1) * 4, index * 4).length ? (
        <div className="passport-stamps">
          {stamps.slice((index - 1) * 4, index * 4).map((stamp) => (
            <button
              type="button"
              className="passport-stamp-button"
              key={stampKey(stamp)}
              tabIndex={decorative ? -1 : 0}
              onClick={() => onSelect(stamp)}
              aria-label={`Рассмотреть штамп: ${stamp.place.name}`}
            >
              <PassportStamp stamp={stamp} />
            </button>
          ))}
        </div>
      ) : (
        <div className="passport-blank-page">
          <BookOpen size={36} strokeWidth={1} />
          <h3>Здесь будет ваша история</h3>
          <button
            className="passport-paper-add"
            tabIndex={decorative ? -1 : 0}
            onClick={() => onAdd()}
          >
            Уже были здесь? <Plus size={15} />
          </button>
        </div>
      )}
      <footer>
        <span>Личная география</span>
        <span>{String(index + 1).padStart(2, '0')}</span>
      </footer>
    </div>
  );
  const pointerUp = (event: PointerEvent) => {
    if (!gesture.current || gesture.current.id !== event.pointerId) return;
    const dx = event.clientX - gesture.current.x;
    const dy = event.clientY - gesture.current.y;
    gesture.current = null;
    if (Math.abs(dx) > 38 && Math.abs(dx) > Math.abs(dy) * 1.4) {
      suppressClick.current = true;
      changePage(dx < 0 ? 1 : -1);
    }
  };
  return (
    <div
      className="passport-reader"
      tabIndex={0}
      role="group"
      aria-label="Листайте страницы паспорта стрелками влево и вправо"
      onKeyDown={(e) => {
        if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
          e.preventDefault();
          changePage(e.key === 'ArrowRight' ? 1 : -1);
        }
      }}
    >
      <div
        className={`passport-book ${single ? 'passport-book-single' : ''} ${turn ? 'is-turning' : ''}`}
        onPointerDown={(e) => {
          suppressClick.current = false;
          if (e.pointerType === 'touch' && e.isPrimary && !turn && !gesture.current) {
            gesture.current = { id: e.pointerId, x: e.clientX, y: e.clientY, captured: false };
          }
        }}
        onPointerMove={(e) => {
          const current = gesture.current;
          if (!current || current.id !== e.pointerId || current.captured) return;
          const dx = e.clientX - current.x;
          const dy = e.clientY - current.y;
          if (Math.abs(dx) > 12 && Math.abs(dx) > Math.abs(dy) * 1.3) {
            e.currentTarget.setPointerCapture(e.pointerId);
            current.captured = true;
          }
        }}
        onPointerUp={pointerUp}
        onPointerCancel={() => {
          gesture.current = null;
        }}
        onClickCapture={(e) => {
          if (suppressClick.current || turn) {
            e.preventDefault();
            e.stopPropagation();
            suppressClick.current = false;
          }
        }}
      >
        <div className="passport-static-pages" inert={!!turn}>
          {single ? (
            renderPage(turn ? turn.to : page)
          ) : (
            <>
              {renderPage(turn?.direction === 'previous' ? turn.to : page)}
              {renderPage(turn?.direction === 'next' ? turn.to + 1 : page + 1)}
            </>
          )}
        </div>
        {!single && <div className="passport-binding" aria-hidden="true" />}
        {turn && (
          <div
            className={`passport-turning-sheet turn-${turn.direction}`}
            aria-hidden="true"
            inert
            onAnimationEnd={(event) => {
              if (event.target === event.currentTarget) finish();
            }}
          >
            <div className="passport-sheet-front">
              {renderPage(single ? page : turn.direction === 'next' ? page + 1 : page, true)}
            </div>
            {!single && (
              <div className="passport-sheet-back">
                {renderPage(turn.direction === 'next' ? turn.to : turn.to + 1, true)}
              </div>
            )}
          </div>
        )}
      </div>
      <nav className="passport-pagination" aria-label="Перелистывание паспорта">
        <button
          className="icon-button"
          disabled={page === 0 || !!turn}
          aria-label="Предыдущая страница"
          onClick={() => changePage(-1)}
        >
          <ArrowLeft size={20} />
        </button>
        <span aria-live="polite">
          {single ? `Страница ${page + 1}` : `Страницы ${page + 1}–${Math.min(page + 2, total)}`}{' '}
          <span className="muted">из {total}</span>
        </span>
        <button
          className="icon-button"
          disabled={page + step >= total || !!turn}
          aria-label="Следующая страница"
          onClick={() => changePage(1)}
        >
          <ArrowRight size={20} />
        </button>
      </nav>
      <p className="passport-reader-hint">
        {single
          ? 'Листайте свайпом или стрелками'
          : 'Листайте стрелками — на экране или клавиатуре'}
      </p>
    </div>
  );
}
