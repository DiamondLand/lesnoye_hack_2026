import { useState } from 'react';
import {
  Copy,
  Database,
  Download,
  LogOut,
  Monitor,
  Save,
  ShieldCheck,
  SlidersHorizontal,
  Upload,
  UserRound,
} from 'lucide-react';
import './profile.css';
import { api, date, refresh, send, setToken, useApi } from './api';
import type { AuthSession, MapData, Session, Settings, User } from './types';
import { download } from './Photos';
import { Failure, Loading, Modal, ProtectedImage, useAction, useNotice } from './ui';
import { Select } from './Select';
import {
  getTelegramMiniAppData,
  TelegramLoginButton,
  type TelegramConfig,
  type TelegramCredential,
} from './TelegramLogin';
const sections = [
  ['about', 'О себе', UserRound],
  ['preferences', 'Настройки', SlidersHorizontal],
  ['security', 'Вход и безопасность', ShieldCheck],
  ['data', 'Мои данные', Database],
] as const;

export function Profile({
  user,
  onLogout,
  avatarVersion,
}: {
  user: User;
  onLogout: () => void;
  avatarVersion: number;
}) {
  const [section, setSection] = useState<(typeof sections)[number][0]>('about');
  const [name, setName] = useState(user.display_name || '');
  const [bio, setBio] = useState(user.bio || '');
  const [region, setRegion] = useState(user.home_region_code || '');
  const [security, setSecurity] = useState<'password' | 'email' | 'delete' | null>(null);
  const action = useAction();
  const notice = useNotice();
  const regions = useApi<MapData>('/map');
  const settings = useApi<Settings>('/settings');
  const sessions = useApi<AuthSession[]>('/auth/sessions');
  const telegramConfig = useApi<TelegramConfig>('/auth/telegram/config');
  const telegramOnly = user.email.endsWith('@telegram.invalid');
  const home = regions.data?.regions.find((r) => r.region_code === user.home_region_code);
  const dirty =
    name.trim() !== (user.display_name || '') ||
    bio !== (user.bio || '') ||
    region !== (user.home_region_code || '');
  return (
    <div className="traveler-profile">
      <header className="panel traveler-heading">
        <div className="profile-avatar">
          {user.has_avatar ? (
            <ProtectedImage path={`/auth/me/avatar?v=${avatarVersion}`} alt="Ваш аватар" />
          ) : (
            <UserRound size={46} />
          )}
        </div>
        <div className="traveler-identity">
          <h2>{user.display_name || 'Путешественник'}</h2>
          <p>{home && <>{home.name}</>}</p>
          <div className="traveler-photo">
            <label className="button secondary upload-button">
              <Upload size={16} />
              {user.has_avatar ? 'Изменить фото' : 'Добавить фото'}
              <input
                type="file"
                accept="image/jpeg,image/png,image/webp"
                disabled={action.busy}
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = '';
                  if (file)
                    void action.run(async () => {
                      if (file.size > 2 * 1024 * 1024)
                        throw new Error('Выберите изображение до 2 МБ и 4 мегапикселей');
                      const body = new FormData();
                      body.append('file', file);
                      await api('/auth/me/avatar', { method: 'PUT', body });
                      window.dispatchEvent(new Event('avatar-updated'));
                      void refresh();
                      notice('Аватар обновлён');
                    });
                }}
              />
            </label>
            {user.has_avatar && (
              <button
                className="text-button"
                disabled={action.busy}
                onClick={() =>
                  void action.run(async () => {
                    await api('/auth/me/avatar', { method: 'DELETE' });
                    void refresh();
                    notice('Фото удалено');
                  })
                }
              >
                Удалить фото
              </button>
            )}
          </div>
        </div>
        <button
          className="traveler-id"
          title="Скопировать ID"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(String(user.id));
              notice('ID скопирован');
            } catch {
              notice(`Не удалось скопировать ID ${user.id}`);
            }
          }}
        >
          ID для сравнения карт
          <strong>
            {user.id} <Copy size={16} />
          </strong>
        </button>
      </header>
      <nav className="panel traveler-menu" aria-label="Разделы профиля">
        {sections.map(([key, title, Icon]) => (
          <button
            key={key}
            aria-pressed={section === key}
            onClick={() => {
              action.setError(null);
              setSection(key);
            }}
          >
            <Icon size={18} />
            {title}
            {key === 'about' && dirty && <span aria-label="Есть несохранённые изменения">•</span>}
          </button>
        ))}
        <button
          className="text-button profile-logout"
          disabled={action.busy}
          onClick={() =>
            void action.run(async () => {
              await api('/auth/logout/current', { method: 'POST' });
              onLogout();
            })
          }
        >
          <LogOut size={16} />
          Выйти из аккаунта
        </button>
      </nav>
      <div className="profile-sections">
        {action.error && <Failure error={action.error} />}
        {section === 'about' && (
          <form
            className="panel settings-panel form-stack"
            onSubmit={(e) => {
              e.preventDefault();
              void action.run(async () => {
                await send(
                  '/auth/me',
                  {
                    display_name: name.trim() || null,
                    bio: bio || null,
                    home_region_code: region || null,
                  },
                  'PATCH',
                );
                setName(name.trim());
                await refresh();
                notice('Профиль сохранён');
              });
            }}
          >
            <h2>О себе</h2>
            <label>
              Имя
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                maxLength={100}
                placeholder="Как вас зовут?"
                autoComplete="name"
              />
            </label>
            <label>
              <span className="traveler-counter">
                Коротко о себе <small>{bio.length} / 500</small>
              </span>
              <textarea
                rows={3}
                value={bio}
                onChange={(e) => setBio(e.target.value)}
                maxLength={500}
                placeholder="Что вас вдохновляет путешествовать?"
              />
            </label>
            <label>
              Домашний регион
              {regions.error ? (
                <Failure error={regions.error} retry={() => void regions.refetch()} />
              ) : (
                <Select
                  label="Домашний регион"
                  disabled={regions.isPending}
                  value={region}
                  onChange={setRegion}
                  options={[
                    { value: '', label: regions.isPending ? 'Загрузка…' : 'Не указан' },
                    ...(regions.data?.regions || [])
                      .map((r) => ({ value: r.region_code, label: r.name }))
                      .sort((a, b) => a.label.localeCompare(b.label, 'ru')),
                  ]}
                />
              )}
            </label>
            <div className="traveler-save">
              <button className="button primary" disabled={action.busy || !dirty}>
                <Save size={16} />
                Сохранить изменения
              </button>
              {dirty && (
                <button
                  type="button"
                  className="text-button"
                  disabled={action.busy}
                  onClick={() => {
                    setName(user.display_name || '');
                    setBio(user.bio || '');
                    setRegion(user.home_region_code || '');
                  }}
                >
                  Отменить
                </button>
              )}
            </div>
          </form>
        )}
        {section === 'preferences' && (
          <section className="panel settings-panel">
            <h2>Настройки</h2>
            <p className="muted">Изменения сохраняются автоматически</p>
            {settings.isPending ? (
              <Loading />
            ) : settings.error ? (
              <Failure error={settings.error} retry={() => void settings.refetch()} />
            ) : (
              <>
                <div className="setting-row traveler-theme">
                  <span>
                    <strong>Оформление</strong>
                  </span>
                  <Select
                    label="Оформление"
                    value={settings.data.map_theme}
                    disabled={action.busy}
                    onChange={(value) =>
                      void action.run(async () => {
                        await send('/settings', { map_theme: value }, 'PATCH');
                        void refresh();
                        notice('Оформление сохранено');
                      })
                    }
                    options={[
                      { value: 'system', label: 'Как на устройстве' },
                      { value: 'dark', label: 'Тёмное' },
                      { value: 'light', label: 'Светлое' },
                    ]}
                  />
                </div>
                {(
                  [
                    [
                      'email_notifications',
                      'Письма на почту',
                      'Новости и уведомления о путешествиях',
                    ],
                    [
                      'private_profile',
                      'Скрывать мою карту от сравнения',
                      'Другие путешественники не смогут сравнить с вами города',
                    ],
                  ] as const
                ).map(([key, title, description]) => (
                  <label className="setting-row" key={key}>
                    <span>
                      <strong>{title}</strong>
                      <small>{description}</small>
                    </span>
                    <input
                      className="switch"
                      type="checkbox"
                      checked={settings.data[key]}
                      disabled={action.busy}
                      onChange={(e) =>
                        void action.run(async () => {
                          await send('/settings', { [key]: e.target.checked }, 'PATCH');
                          void refresh();
                          notice('Настройки сохранены');
                        })
                      }
                    />
                  </label>
                ))}
              </>
            )}
          </section>
        )}
        {section === 'security' && (
          <section className="panel settings-panel">
            <h2>Вход и безопасность</h2>
            <div className="setting-row">
              <span>
                <strong>Электронная почта</strong>
                <small>
                  {telegramOnly ? 'Email не подключён · используется Telegram' : user.email}
                </small>
              </span>
              <button className="text-button" disabled={!telegramOnly && !user.has_password}
                onClick={() => setSecurity('email')}>
                {telegramOnly ? 'Привязать почту' : 'Изменить'}
              </button>
            </div>
            <div className="setting-row">
              <span>
                <strong>Пароль</strong>
                <small>{telegramOnly ? 'Сначала привяжите почту' : user.has_password
                  ? 'Подтверждение кодом из письма'
                  : 'Создайте пароль для входа по почте и смены адреса'}</small>
              </span>
              <button className="text-button" disabled={telegramOnly} onClick={() => setSecurity('password')}>
                {user.has_password ? 'Изменить' : 'Создать пароль'}
              </button>
            </div>
            <div className="telegram-connection">
              <div className="setting-row">
                <span>
                  <strong>Telegram</strong>
                  <small>
                    {user.telegram_id
                      ? `ID ${user.telegram_id}`
                      : 'Войдите через Telegram на любом устройстве и сохраните один профиль'}
                  </small>
                </span>
                {user.telegram_id ? (
                  <span className="connected-badge">Подключён</span>
                ) : (
                  <TelegramLoginButton
                    config={telegramConfig.data}
                    disabled={action.busy}
                    onCredential={(credential: TelegramCredential) =>
                      void action.run(async () => {
                        const path =
                          'code' in credential
                            ? '/auth/telegram/oauth/link'
                            : '/auth/telegram/link';
                        const linked = await send<User>(path, credential);
                        if (!user.display_name && linked.display_name)
                          setName((current) => current || linked.display_name || '');
                        await refresh();
                        notice('Telegram подключён к вашему профилю');
                      })
                    }
                  />
                )}
              </div>
              {!user.telegram_id && getTelegramMiniAppData() && (
                <p className="muted telegram-mini-hint">
                  Для привязки Telegram используем защищённые данные Mini
                  App
                </p>
              )}
            </div>
            <h3>Активные сеансы</h3>
            {sessions.isPending ? (
              <Loading />
            ) : sessions.error ? (
              <Failure error={sessions.error} retry={() => void sessions.refetch()} />
            ) : (
              sessions.data.map((s) => (
                <div className="session-row" key={s.id}>
                  <Monitor size={20} />
                  <span>
                    <strong>{s.current ? 'Это устройство' : 'Другой сеанс'}</strong>
                    <small title={s.user_agent || ''}>
                      {s.user_agent
                        ?.match(/Edg|Firefox|Chrome|Safari/i)?.[0]
                        .replace('Edg', 'Edge') || 'Браузер'}
                      <br />
                      {s.ip && `${s.ip} · `}
                      {date(s.last_used_at || s.created_at)}
                    </small>
                  </span>
                  <button
                    className="text-button"
                    disabled={action.busy}
                    onClick={() =>
                      void action.run(async () => {
                        await api(`/auth/sessions/${s.id}`, { method: 'DELETE' });
                        if (s.current) onLogout();
                        else {
                          void refresh();
                          notice('Сеанс завершён');
                        }
                      })
                    }
                  >
                    Завершить
                  </button>
                </div>
              ))
            )}
            <button
              className="text-button danger-text"
              disabled={action.busy}
              onClick={() => {
                void action.run(async () => {
                  await api('/auth/logout', { method: 'POST' });
                  onLogout();
                });
              }}
            >
              Выйти на всех устройствах
            </button>
          </section>
        )}
        {section === 'data' && (
          <>
            <section className="panel settings-panel">
              <h2>Мои данные</h2>
              <p className="muted">Скачайте копию данных о путешествиях в формате JSON</p>
              <button
                className="button secondary"
                disabled={action.busy}
                onClick={() =>
                  void action.run(async () => {
                    const data = await api('/profile/export');
                    download(
                      new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }),
                      'punktir-my-travels.json',
                    );
                    notice('Данные выгружены');
                  })
                }
              >
                <Download size={16} />
                Скачать данные
              </button>
            </section>
            <section className="panel settings-panel">
              <h2>Удаление аккаунта</h2>
              <p className="muted">
                Все посещения, поездки и фотографии будут удалены безвозвратно
              </p>
              <button className="text-button danger-text" onClick={() => setSecurity('delete')}>
                Удалить мой аккаунт
              </button>
            </section>
          </>
        )}
      </div>
      {security && (
        <SecurityModal
          kind={security}
          user={user}
          onClose={() => setSecurity(null)}
          onLogout={onLogout}
        />
      )}
    </div>
  );
}
function SecurityModal({
  kind,
  user,
  onClose,
  onLogout,
}: {
  kind: 'password' | 'email' | 'delete';
  user: User;
  onClose: () => void;
  onLogout: () => void;
}) {
  const [email, setEmail] = useState('');
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const firstEmail = kind === 'email' && user.email.endsWith('@telegram.invalid');
  const action = useAction();
  const notice = useNotice();
  return (
    <Modal
      title={
        kind === 'password'
          ? user.has_password ? 'Изменить пароль' : 'Создать пароль'
          : kind === 'email'
            ? firstEmail ? 'Привязать почту' : 'Изменить почту'
            : 'Удалить аккаунт'
      }
      onClose={onClose}
    >
      <form
        className="form-stack"
        onSubmit={(e) => {
          e.preventDefault();
          void action.run(async () => {
            if (!sent) {
              await send(
                kind === 'password'
                  ? '/auth/password/change/code'
                  : kind === 'email'
                    ? '/auth/email/change/code'
                    : '/auth/delete/code',
                kind === 'email' ? { new_email: email } : {},
              );
              setSent(true);
              return;
            }
            if (kind === 'password') {
              const session = await send<Session>('/auth/password/change', {
                current_password: user.has_password ? current : undefined,
                new_password: password,
                code,
              });
              setToken(session.access_token);
            } else if (kind === 'email') {
              await send('/auth/email/change', {
                new_email: email, password: user.has_password ? current : undefined, code,
              });
            } else {
              if (!confirmed) throw new Error('Поставьте отметку, если готовы удалить данные');
              await send('/auth/me', { code }, 'DELETE');
              onLogout();
              return;
            }
            void refresh();
            notice(
              kind === 'password'
                ? 'Пароль изменён, прежние сеансы завершены'
                : firstEmail ? 'Почта привязана. Теперь можно создать пароль' : 'Адрес почты изменён',
            );
            onClose();
          });
        }}
      >
        <p className="muted">
          {kind === 'delete'
            ? 'Удаление нельзя отменить. Перед удалением можно скачать данные в профиле'
            : `Для подтверждения отправим код ${kind === 'email' ? 'на новый адрес' : `на ${user.email}`}`}
        </p>
        {kind === 'email' && (
          <label>
            Новая почта
            <input
              type="email"
              required
              maxLength={254}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setSent(false);
              }}
            />
          </label>
        )}
        {sent && (
          <>
            {kind !== 'delete' && user.has_password && (
              <label>
                Текущий пароль
                <input
                  type="password"
                  autoComplete="current-password"
                  required
                  minLength={8}
                  maxLength={128}
                  value={current}
                  onChange={(e) => setCurrent(e.target.value)}
                />
              </label>
            )}
            {kind === 'password' && (
              <label>
                Новый пароль
                <input
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={8}
                  maxLength={128}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </label>
            )}
            <label>
              Код из письма
              <input
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
            </label>
            {kind === 'delete' && (
              <label className="check-label">
                <input
                  type="checkbox"
                  required
                  checked={confirmed}
                  onChange={(e) => setConfirmed(e.target.checked)}
                />
                Я понимаю, что все мои данные будут удалены
              </label>
            )}
          </>
        )}
        {action.error && <Failure error={action.error} />}
        <button
          className={`button ${kind === 'delete' ? 'danger' : 'primary'}`}
          disabled={action.busy}
        >
          {action.busy
            ? 'Подождите…'
            : !sent
              ? 'Получить код'
              : kind === 'delete'
                ? 'Удалить аккаунт навсегда'
                : 'Применить изменение'}
        </button>
        {sent && (
          <button
            className="text-button"
            type="button"
            onClick={() => {
              setSent(false);
              setCode('');
            }}
          >
            Запросить новый код
          </button>
        )}
      </form>
    </Modal>
  );
}
