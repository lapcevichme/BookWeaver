import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Lock } from 'lucide-react';
import { motion } from 'motion/react';
import { useI18n } from '../../i18n/I18nContext';
import { M3_SPRINGS } from '../../theme/m3Tokens';

interface AuthStatusResponse {
  auth_required: boolean;
  authenticated: boolean;
}

interface AuthGateProps {
  children: ReactNode;
}

export function AuthGate({ children }: AuthGateProps) {
  const { t } = useI18n();
  const [status, setStatus] = useState<'checking' | 'unlocked' | 'locked'>('checking');
  const [password, setPassword] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    fetch('/api/v1/auth/status')
      .then(async (res) => {
        if (!res.ok) return { auth_required: false, authenticated: true } as AuthStatusResponse;
        return (await res.json()) as AuthStatusResponse;
      })
      .then((data) => {
        if (!active) return;
        setStatus(data.auth_required && !data.authenticated ? 'locked' : 'unlocked');
      })
      .catch(() => {
        if (!active) return;
        setStatus('unlocked');
      });
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!password.trim() || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password }),
      });
      if (res.ok) {
        setPassword('');
        setStatus('unlocked');
      } else if (res.status === 401) {
        setError(t.auth.invalidPassword);
      } else {
        setError(t.auth.networkError);
      }
    } catch {
      setError(t.auth.networkError);
    } finally {
      setSubmitting(false);
    }
  };

  if (status === 'checking') {
    return <div className="min-h-screen bg-surface" />;
  }

  if (status === 'unlocked') {
    return <>{children}</>;
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-surface px-4 py-10 text-on-surface">
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{
          y: M3_SPRINGS.spatial.default,
          opacity: M3_SPRINGS.effects.default,
        }}
        className="w-full max-w-sm rounded-[28px] border border-outline-variant/50 bg-surface-container p-6 shadow-sm sm:p-8"
      >
        <div className="mb-6 flex flex-col items-center text-center">
          <div className="mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-primary-container text-on-primary-container">
            <Lock className="h-6 w-6" />
          </div>
          <h1 className="text-xl font-extrabold tracking-tight text-on-surface">
            {t.auth.title}
          </h1>
          <p className="mt-1.5 text-sm text-on-surface-variant">{t.auth.subtitle}</p>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder={t.auth.passwordPlaceholder}
            autoComplete="current-password"
            autoFocus
            className="h-12 w-full rounded-full border border-outline-variant/70 bg-surface-container-lowest px-5 text-sm text-on-surface placeholder:text-on-surface-variant/70 focus:border-primary focus:outline-none"
          />

          {error && (
            <div className="rounded-2xl bg-error-container px-4 py-2.5 text-xs font-medium text-on-error-container">
              {error}
            </div>
          )}

          <motion.button
            type="submit"
            disabled={submitting || !password.trim()}
            whileTap={{ scale: 0.97, borderRadius: '14px' }}
            transition={M3_SPRINGS.spatial.fast}
            className="m3-color-transition flex h-12 w-full cursor-pointer items-center justify-center rounded-full bg-primary px-6 text-sm font-bold text-on-primary hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? t.auth.submitting : t.auth.submit}
          </motion.button>
        </form>
      </motion.div>
    </div>
  );
}
