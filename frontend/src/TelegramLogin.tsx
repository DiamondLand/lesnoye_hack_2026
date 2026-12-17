import { useEffect, useState } from 'react';
import { Send } from 'lucide-react';

export type TelegramCredential =
  { init_data: string } | { code: string; redirect_uri: string; code_verifier: string };

export interface TelegramConfig {
  enabled: boolean;
  client_id: string | null;
}

declare global {
  interface Window {
    Telegram?: {
      WebApp?: { initData?: string; ready: () => void; expand: () => void };
    };
  }
}

const CALLBACK_PATH = '/telegram-callback.html';
const PENDING_KEY = 'byl.telegram.oauth';

export function getTelegramMiniAppData(): string | null {
  const webApp = window.Telegram?.WebApp;
  const initData = webApp?.initData?.trim();
  if (!webApp || !initData) return null;
  webApp.ready();
  webApp.expand();
  return initData;
}

type Props = {
  config?: TelegramConfig;
  disabled?: boolean;
  onCredential: (credential: TelegramCredential) => void;
};

function randomState() {
  const bytes = new Uint8Array(24);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('');
}
async function codeChallenge(verifier: string) {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(verifier));
  return btoa(String.fromCharCode(...new Uint8Array(hash)))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '');
}

/** Browser OAuth and Telegram Mini App login share one button but use separate proofs. */
export function TelegramLoginButton({ config, disabled, onCredential }: Props) {
  const miniApp = getTelegramMiniAppData();
  const [busy, setBusy] = useState(false);
  const configured = Boolean(config?.client_id);

  useEffect(() => {
    const receive = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.data?.type !== 'telegram-oauth') return;
      const pending = sessionStorage.getItem(PENDING_KEY);
      sessionStorage.removeItem(PENDING_KEY);
      setBusy(false);
      if (!pending) return;
      const expected = JSON.parse(pending) as {
        state: string;
        redirectUri: string;
        verifier: string;
      };
      if (event.data.state !== expected.state || !event.data.code) return;
      onCredential({
        code: event.data.code,
        redirect_uri: expected.redirectUri,
        code_verifier: expected.verifier,
      });
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, [onCredential]);

  const open = () => {
    if (miniApp) {
      onCredential({ init_data: miniApp });
      return;
    }
    const clientId = Number(config?.client_id);
    if (!Number.isSafeInteger(clientId) || clientId <= 0) return;
    const popup = window.open('', 'telegram-oauth', 'popup,width=520,height=720');
    if (!popup) return;
    setBusy(true);
    void (async () => {
      try {
        const state = randomState();
        const verifier = randomState() + randomState();
        const redirectUri = `${window.location.origin}${CALLBACK_PATH}`;
        const challenge = await codeChallenge(verifier);
        const params = new URLSearchParams({
          client_id: String(clientId),
          response_type: 'code',
          redirect_uri: redirectUri,
          scope: 'openid profile',
          state,
          code_challenge: challenge,
          code_challenge_method: 'S256',
        });
        sessionStorage.setItem(PENDING_KEY, JSON.stringify({ state, redirectUri, verifier }));
        popup.location.href = `https://oauth.telegram.org/auth?${params.toString()}`;
      } catch {
        popup.close();
        setBusy(false);
      }
    })();
  };

  return (
    <button
      type="button"
      className="telegram-login-button"
      disabled={disabled || busy || (!miniApp && !configured)}
      onClick={open}
    >
      <Send size={17} />
      {busy ? 'Ожидаем подтверждение…' : 'Войти через Telegram'}
    </button>
  );
}
