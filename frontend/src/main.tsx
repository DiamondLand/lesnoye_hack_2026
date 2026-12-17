import { Component, Suspense, lazy, useEffect, useLayoutEffect, useState } from 'react';
import type { ErrorInfo, ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { QueryClientProvider } from '@tanstack/react-query';
import { HashRouter, Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom';
import {
  Award,
  BookOpen,
  Check,
  Compass,
  Map,
  Menu,
  Plus,
  Search,
  Settings as SettingsIcon,
  Shield,
  Luggage,
  UserRound,
  Users,
  X,
} from 'lucide-react';
import { api, queryClient, setToken, token, useApi } from './api';
import type { Session, Settings, User, Visit } from './types';
import { Auth } from './Auth';
import { Failure, Loading, NoticeContext, ProtectedImage } from './ui';
import { PlaceSearch } from './PlaceSearch';
import { VisitEditor } from './VisitEditor';
import type { VisitSeed } from './VisitEditor';
import { getTelegramMiniAppData } from './TelegramLogin';
import './styles.css';
import './premium.css';
const Dashboard = lazy(() => import('./Dashboard').then((m) => ({ default: m.Dashboard })));
const Diary = lazy(() => import('./Journal').then((m) => ({ default: m.Diary })));
const Trips = lazy(() => import('./Journal').then((m) => ({ default: m.Trips })));
const TripPage = lazy(() => import('./Journal').then((m) => ({ default: m.TripPage })));
const ProgressPage = lazy(() =>
  import('./ProgressPages').then((m) => ({ default: m.ProgressPage })),
);
const Passport = lazy(() => import('./Passport').then((m) => ({ default: m.Passport })));
const StampCelebration = lazy(() =>
  import('./StampCelebration').then((m) => ({ default: m.StampCelebration })),
);
const Profile = lazy(() => import('./Profile').then((m) => ({ default: m.Profile })));
const Comparison = lazy(() => import('./Comparison').then((m) => ({ default: m.Comparison })));
const navigation = [
  {
    path: '/',
    title: 'Моя карта',
    icon: Map,
    subtitle: 'Ваша история путешествий',
  },
  {
    path: '/trips',
    title: 'Путешествия',
    icon: Luggage,
    subtitle: 'Большие дороги и маленькие открытия',
  },
  {
    path: '/progress',
    title: 'Прогресс',
    icon: Award,
    subtitle: 'Достижения и коллекции вашей России',
  },
  {
    path: '/diary',
    title: 'Дневник',
    icon: BookOpen,
    subtitle: 'Сохраните то, что хочется помнить',
  },
  { path: '/passport', title: 'Мой паспорт', icon: Shield, subtitle: 'География вашей истории' },
  {
    path: '/compare',
    title: 'Сравнить карты',
    icon: Users,
    subtitle: 'Общие места и новые идеи для путешествий',
  },
];
function App() {
  const [authenticated, setAuthenticated] = useState(!!token());
  const [notice, setNotice] = useState('');
  const [telegramError, setTelegramError] = useState('');
  const [telegramBusy, setTelegramBusy] = useState(false);
  const settings = useApi<Settings>('/settings', authenticated);
  const preference = authenticated ? (settings.data?.map_theme ?? 'system') : 'system';
  useLayoutEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {
      const theme = preference === 'system' ? (media.matches ? 'dark' : 'light') : preference;
      document.documentElement.dataset.theme = theme;
      document
        .querySelector('meta[name="theme-color"]')
        ?.setAttribute('content', theme === 'dark' ? '#0a0d17' : '#f3f5f9');
    };
    apply();
    if (preference !== 'system') return;
    media.addEventListener('change', apply);
    return () => media.removeEventListener('change', apply);
  }, [preference]);
  useEffect(() => {
    const expire = () => {
      setAuthenticated(false);
      queryClient.clear();
      setNotice('Сеанс завершён — войдите снова');
    };
    window.addEventListener('session-expired', expire);
    return () => window.removeEventListener('session-expired', expire);
  }, []);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(''), 5000);
    return () => clearTimeout(t);
  }, [notice]);
  useEffect(() => {
    if (token()) return;
    const initData = getTelegramMiniAppData();
    if (!initData) return;
    setTelegramBusy(true);
    api<Session>('/auth/telegram', {
      method: 'POST',
      body: JSON.stringify({ init_data: initData }),
    })
      .then((s) => {
        setToken(s.access_token);
        setAuthenticated(true);
      })
      .catch((e) => setTelegramError(e.message))
      .finally(() => setTelegramBusy(false));
  }, []);
  const logout = () => {
    setToken(null);
    queryClient.clear();
    setAuthenticated(false);
    location.hash = '/';
  };
  return (
    <NoticeContext.Provider value={setNotice}>
      {telegramBusy ? (
        <Loading />
      ) : authenticated ? (
        <Workspace onLogout={logout} />
      ) : (
        <>
          <Auth onLogin={() => setAuthenticated(true)} />
          {telegramError && (
            <div className="telegram-error" role="alert">
              {telegramError}
              <br />
              Войдите по почте
            </div>
          )}
        </>
      )}
      {notice && (
        <div className="toast" role="status">
          <Check size={18} />
          {notice}
          <button
            className="icon-button"
            aria-label="Закрыть уведомление"
            onClick={() => setNotice('')}
          >
            <X size={16} />
          </button>
        </div>
      )}
    </NoticeContext.Provider>
  );
}
function Workspace({ onLogout }: { onLogout: () => void }) {
  const user = useApi<User>('/auth/me');
  const location = useLocation();
  const [menu, setMenu] = useState(false);
  const [search, setSearch] = useState(false);
  const [seed, setSeed] = useState<VisitSeed | null>(null);
  const [stampedVisit, setStampedVisit] = useState<Visit | null>(null);
  const [avatarVersion, setAvatarVersion] = useState(0);
  const nav = navigation.find((n) =>
    n.path === '/' ? location.pathname === '/' : location.pathname.startsWith(n.path),
  );
  useEffect(() => {
    const update = () => setAvatarVersion((v) => v + 1);
    window.addEventListener('avatar-updated', update);
    return () => window.removeEventListener('avatar-updated', update);
  }, []);
  useEffect(() => {
    setMenu(false);
    setSearch(false);
    window.scrollTo(0, 0);
    document.title = `${nav?.title || 'Личный кабинет'} — Пунктир`;
  }, [location.pathname, nav?.title]);
  if (user.isPending) return <Loading />;
  if (user.error)
    return (
      <div className="app-error">
        <Failure error={user.error} retry={() => void user.refetch()} />
        <button className="button secondary" onClick={onLogout}>
          Вернуться ко входу
        </button>
      </div>
    );
  const onAdd = (value: VisitSeed = {}) => {
    setSearch(false);
    setSeed(value);
  };
  return (
    <div className="app-shell">
      <a
        className="skip-link"
        href="#main-content"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById('main-content')?.focus();
        }}
      >
        Перейти к содержимому
      </a>
      {menu && (
        <button
          className="sidebar-backdrop"
          aria-label="Закрыть меню"
          onClick={() => setMenu(false)}
        />
      )}
      <aside className={`sidebar ${menu ? 'is-open' : ''}`}>
        <Link className="brand" to="/">
          Пунктир<span>·</span>
        </Link>
        <p className="tagline">Вся страна — твоя история</p>
        <nav aria-label="Основная навигация">
          {navigation.map((n) => (
            <NavLink key={n.path} to={n.path} end={n.path === '/'} title={n.title}>
              <n.icon size={21} />
              <span>{n.title}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="sidebar-art">
            <Compass size={28} />
            <p>
              Больше локаций
              <br />
              Больше историй
            </p>
          </div>
          <NavLink className="settings-link" to="/profile">
            <SettingsIcon size={19} />
            <span>Личный кабинет</span>
          </NavLink>
        </div>
      </aside>
      <div className="workspace">
        <header className="topbar">
          <button
            className="icon-button mobile-menu"
            aria-label="Открыть меню"
            aria-expanded={menu}
            onClick={() => setMenu(!menu)}
          >
            <Menu />
          </button>
          <div className="page-heading">
            <h1>{nav?.path === '/' ? 'Моя Россия' : nav?.title || 'Личный кабинет'}</h1>
            <p>{nav?.subtitle || 'Ваш профиль и настройки'}</p>
          </div>
          <div className="topbar-actions">
            <button
              className="header-search"
              onClick={() => setSearch(!search)}
              aria-expanded={search}
            >
              <Search size={18} />
              <span>Найти локацию</span>
            </button>
            <button className="button primary header-add" onClick={() => onAdd()}>
              <Plus size={17} />
              <span>Уже были здесь?</span>
            </button>
            <Link className="avatar-button" to="/profile" aria-label="Открыть профиль">
              {user.data.has_avatar ? (
                <ProtectedImage path={`/auth/me/avatar?v=${avatarVersion}`} alt="Ваш профиль" />
              ) : (
                <UserRound size={22} />
              )}
            </Link>
          </div>
        </header>
        {search && (
          <div className="global-search panel">
            <PlaceSearch onSelect={(place) => onAdd({ place })} />
            <button
              className="icon-button"
              aria-label="Закрыть поиск"
              onClick={() => setSearch(false)}
            >
              <X />
            </button>
          </div>
        )}
        <main className="content" id="main-content" tabIndex={-1}>
          <Suspense fallback={<Loading />}>
            <div className="page-transition" key={location.pathname}>
              <Routes>
                <Route path="/" element={<Dashboard onAdd={onAdd} />} />
                <Route path="/diary" element={<Diary onAdd={onAdd} />} />
                <Route path="/trips" element={<Trips />} />
                <Route path="/trips/:id" element={<TripPage onAdd={onAdd} />} />
                <Route path="/progress" element={<ProgressPage onAdd={onAdd} />} />
                <Route path="/achievements" element={<ProgressPage onAdd={onAdd} />} />
                <Route path="/collections" element={<ProgressPage onAdd={onAdd} />} />
                <Route path="/passport" element={<Passport user={user.data} onAdd={onAdd} />} />
                <Route path="/compare" element={<Comparison user={user.data} onAdd={onAdd} />} />
                <Route
                  path="/profile"
                  element={
                    <Profile avatarVersion={avatarVersion} user={user.data} onLogout={onLogout} />
                  }
                />
                <Route path="*" element={<Navigate to="/" replace />} />
              </Routes>
            </div>
          </Suspense>
          <footer className="app-footer">
            <span>Пунктир — ваша история путешествий</span>
            <span>Сохраняйте впечатления, открывайте новое</span>
          </footer>
        </main>
      </div>
      <nav className="tabbar" aria-label="Быстрая навигация">
        <NavLink to="/" end>
          <Map size={21} />
          Карта
        </NavLink>
        <NavLink to="/trips">
          <Luggage size={21} />
          Поездки
        </NavLink>
        <button className="tabbar-add" aria-label="Уже были здесь?" onClick={() => onAdd()}>
          <Plus size={25} />
        </button>
        <NavLink to="/diary">
          <BookOpen size={21} />
          Дневник
        </NavLink>
        <button aria-expanded={menu} onClick={() => setMenu(true)}>
          <Menu size={21} />
          Ещё
        </button>
      </nav>
      {seed && <VisitEditor seed={seed} onClose={() => setSeed(null)} onSaved={setStampedVisit} />}
      {stampedVisit && (
        <Suspense fallback={<Loading />}>
          <StampCelebration
            key={stampedVisit.id}
            visit={stampedVisit}
            onClose={() => setStampedVisit(null)}
          />
        </Suspense>
      )}
    </div>
  );
}
class ErrorBoundary extends Component<{ children: ReactNode }, { error: boolean }> {
  state = { error: false };
  static getDerivedStateFromError() {
    return { error: true };
  }
  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Application error', error, info.componentStack);
  }
  render() {
    return this.state.error ? (
      <div className="app-error">
        <h1>Не удалось открыть страницу</h1>
        <p>Ваши сохранённые данные остаются на сервере</p>
        <button className="button primary" onClick={() => window.location.reload()}>
          Обновить страницу
        </button>
      </div>
    ) : (
      this.props.children
    );
  }
}
createRoot(document.getElementById('root')!).render(
  <ErrorBoundary>
    <QueryClientProvider client={queryClient}>
      <HashRouter>
        <App />
      </HashRouter>
    </QueryClientProvider>
  </ErrorBoundary>,
);
