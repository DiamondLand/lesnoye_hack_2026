import { useState } from 'react';
import { ArrowRight, MapPin, Eye, EyeOff } from 'lucide-react';
import { send, setToken, queryClient, statusText, useApi } from './api';
import type { Session } from './types';
import { Failure, useAction } from './ui';
import {
  getTelegramMiniAppData,
  TelegramLoginButton,
  type TelegramConfig,
  type TelegramCredential,
} from './TelegramLogin';
const authRoute = 'M223.6 261.7 L285.2 332.4 L366.4 379.3 L699.1 535.2 L998.3 589';
const authStops: [number, number, string][] = [
  [223.6, 261.7, 'Москва'],
  [285.2, 332.4, 'Казань'],
  [366.4, 379.3, 'Екатеринбург'],
  [699.1, 535.2, 'Иркутск'],
  [998.3, 589, 'Владивосток'],
];
export function Auth({ onLogin }: { onLogin: () => void }) {
  const [mode, setMode] = useState<'login' | 'register' | 'password'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [code, setCode] = useState('');
  const [sent, setSent] = useState(false);
  const [show, setShow] = useState(false);
  const [sentAt, setSentAt] = useState(0);
  const [deliveryMessage, setDeliveryMessage] = useState('');
  const { busy, error, run, setError } = useAction();
  const telegramConfig = useApi<TelegramConfig>('/auth/telegram/config');
  const miniAppData = getTelegramMiniAppData();
  const title =
    mode === 'login'
      ? 'С возвращением'
      : mode === 'register'
        ? 'Ваша история начинается здесь'
        : 'Восстановить доступ';
  function change(next: typeof mode) {
    setMode(next);
    setSent(false);
    setPassword('');
    setCode('');
    setDeliveryMessage('');
    setError(null);
  }
  async function login(session: Session) {
    setToken(session.access_token);
    queryClient.clear();
    onLogin();
  }
  function continueWithTelegram(credential: TelegramCredential) {
    void run(async () => {
      const path = 'code' in credential ? '/auth/telegram/oauth' : '/auth/telegram';
      await login(await send<Session>(path, credential));
    });
  }
  return (
    <main className="auth-page">
      <section className="auth-story">
        <a href="#/" className="brand">
          Пунктир<span>·</span>
        </a>
        <svg className="auth-route" viewBox="0 0 1200 630" aria-hidden="true">
          <image href="/russia-outline.svg" width="1200" height="630" />
          <defs>
            <mask
              id="auth-route-reveal"
              maskUnits="userSpaceOnUse"
              x="0"
              y="0"
              width="1200"
              height="630"
            >
              <path className="auth-route-draw" pathLength={1} d={authRoute} />
            </mask>
          </defs>
          <path className="auth-route-dots" d={authRoute} mask="url(#auth-route-reveal)" />
          {authStops.map(([x, y, name], i) => (
            <g key={name} className="auth-stop" style={{ animationDelay: `${0.3 + i * 0.55}s` }}>
              <circle cx={x} cy={y} r="5" />
              <text x={x} y={y - 14} textAnchor="middle">
                {name}
              </text>
            </g>
          ))}
        </svg>
        <div className="auth-story-copy">
          <span className="story-tag">
            <MapPin size={16} /> Места остаются с нами
          </span>
          <h1>
            Вся страна
            <br />
            Твоя история
          </h1>
          <p>
            Соберите места, в которых побывали,
            <br />и моменты, к которым хочется вернуться
          </p>
        </div>
        <p className="auth-caption">Личная карта ваших путешествий по России</p>
      </section>
      <section className="auth-form-wrap">
        <form
          className="auth-form"
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              if (mode !== 'login' && !sent) {
                const response = await send<{ message: string }>('/auth/code', {
                  email,
                  purpose: mode,
                });
                setDeliveryMessage(response.message);
                setSent(true);
                setSentAt(Date.now());
                return;
              }
              await login(
                await send<Session>(
                  `/auth/${mode}`,
                  mode === 'login'
                    ? { email, password }
                    : mode === 'register'
                      ? {
                          email,
                          password,
                          code,
                        }
                      : { email, new_password: password, code },
                ),
              );
            });
          }}
        >
          <div className="small-brand">
            Пунктир<span>·</span>
          </div>
          <h2>{title}</h2>
          <p className="muted">
            {mode === 'login'
              ? 'Войдите, чтобы продолжить путешествие'
              : mode === 'register'
                ? 'Отмечайте открытия и сохраняйте впечатления'
                : 'Отправим код подтверждения на вашу почту'}
          </p>
          <label>
            Электронная почта
            <input
              type="email"
              autoComplete="email"
              required
              maxLength={254}
              value={email}
              onChange={(e) => {
                setEmail(e.target.value);
                setSent(false);
              }}
              placeholder="you@example.ru"
            />
          </label>
          {(mode === 'login' || sent) && (
            <>
              <label>
                {mode === 'password' ? 'Новый пароль' : 'Пароль'}
                <div className="password-field">
                  <input
                    type={show ? 'text' : 'password'}
                    required
                    minLength={8}
                    maxLength={128}
                    autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Не меньше 8 символов"
                  />
                  <button
                    type="button"
                    className="icon-button"
                    aria-label={show ? 'Скрыть пароль' : 'Показать пароль'}
                    onClick={() => setShow(!show)}
                  >
                    {show ? <EyeOff /> : <Eye />}
                  </button>
                </div>
              </label>
              {sent && (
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
                    placeholder="6 цифр"
                  />
                  <small>
                    {statusText(deliveryMessage)}
                    <br />
                    Код действует 10 минут
                  </small>
                </label>
              )}
            </>
          )}
          {error && <Failure error={error} />}
          <button className="button primary" disabled={busy}>
            {busy
              ? 'Подождите…'
              : mode === 'login'
                ? 'Войти'
                : !sent
                  ? 'Получить код'
                  : mode === 'register'
                    ? 'Создать аккаунт'
                    : 'Сохранить пароль'}
            <ArrowRight size={18} />
          </button>
          <div className="auth-divider">
            <span>или</span>
          </div>
          <TelegramLoginButton
            config={telegramConfig.data}
            disabled={busy}
            onCredential={continueWithTelegram}
          />
          {!miniAppData && !telegramConfig.data?.client_id && (
            <small className="telegram-config-hint">
              Для браузерного входа администратору нужно указать Telegram Bot Token в настройках
              backend
            </small>
          )}
          {sent && (
            <button
              className="text-button"
              type="button"
              disabled={busy}
              onClick={() =>
                void run(async () => {
                  if (Date.now() - sentAt < 60_000)
                    throw new Error('Повторная отправка доступна через минуту после предыдущей');
                  const response = await send<{ message: string }>('/auth/code', {
                    email,
                    purpose: mode,
                  });
                  setDeliveryMessage(response.message);
                  setSentAt(Date.now());
                })
              }
            >
              Отправить код ещё раз
            </button>
          )}
          {mode === 'login' ? (
            <>
              <button className="text-button" type="button" onClick={() => change('password')}>
                Не помню пароль
              </button>
              <div className="auth-switch">
                Ещё нет аккаунта?{' '}
                <button type="button" className="text-button" onClick={() => change('register')}>
                  Зарегистрироваться
                </button>
              </div>
            </>
          ) : (
            <button className="text-button" type="button" onClick={() => change('login')}>
              Вернуться ко входу
            </button>
          )}
        </form>
      </section>
    </main>
  );
}
