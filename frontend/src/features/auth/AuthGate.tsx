import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  ShieldCheck,
} from 'lucide-react';
import { AnimatePresence, motion } from 'motion/react';
import { M3ShapeBadge } from '../../components/M3Shapes';
import { ThemeControls } from '../../components/ThemeControls';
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
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [shakeTick, setShakeTick] = useState(0);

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
        setShowPassword(false);
        setStatus('unlocked');
      } else if (res.status === 401) {
        setError(t.auth.invalidPassword);
        setShakeTick((n) => n + 1);
      } else {
        setError(t.auth.networkError);
        setShakeTick((n) => n + 1);
      }
    } catch {
      setError(t.auth.networkError);
      setShakeTick((n) => n + 1);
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
    <div className="flex min-h-screen flex-col bg-surface text-on-surface">
      {/* Minimal top utility bar matching LibraryPage */}
      <header className="mx-auto flex w-full max-w-5xl items-center justify-between gap-3 px-4 pt-5 sm:px-6 sm:pt-6">
        <div className="flex items-center gap-2.5">
          <M3ShapeBadge
            variant="clover4"
            interactive={false}
            className="h-9 w-9 shrink-0 text-primary-container [&_.m3-shape-fg]:text-on-primary-container"
          >
            <BookOpen className="h-4 w-4" />
          </M3ShapeBadge>
          <span className="text-base font-extrabold tracking-tight text-on-surface">
            {t.app.name}
          </span>
        </div>
        <ThemeControls />
      </header>

      {/* Main split M3 Expressive surface */}
      <main className="mx-auto flex w-full max-w-4xl flex-1 items-center justify-center px-4 py-8 sm:px-6 sm:py-12">
        <motion.div
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{
            y: M3_SPRINGS.spatial.default,
            opacity: M3_SPRINGS.effects.default,
          }}
          className="grid w-full overflow-hidden rounded-[32px] border border-outline-variant/50 bg-surface-container p-2.5 shadow-sm md:grid-cols-[1.05fr_1fr] md:gap-2.5"
        >
          {/* Left editorial bookplate (desktop) */}
          <section
            aria-hidden="true"
            className="relative hidden flex-col justify-between overflow-hidden rounded-[24px] bg-surface-container-high/60 p-8 md:flex"
          >
            <M3ShapeBadge
              variant="cookie9"
              interactive={false}
              className="pointer-events-none absolute -bottom-16 -right-14 h-56 w-56 text-primary/12"
            />
            <M3ShapeBadge
              variant="gem"
              interactive={false}
              className="pointer-events-none absolute -left-8 -top-8 h-28 w-28 text-tertiary/12"
            />

            <div className="relative z-10 space-y-6">
              <div className="inline-flex items-center gap-1.5 rounded-full bg-tertiary-container px-3 py-1 text-xs font-bold text-on-tertiary-container">
                <ShieldCheck className="h-3.5 w-3.5" />
                <span>{t.bookmark.shieldActive}</span>
              </div>

              <div className="space-y-3">
                <h2 className="text-3xl font-extrabold leading-[1.12] tracking-tight text-on-surface">
                  {t.app.name}
                </h2>
                <p className="max-w-[30ch] text-sm leading-relaxed text-on-surface-variant">
                  {t.auth.brandTagline}
                </p>
              </div>
            </div>

            <div className="relative z-10 mt-10 flex items-center justify-between gap-4 border-t border-outline-variant/40 pt-5">
              <div className="flex items-center gap-2">
                <M3ShapeBadge
                  variant="cookie9"
                  interactive={false}
                  className="h-7 w-7 text-primary-container [&_.m3-shape-fg]:text-on-primary-container"
                />
                <M3ShapeBadge
                  variant="clover4"
                  interactive={false}
                  className="h-7 w-7 text-secondary-container [&_.m3-shape-fg]:text-on-secondary-container"
                />
                <M3ShapeBadge
                  variant="softBurst"
                  interactive={false}
                  className="h-7 w-7 text-tertiary-container [&_.m3-shape-fg]:text-on-tertiary-container"
                />
              </div>
              <span className="font-mono text-[11px] text-on-surface-variant">
                {t.auth.sessionHint}
              </span>
            </div>
          </section>

          {/* Right sign-in form surface */}
          <motion.section
            key={shakeTick}
            animate={shakeTick > 0 ? { x: [0, -7, 7, -4, 4, 0] } : undefined}
            transition={{ duration: 0.32, ease: 'easeInOut' }}
            className="flex flex-col justify-center rounded-[24px] bg-surface-container-lowest p-6 sm:p-8"
          >
            {/* Compact mobile badge */}
            <div className="mb-5 inline-flex w-fit items-center gap-1.5 rounded-full bg-tertiary-container px-3 py-1 text-xs font-bold text-on-tertiary-container md:hidden">
              <ShieldCheck className="h-3.5 w-3.5" />
              <span>{t.bookmark.shieldActive}</span>
            </div>

            <div className="space-y-1.5">
              <h1 className="text-2xl font-extrabold tracking-tight text-on-surface">
                {t.auth.title}
              </h1>
              <p className="text-sm leading-relaxed text-on-surface-variant">
                {t.auth.subtitle}
              </p>
            </div>

            <form onSubmit={handleSubmit} className="mt-7 space-y-5">
              <div className="space-y-2">
                <label
                  htmlFor="auth-password"
                  className="block text-xs font-bold uppercase tracking-wider text-on-surface-variant"
                >
                  {t.auth.passwordLabel}
                </label>

                <div className="relative">
                  <KeyRound
                    aria-hidden="true"
                    className="pointer-events-none absolute left-4 top-1/2 h-4 w-4 -translate-y-1/2 text-on-surface-variant"
                  />
                  <input
                    id="auth-password"
                    type={showPassword ? 'text' : 'password'}
                    value={password}
                    onChange={(e) => {
                      setPassword(e.target.value);
                      if (error) setError(null);
                    }}
                    placeholder={t.auth.passwordPlaceholder}
                    autoComplete="current-password"
                    autoFocus
                    aria-invalid={Boolean(error)}
                    className={`m3-color-transition h-13 w-full rounded-2xl border bg-surface-container-low pl-11 pr-12 text-sm text-on-surface placeholder:text-on-surface-variant/65 focus:bg-surface-container-lowest focus:outline-none focus:ring-2 ${
                      error
                        ? 'border-error focus:border-error focus:ring-error/20'
                        : 'border-outline-variant/80 focus:border-primary focus:ring-primary/20'
                    }`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? t.auth.hidePassword : t.auth.showPassword}
                    title={showPassword ? t.auth.hidePassword : t.auth.showPassword}
                    className="m3-color-transition absolute right-1.5 top-1/2 flex h-10 w-10 -translate-y-1/2 cursor-pointer items-center justify-center rounded-xl text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
                  >
                    {showPassword ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </button>
                </div>
              </div>

              <AnimatePresence initial={false}>
                {error && (
                  <motion.div
                    role="alert"
                    initial={{ opacity: 0, y: -4 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, y: -4 }}
                    transition={M3_SPRINGS.effects.fast}
                    className="flex items-start gap-2.5 rounded-2xl bg-error-container px-4 py-3 text-xs font-semibold text-on-error-container"
                  >
                    <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                    <span>{error}</span>
                  </motion.div>
                )}
              </AnimatePresence>

              <motion.button
                type="submit"
                disabled={submitting || !password.trim()}
                whileHover={submitting || !password.trim() ? undefined : { scale: 1.01 }}
                whileTap={
                  submitting || !password.trim()
                    ? undefined
                    : { scale: 0.98, borderRadius: '14px' }
                }
                transition={M3_SPRINGS.spatial.fast}
                className="m3-color-transition flex h-12 w-full cursor-pointer items-center justify-center gap-2 rounded-full bg-primary px-6 text-sm font-bold text-on-primary hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-45"
              >
                {submitting ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    <span>{t.auth.submitting}</span>
                  </>
                ) : (
                  <>
                    <span>{t.auth.submit}</span>
                    <ArrowRight className="h-4 w-4" />
                  </>
                )}
              </motion.button>

              <p className="text-center font-mono text-[11px] text-on-surface-variant md:hidden">
                {t.auth.sessionHint}
              </p>
            </form>
          </motion.section>
        </motion.div>
      </main>
    </div>
  );
}
