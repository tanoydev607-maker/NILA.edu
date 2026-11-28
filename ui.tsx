import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { clsx } from 'clsx';
import { X } from 'lucide-react';

export function Card({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={clsx(
        'rounded-2xl border border-black/10 bg-[#fafafa] p-5 dark:border-white/10 dark:bg-[#262626]',
        className,
      )}
    >
      {children}
    </div>
  );
}

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'teal';

export function Button({
  variant = 'primary',
  size = 'md',
  className,
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: 'sm' | 'md';
}) {
  const styles: Record<ButtonVariant, string> = {
    primary:
      'bg-[#0d0d0d] text-white hover:bg-[#2a2a2a] disabled:opacity-40 dark:bg-white dark:text-[#0d0d0d] dark:hover:bg-[#e5e5e5]',
    teal:
      'bg-[#10a37f] text-white hover:bg-[#0d8c6d] disabled:opacity-40',
    secondary:
      'border border-black/15 bg-white text-[#0d0d0d] hover:bg-[#f4f4f4] dark:border-white/15 dark:bg-[#2f2f2f] dark:text-[#ececec] dark:hover:bg-[#3a3a3a]',
    ghost:
      'text-[#5d5d5d] hover:bg-black/5 hover:text-[#0d0d0d] dark:text-[#a1a1a1] dark:hover:bg-white/10 dark:hover:text-white',
    danger:
      'bg-[#dc2626] text-white hover:bg-[#b91c1c] disabled:opacity-40',
  };
  return (
    <button
      className={clsx(
        'inline-flex items-center justify-center gap-2 rounded-xl font-medium transition-colors cursor-pointer disabled:cursor-not-allowed',
        size === 'sm' ? 'px-3 py-1.5 text-xs' : 'px-4 py-2 text-sm',
        styles[variant],
        className,
      )}
      {...props}
    >
      {children}
    </button>
  );
}

type BadgeTone = 'slate' | 'indigo' | 'teal' | 'emerald' | 'amber' | 'rose';

export function Badge({
  tone = 'slate',
  children,
  className,
}: {
  tone?: BadgeTone;
  children: React.ReactNode;
  className?: string;
}) {
  const tones: Record<BadgeTone, string> = {
    slate: 'bg-black/5 text-[#5d5d5d] dark:bg-white/10 dark:text-[#a1a1a1]',
    indigo: 'bg-black/8 text-[#0d0d0d] dark:bg-white/12 dark:text-[#ececec]',
    teal: 'bg-[#10a37f]/15 text-[#0d8c6d] dark:text-[#34d399]',
    emerald: 'bg-[#10a37f]/15 text-[#0d8c6d] dark:text-[#34d399]',
    amber: 'bg-amber-500/15 text-amber-700 dark:text-amber-300',
    rose: 'bg-rose-500/15 text-rose-700 dark:text-rose-300',
  };
  return (
    <span
      className={clsx(
        'inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium',
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="w-full max-w-lg rounded-2xl border border-black/10 bg-white p-6 dark:border-white/10 dark:bg-[#262626]">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="rounded-lg p-1 text-[#5d5d5d] hover:bg-black/5 dark:text-[#a1a1a1] dark:hover:bg-white/10"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

interface ToastItem {
  id: number;
  message: string;
  tone: 'success' | 'error' | 'info';
}

const ToastCtx = createContext<{ notify: (message: string, tone?: 'success' | 'error' | 'info') => void }>({
  notify: () => {},
});

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const notify = useCallback((message: string, tone: 'success' | 'error' | 'info' = 'info') => {
    const id = Date.now() + Math.random();
    setItems((prev) => [...prev, { id, message, tone }]);
    setTimeout(() => {
      setItems((prev) => prev.filter((x) => x.id !== id));
    }, 4500);
  }, []);

  return (
    <ToastCtx.Provider value={{ notify }}>
      {children}
      <div aria-live="polite" className="fixed right-4 bottom-4 z-50 flex max-w-sm flex-col gap-2">
        {items.map((t) => (
          <div
            key={t.id}
            role="status"
            className={clsx(
              'flex items-center justify-between gap-3 rounded-xl border px-4 py-3 text-sm',
              t.tone === 'error' &&
                'border-rose-500/30 bg-[#2f1d1d] text-rose-200',
              t.tone === 'success' &&
                'border-[#10a37f]/30 bg-[#1a2e28] text-[#a7f3d0]',
              t.tone === 'info' &&
                'border-white/15 bg-[#2f2f2f] text-[#ececec]',
            )}
          >
            <span>{t.message}</span>
            <button
              type="button"
              aria-label="Dismiss notification"
              onClick={() => setItems((prev) => prev.filter((x) => x.id !== t.id))}
              className="opacity-70 hover:opacity-100"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}

export function useToast() {
  return useContext(ToastCtx);
}
