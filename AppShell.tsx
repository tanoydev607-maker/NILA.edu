import React, { useEffect, useState } from 'react';
import { Link, NavLink, useNavigate } from 'react-router-dom';
import { clsx } from 'clsx';
import {
  Activity,
  BarChart3,
  BookOpen,
  CalendarClock,
  CheckSquare,
  Eye,
  EyeOff,
  KeyRound,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Shield,
  SquarePen,
  Sun,
  Volume2,
  Wrench,
  X,
} from 'lucide-react';
import { User, apiRequest, setCsrfToken } from '../api/client';
import {
  PRESET_MODELS,
  VIDEO_LENGTH_OPTIONS,
  VideoLengthPreset,
  getAiSettings,
  saveAiSettings,
} from '../lib/aiSettings';
import { Button, Modal } from './ui';

export function AppShell({
  user,
  onLoggedOut,
  children,
}: {
  user: User;
  onLoggedOut: () => void;
  children: React.ReactNode;
}) {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'));
  const [aiModalOpen, setAiModalOpen] = useState(false);
  const [aiModel, setAiModel] = useState(() => getAiSettings().model);
  const [aiKey, setAiKey] = useState(() => getAiSettings().apiKey);
  const [aiLength, setAiLength] = useState<VideoLengthPreset>(() => getAiSettings().videoLength);
  const [showKey, setShowKey] = useState(false);
  const [testingAi, setTestingAi] = useState(false);
  const [aiTestResult, setAiTestResult] = useState<{
    ok: boolean;
    model: string;
    using_custom_key: boolean;
    error: string | null;
  } | null>(null);
  const [testingTts, setTestingTts] = useState(false);
  const [ttsTestResult, setTtsTestResult] = useState<{
    ok: boolean;
    engine: string;
    degraded: boolean;
    duration_s: number;
    sample_rate: number;
    rms: number;
    peak: number;
    error: string | null;
  } | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    document.documentElement.classList.toggle('dark', dark);
  }, [dark]);

  useEffect(() => {
    function syncAi() {
      const s = getAiSettings();
      setAiModel(s.model);
      setAiKey(s.apiKey);
      setAiLength(s.videoLength);
    }
    window.addEventListener('nila-ai-settings-changed', syncAi);
    return () => window.removeEventListener('nila-ai-settings-changed', syncAi);
  }, []);

  async function handleTestAi() {
    saveAiSettings({ model: aiModel, apiKey: aiKey, videoLength: aiLength });
    setTestingAi(true);
    setAiTestResult(null);
    try {
      const res = await apiRequest<{
        ok: boolean;
        model: string;
        using_custom_key: boolean;
        error: string | null;
      }>('/api/assistant/test-ai', {
        method: 'POST',
        body: JSON.stringify({ model: aiModel }),
      });
      setAiTestResult(res);
    } catch (err) {
      setAiTestResult({
        ok: false,
        model: aiModel,
        using_custom_key: Boolean(aiKey.trim()),
        error: err instanceof Error ? err.message : 'Request failed',
      });
    } finally {
      setTestingAi(false);
    }
  }

  async function handleTestTts() {
    setTestingTts(true);
    setTtsTestResult(null);
    try {
      const res = await apiRequest<{
        ok: boolean;
        engine: string;
        degraded: boolean;
        duration_s: number;
        sample_rate: number;
        rms: number;
        peak: number;
        error: string | null;
      }>('/api/assistant/test-tts', { method: 'POST' });
      setTtsTestResult(res);
    } catch (err) {
      setTtsTestResult({
        ok: false,
        engine: 'unknown',
        degraded: true,
        duration_s: 0,
        sample_rate: 0,
        rms: 0,
        peak: 0,
        error: err instanceof Error ? err.message : 'Request failed',
      });
    } finally {
      setTestingTts(false);
    }
  }

  const isPresetModel = PRESET_MODELS.some((m) => m.id === aiModel);

  const navItems = [
    { to: '/dashboard', label: 'NILA Chat', icon: MessageSquare, roles: ['student', 'instructor', 'admin'] },
    { to: '/planner', label: 'Study Planner', icon: CalendarClock, roles: ['student', 'instructor', 'admin'] },
    { to: '/library', label: 'Lesson Library', icon: BookOpen, roles: ['student', 'instructor', 'admin'] },
    { to: '/assessments', label: 'Assessments', icon: CheckSquare, roles: ['student', 'instructor', 'admin'] },
    { to: '/studio', label: 'Instructor Studio', icon: Wrench, roles: ['instructor', 'admin'] },
    { to: '/pipeline', label: 'Video Pipeline', icon: Activity, roles: ['student', 'instructor', 'admin'] },
    { to: '/analytics', label: 'Analytics', icon: BarChart3, roles: ['student', 'instructor', 'admin'] },
    { to: '/admin', label: 'Admin & Audit', icon: Shield, roles: ['admin'] },
  ].filter((item) => item.roles.includes(user.role));

  async function handleLogout() {
    try {
      await apiRequest('/api/auth/logout', { method: 'POST' });
    } catch {
      // clear locally regardless
    }
    setCsrfToken(null);
    onLoggedOut();
    navigate('/login');
  }

  const initials = user.name
    .split(' ')
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-3">
      <div>
        {/* Top Sidebar Controls (ChatGPT Style) */}
        <div className="mb-3 flex items-center justify-between px-1">
          <button
            type="button"
            onClick={() => {
              setCollapsed(true);
              setDrawerOpen(false);
            }}
            aria-label="Collapse sidebar"
            className="hidden rounded-lg p-2 text-[#5d5d5d] hover:bg-black/5 dark:text-[#a1a1a1] dark:hover:bg-white/10 lg:inline-flex"
          >
            <PanelLeftClose className="h-4 w-4" />
          </button>

          <Link
            to={`/dashboard?new=${Date.now()}`}
            onClick={() => setDrawerOpen(false)}
            className="inline-flex flex-1 items-center justify-between rounded-lg px-2.5 py-2 text-sm font-medium text-[#0d0d0d] hover:bg-black/5 dark:text-[#ececec] dark:hover:bg-white/10"
          >
            <span>New chat</span>
            <SquarePen className="h-4 w-4 text-[#5d5d5d] dark:text-[#a1a1a1]" />
          </Link>
        </div>

        <nav aria-label="Main navigation" className="space-y-0.5">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setDrawerOpen(false)}
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition-colors',
                    isActive
                      ? 'bg-black/8 font-medium text-[#0d0d0d] dark:bg-white/10 dark:text-white'
                      : 'text-[#5d5d5d] hover:bg-black/5 hover:text-[#0d0d0d] dark:text-[#a1a1a1] dark:hover:bg-white/5 dark:hover:text-[#ececec]',
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>

      {/* Bottom User Menu */}
      <div className="space-y-2 border-t border-black/10 pt-3 dark:border-white/10">
        <div className="flex items-center gap-2.5 rounded-lg px-2 py-1.5">
          <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[#0d0d0d] text-xs font-semibold text-white dark:bg-[#2f2f2f] dark:text-[#ececec]">
            {initials || 'N'}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium">{user.name}</p>
            <p className="truncate text-[11px] capitalize text-[#5d5d5d] dark:text-[#a1a1a1]">{user.role}</p>
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <Button
            variant="ghost"
            size="sm"
            className="flex-1 justify-start"
            onClick={() => setDark((d) => !d)}
            aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'}
          >
            {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            {dark ? 'Light' : 'Dark'}
          </Button>
          <Button variant="ghost" size="sm" onClick={handleLogout} aria-label="Sign out">
            <LogOut className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-white text-[#0d0d0d] dark:bg-[#212121] dark:text-[#ececec]">
      {/* Desktop Sidebar */}
      {!collapsed && (
        <aside className="sticky top-0 hidden h-screen w-[260px] shrink-0 border-r border-black/10 bg-[#f9f9f9] lg:block dark:border-white/10 dark:bg-[#171717]">
          {sidebarContent}
        </aside>
      )}

      {/* Mobile Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="fixed inset-0 bg-black/60" onClick={() => setDrawerOpen(false)} />
          <aside className="relative z-50 h-full w-[260px] border-r border-black/10 bg-[#f9f9f9] dark:border-white/10 dark:bg-[#171717]">
            <div className="flex justify-end p-2 lg:hidden">
              <button
                type="button"
                onClick={() => setDrawerOpen(false)}
                aria-label="Close sidebar"
                className="rounded-lg p-1.5 hover:bg-black/5 dark:hover:bg-white/10"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {sidebarContent}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Minimal ChatGPT-style top bar */}
        <header className="sticky top-0 z-20 flex h-12 items-center justify-between border-b border-black/5 bg-white px-4 dark:border-white/5 dark:bg-[#212121]">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-lg p-1.5 text-[#5d5d5d] hover:bg-black/5 lg:hidden dark:text-[#a1a1a1] dark:hover:bg-white/10"
            >
              <Menu className="h-5 w-5" />
            </button>
            {collapsed && (
              <button
                type="button"
                onClick={() => setCollapsed(false)}
                aria-label="Expand sidebar"
                className="hidden rounded-lg p-1.5 text-[#5d5d5d] hover:bg-black/5 lg:inline-flex dark:text-[#a1a1a1] dark:hover:bg-white/10"
              >
                <PanelLeftOpen className="h-4 w-4" />
              </button>
            )}
            <Link to="/dashboard" className="text-sm font-semibold tracking-tight">
              NILA.edu
            </Link>
            <span className="rounded-md border border-black/10 px-1.5 py-0.5 text-[11px] text-[#5d5d5d] dark:border-white/10 dark:text-[#a1a1a1]">
              ManimGL + A02/A07
            </span>
          </div>

          <div className="flex items-center gap-2">
            <select
              aria-label="Gemini model"
              value={aiModel}
              onChange={(e) => {
                if (e.target.value === '__custom__') {
                  setAiModalOpen(true);
                  return;
                }
                setAiModel(e.target.value);
                saveAiSettings({ model: e.target.value });
              }}
              className="hidden rounded-lg border border-black/10 bg-[#f4f4f4] px-2.5 py-1 text-xs font-medium text-[#0d0d0d] sm:inline-block dark:border-white/10 dark:bg-[#2f2f2f] dark:text-[#ececec]"
            >
              {!isPresetModel && <option value={aiModel}>{aiModel}</option>}
              {PRESET_MODELS.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label}
                </option>
              ))}
              <option value="__custom__">Custom model ID…</option>
            </select>

            <button
              type="button"
              onClick={() => setAiModalOpen(true)}
              aria-label="Configure AI model, API key, and voice"
              className="inline-flex items-center gap-1.5 rounded-lg border border-black/10 bg-white px-2.5 py-1 text-xs font-medium text-[#0d0d0d] hover:bg-black/5 dark:border-white/10 dark:bg-[#262626] dark:text-[#ececec] dark:hover:bg-white/10"
            >
              <KeyRound className="h-3.5 w-3.5 text-[#10a37f]" />
              <span className="hidden sm:inline">{aiKey ? 'Custom Key' : 'API Key & Voice'}</span>
            </button>

            <Link
              to={`/dashboard?new=${Date.now()}`}
              className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 text-xs font-medium text-[#5d5d5d] hover:bg-black/5 lg:hidden dark:text-[#a1a1a1] dark:hover:bg-white/10"
            >
              <SquarePen className="h-3.5 w-3.5" />
              New
            </Link>
          </div>
        </header>

        <main className="min-w-0 flex-1 p-4 sm:p-6">{children}</main>
      </div>

      <Modal open={aiModalOpen} onClose={() => setAiModalOpen(false)} title="AI Model, Custom API Key & Voice">
        <div className="space-y-4 text-xs">
          <div className="space-y-1.5">
            <label className="block font-medium text-[#0d0d0d] dark:text-[#ececec]" htmlFor="ai-preset-select">
              Gemini Model Preset
            </label>
            <select
              id="ai-preset-select"
              value={isPresetModel ? aiModel : '__custom__'}
              onChange={(e) => {
                if (e.target.value !== '__custom__') {
                  setAiModel(e.target.value);
                }
              }}
              className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
            >
              {PRESET_MODELS.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.label} ({m.id})
                </option>
              ))}
              {!isPresetModel && <option value="__custom__">Custom ({aiModel})</option>}
            </select>
          </div>

          <div className="space-y-1.5">
            <label className="block font-medium text-[#0d0d0d] dark:text-[#ececec]" htmlFor="ai-model-id">
              Model ID (preset or custom)
            </label>
            <input
              id="ai-model-id"
              type="text"
              value={aiModel}
              onChange={(e) => setAiModel(e.target.value)}
              placeholder="gemini-3.1-flash-lite"
              className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 font-mono text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
            />
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <label className="font-medium text-[#0d0d0d] dark:text-[#ececec]" htmlFor="ai-custom-key">
                Custom Gemini API Key (optional)
              </label>
              {aiKey && (
                <button
                  type="button"
                  onClick={() => {
                    setAiKey('');
                    saveAiSettings({ apiKey: '' });
                    setAiTestResult(null);
                  }}
                  className="text-[11px] text-[#5d5d5d] hover:underline dark:text-[#a1a1a1]"
                >
                  Clear custom key
                </button>
              )}
            </div>
            <div className="flex items-center gap-2">
              <input
                id="ai-custom-key"
                type={showKey ? 'text' : 'password'}
                value={aiKey}
                onChange={(e) => setAiKey(e.target.value)}
                placeholder="Paste your Gemini API key (leave empty to use server key)"
                className="flex-1 rounded-xl border border-black/15 bg-white px-3 py-2 font-mono text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
              />
              <button
                type="button"
                onClick={() => setShowKey((s) => !s)}
                aria-label={showKey ? 'Hide API key' : 'Show API key'}
                className="rounded-xl border border-black/15 p-2 hover:bg-black/5 dark:border-white/15 dark:hover:bg-white/10"
              >
                {showKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              </button>
            </div>
            <p className="text-[11px] text-[#5d5d5d] dark:text-[#a1a1a1]">
              Stored only in this browser/app and sent via X-Gemini-API-Key header.
            </p>
          </div>

          <div className="space-y-1.5">
            <label className="block font-medium text-[#0d0d0d] dark:text-[#ececec]" htmlFor="ai-length-select">
              Default Video Length (No Render Time Cap)
            </label>
            <select
              id="ai-length-select"
              value={aiLength}
              onChange={(e) => setAiLength(e.target.value as VideoLengthPreset)}
              className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
            >
              {VIDEO_LENGTH_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-wrap items-center gap-2 border-t border-black/10 pt-3 dark:border-white/10">
            <Button
              size="sm"
              variant="teal"
              onClick={() => {
                saveAiSettings({ model: aiModel, apiKey: aiKey, videoLength: aiLength });
                setAiModalOpen(false);
              }}
            >
              Save Settings
            </Button>
            <Button size="sm" variant="secondary" onClick={handleTestAi} disabled={testingAi}>
              <KeyRound className="h-3.5 w-3.5" />
              {testingAi ? 'Testing Gemini…' : 'Test Gemini API'}
            </Button>
            <Button size="sm" variant="secondary" onClick={handleTestTts} disabled={testingTts}>
              <Volume2 className="h-3.5 w-3.5" />
              {testingTts ? 'Verifying TTS…' : 'Verify TTS Model'}
            </Button>
          </div>

          {aiTestResult && (
            <div className="rounded-xl border border-black/10 bg-[#fafafa] p-2.5 dark:border-white/10 dark:bg-[#262626]">
              <div className="font-semibold">
                Gemini Test: {aiTestResult.ok ? 'Connected' : 'Failed'} ({aiTestResult.model})
              </div>
              <div className="mt-0.5 text-[#5d5d5d] dark:text-[#a1a1a1]">
                Key source: {aiTestResult.using_custom_key ? 'Custom API key' : 'Server default key'}
                {aiTestResult.error ? ` • Error: ${aiTestResult.error}` : ''}
              </div>
            </div>
          )}

          {ttsTestResult && (
            <div className="rounded-xl border border-black/10 bg-[#fafafa] p-2.5 dark:border-white/10 dark:bg-[#262626]">
              <div className="font-semibold">
                TTS Model Verification: {ttsTestResult.ok ? 'Working' : 'Failed'} ({ttsTestResult.engine}
                {ttsTestResult.degraded ? ' • fallback' : ' • neural offline'})
              </div>
              <div className="mt-0.5 text-[#5d5d5d] dark:text-[#a1a1a1]">
                Audio: {ttsTestResult.duration_s}s @ {ttsTestResult.sample_rate} Hz • RMS {ttsTestResult.rms} • Peak{' '}
                {ttsTestResult.peak}
                {ttsTestResult.error ? ` • Error: ${ttsTestResult.error}` : ''}
              </div>
            </div>
          )}
        </div>
      </Modal>
    </div>
  );
}
