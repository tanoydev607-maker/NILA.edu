import React, { useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { AuthResponse, apiRequest, setCsrfToken } from '../api/client';
import { Button, Card, useToast } from '../components/ui';

const DEMO_ACCOUNTS = [
  { label: 'Student (Alice)', email: 'alice@nila.edu' },
  { label: 'Instructor (Dr. Vance)', email: 'teacher@nila.edu' },
  { label: 'Admin', email: 'admin@nila.edu' },
];

export function AuthPage({ onAuthed }: { onAuthed: (res: AuthResponse) => void }) {
  const [params] = useSearchParams();
  const [mode, setMode] = useState<'login' | 'register'>(
    params.get('mode') === 'register' ? 'register' : 'login',
  );
  const [email, setEmail] = useState('alice@nila.edu');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('NilaDemo!2026');
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const navigate = useNavigate();
  const { notify } = useToast();

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (mode === 'register' && password.length < 8) {
      setError('Password must be at least 8 characters.');
      return;
    }
    setLoading(true);
    try {
      const path = mode === 'login' ? '/api/auth/login' : '/api/auth/register';
      const body = mode === 'login' ? { email, password } : { email, name, password };
      const res = await apiRequest<AuthResponse>(path, {
        method: 'POST',
        body: JSON.stringify(body),
      });
      setCsrfToken(res.csrf_token);
      onAuthed(res);
      notify(`Welcome back, ${res.user.name}`, 'success');
      navigate('/dashboard');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-white p-4 text-[#0d0d0d] dark:bg-[#212121] dark:text-[#ececec]">
      <div className="w-full max-w-sm space-y-6">
        <div className="text-center">
          <Link to="/" className="inline-flex items-center gap-2 text-xl font-semibold">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[#0d0d0d] text-sm font-bold text-white dark:bg-white dark:text-[#0d0d0d]">
              N
            </span>
            <span>NILA.edu</span>
          </Link>
          <p className="mt-2 text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
            {mode === 'login' ? 'Welcome back' : 'Create your student account'}
          </p>
        </div>

        <Card>
          <div className="mb-5 grid grid-cols-2 gap-1 rounded-xl bg-black/5 p-1 dark:bg-[#171717]">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError(null);
              }}
              className={`rounded-lg py-1.5 text-sm font-medium ${
                mode === 'login'
                  ? 'bg-white text-[#0d0d0d] dark:bg-[#2f2f2f] dark:text-white'
                  : 'text-[#5d5d5d] dark:text-[#a1a1a1]'
              }`}
            >
              Log in
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setError(null);
              }}
              className={`rounded-lg py-1.5 text-sm font-medium ${
                mode === 'register'
                  ? 'bg-white text-[#0d0d0d] dark:bg-[#2f2f2f] dark:text-white'
                  : 'text-[#5d5d5d] dark:text-[#a1a1a1]'
              }`}
            >
              Sign up
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === 'register' && (
              <div>
                <label htmlFor="auth-name" className="mb-1 block text-xs font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">
                  Full name
                </label>
                <input
                  id="auth-name"
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
                  placeholder="Student Name"
                />
              </div>
            )}

            <div>
              <label htmlFor="auth-email" className="mb-1 block text-xs font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">
                Email address
              </label>
              <input
                id="auth-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
                placeholder="you@nila.edu"
              />
            </div>

            <div>
              <label htmlFor="auth-password" className="mb-1 block text-xs font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">
                Password
              </label>
              <input
                id="auth-password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
              />
            </div>

            {error && (
              <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-500 dark:text-rose-300">
                {error}
              </div>
            )}

            <Button type="submit" disabled={loading} className="w-full">
              {loading ? 'Signing in...' : mode === 'login' ? 'Continue' : 'Create Account'}
            </Button>
          </form>

          {mode === 'login' && (
            <div className="mt-5 border-t border-black/10 pt-4 dark:border-white/10">
              <p className="mb-2 text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">Demo accounts:</p>
              <div className="flex flex-wrap gap-1.5">
                {DEMO_ACCOUNTS.map((acc) => (
                  <button
                    key={acc.email}
                    type="button"
                    onClick={() => {
                      setEmail(acc.email);
                      setPassword('NilaDemo!2026');
                    }}
                    className="rounded-lg border border-black/10 px-2.5 py-1 text-xs text-[#5d5d5d] hover:bg-black/5 dark:border-white/10 dark:text-[#a1a1a1] dark:hover:bg-white/10"
                  >
                    {acc.label}
                  </button>
                ))}
              </div>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
