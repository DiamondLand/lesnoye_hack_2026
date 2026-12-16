import { useEffect, useRef, useState } from 'react';
import type { PointerEvent } from 'react';
import { useSearchParams } from 'react-router-dom';
import { ArrowLeft, ArrowRight, BookOpen, Compass, Plus } from 'lucide-react';
import { date, useApi } from './api';
import type { Stamp, User } from './types';
import type { AddVisit } from './Journal';
import { Failure, Loading, Modal } from './ui';
import { heraldry, PassportStamp, stampKey } from './PassportStamp';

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
  useEffect(() => {
    if (!focusStamp) return;
    setOpened(true);
    setFilter(focusKind === 'region' || focusKind === 'landmark' ? focusKind : 'city');
  }, [focusStamp, focusKind]);
  if (result.isPending) return <Loading />;
  if (result.error) return <Failure error={result.error} retry={() => void result.refetch()} />;
  const stamps = result.data
    .filter((s) => s.place.kind === filter)
    .sort(
      (a, b) =>
        a.opened_on.localeCompare(b.opened_on) || a.place.name.localeCompare(b.place.name, 'ru'),
    );
  return (
    <section className="passport-experience" aria-label="Паспорт путешественника">
      <div className="passport-intro">
        <div>
          <h2>Места остаются с вами.</h2>
          <p>Один город — один штамп. Ваша история, страница за страницей.</p>
        </div>
        <button className="button secondary" onClick={() => onAdd()}>
          <Plus size={17} />
          Добавить посещение
        </button>
      </div>
      <div className="passport-desk">
        {!opened ? (
          <button
            className="passport-cover"
            onClick={() => setOpened(true)}
            aria-label="Открыть паспорт путешественника"
          >
            <span className="passport-cover-brand">БЫЛ.</span>
            <span className="passport-cover-title">
              Паспорт
              <br />
              путешественника
            </span>
            <span className="passport-cover-seal">
              <Compass size={84} strokeWidth={0.8} />
            </span>
            <span className="passport-cover-owner">
              {user.display_name || 'Моя история путешествий'}
            </span>
            <div className="passport-partners" aria-label="При поддержке Финуниверситета и РСХБ">
              <span className="partner-wordmark partner-fin"><i aria-hidden="true">Ф</i><b>Финуниверситет</b></span>
              <span className="partner-wordmark partner-rshb"><i aria-hidden="true">Р</i><b>РСХБ</b></span>
            </div>
            <span className="passport-cover-action">
              Открыть паспорт <ArrowRight size={17} />
            </span>
          </button>
        ) : (
          <>
            <div className="passport-tools">
              <div className="segmented" aria-label="Раздел паспорта">
                {[
                  ['city', 'Города'],
                  ['region', 'Регионы'],
                  ['landmark', 'Места'],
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
                className="text-button"
                onClick={() => {
                  setOpened(false);
                  setParams({}, { replace: true });
                }}
              >
                Закрыть паспорт
              </button>
            </div>
            <PassportBook
              key={`${filter}-${single}-${focusStamp}-${stamps.map((s) => `${stampKey(s)}:${s.opened_on}`).join('|')}`}
              stamps={stamps}
              user={user}
              single={single}
              focusStamp={focusStamp}
              onSelect={setSelected}
              onAdd={onAdd}
            />
          </>
        )}
      </div>
      <p className="passport-footnote">
        Штампы и даты берём из вашей истории посещений. Нажмите на штамп, чтобы рассмотреть его.
      </p>
      {selected && (
        <Modal title={selected.place.name} onClose={() => setSelected(null)}>
          <div className="passport-stamp-detail">
            <PassportStamp key={stampKey(selected)} stamp={selected} large />
            <p>Первое посещение: {date(selected.opened_on)}</p>
            {heraldry[selected.place.place_id || ''] ? (
              <a
                href={heraldry[selected.place.place_id || ''].source}
                target="_blank"
                rel="noreferrer"
              >
                Герб и сведения об изображении · Wikimedia Commons
              </a>
            ) : (
              selected.place.kind === 'city' && (
                <p className="muted">
                  Герб этого города пока не добавлен. На штампе — его инициал.
                </p>
              )
            )}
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
  const [page, setPage] = useState(() => {
    const index = stamps.findIndex((stamp) => stampKey(stamp) === focusStamp);
    return index < 0 ? 0 : Math.floor((1 + Math.floor(index / 4)) / step) * step;
  });
  const [turn, setTurn] = useState<{ to: number; direction: 'next' | 'previous' } | null>(null);
  const turnLock = useRef(false);
  const gesture = useRef<{ x: number; y: number } | null>(null);
  const suppressClick = useRef(false);
  const count = Math.max(2, 1 + Math.ceil(stamps.length / 4));
  const total = single ? count : Math.ceil(count / 2) * 2;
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
    const timer = setTimeout(() => {
      setPage(turn.to);
      setTurn(null);
      turnLock.current = false;
    }, 760);
    return () => clearTimeout(timer);
  }, [turn]);
  const finish = () => {
    if (!turn) return;
    setPage(turn.to);
    setTurn(null);
    turnLock.current = false;
  };
  const renderPage = (index: number, decorative = false) => (
    <div className={`passport-paper ${index % 2 ? 'paper-right' : 'paper-left'}`}>
      <header>
        <span>БЫЛ.</span>
        <span>{index === 0 ? 'Паспорт путешественника' : 'Отметки о посещении'}</span>
      </header>
      {index === 0 ? (
        <div className="passport-owner-page">
          <Compass size={58} strokeWidth={0.85} />
          <span className="passport-owner-caption">Этот паспорт принадлежит</span>
          <h3>{user.display_name || 'Путешественнику'}</h3>
          <div className="passport-owner-rule" />
          <p>
            Пусть будет больше мест,
            <br />к которым хочется вернуться.
          </p>
          <span className="passport-owner-count">
            Штампов в разделе: <strong>{stamps.length}</strong>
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
          <p>Отметьте посещение — и на странице появится первый штамп.</p>
          <button
            className="passport-paper-add"
            tabIndex={decorative ? -1 : 0}
            onClick={() => onAdd()}
          >
            Я здесь был <Plus size={15} />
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
    if (!gesture.current) return;
    const dx = event.clientX - gesture.current.x;
    const dy = event.clientY - gesture.current.y;
    gesture.current = null;
    if (Math.abs(dx) > 55 && Math.abs(dx) > Math.abs(dy) * 1.4) {
      suppressClick.current = true;
      changePage(dx < 0 ? 1 : -1);
    }
  };
  return (
    <div
      className="passport-reader"
      tabIndex={0}
      role="group"
      aria-label="Страницы паспорта. Используйте стрелки влево и вправо."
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
          if (e.pointerType === 'touch') gesture.current = { x: e.clientX, y: e.clientY };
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
            onAnimationEnd={finish}
          >
            <div className="passport-sheet-front">
              {renderPage(single ? page : turn.direction === 'next' ? page + 1 : page, true)}
            </div>
            <div className="passport-sheet-back">
              {renderPage(
                single ? turn.to : turn.direction === 'next' ? turn.to : turn.to + 1,
                true,
              )}
            </div>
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
