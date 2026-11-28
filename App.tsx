import { useEffect, useState } from 'react';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthResponse, User, apiRequest, setCsrfToken } from './api/client';
import { AppShell } from './components/AppShell';
import { ToastProvider } from './components/ui';
import { AdminPage } from './pages/AdminPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { AssessmentsPage } from './pages/AssessmentsPage';
import { AuthPage } from './pages/AuthPage';
import { DashboardPage } from './pages/DashboardPage';
import { LandingPage } from './pages/LandingPage';
import { LessonPlayerPage } from './pages/LessonPlayerPage';
import { LibraryPage } from './pages/LibraryPage';
import { PipelinePage } from './pages/PipelinePage';
import { PlannerPage } from './pages/PlannerPage';
import { StudioPage } from './pages/StudioPage';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 5000 } },
});

function AppRoutes() {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    apiRequest<AuthResponse>('/api/auth/me')
      .then((res) => {
        setCsrfToken(res.csrf_token);
        setUser(res.user);
      })
      .catch(() => {
        setUser(null);
      })
      .finally(() => setChecking(false));
  }, []);

  if (checking) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-white text-sm text-[#5d5d5d] dark:bg-[#212121] dark:text-[#a1a1a1]">
        Loading NILA.edu...
      </div>
    );
  }

  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route
        path="/login"
        element={
          user ? (
            <Navigate to="/dashboard" replace />
          ) : (
            <AuthPage onAuthed={(res) => setUser(res.user)} />
          )
        }
      />
      <Route
        path="/dashboard"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <DashboardPage user={user} />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/planner"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <PlannerPage />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/library"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <LibraryPage />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/lessons/:id"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <LessonPlayerPage user={user} />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/assessments"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <AssessmentsPage user={user} />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/assessments/:id"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <AssessmentsPage user={user} />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/studio"
        element={
          user && (user.role === 'instructor' || user.role === 'admin') ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <StudioPage />
            </AppShell>
          ) : (
            <Navigate to={user ? '/dashboard' : '/login'} replace />
          )
        }
      />
      <Route
        path="/pipeline"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <PipelinePage user={user} />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/analytics"
        element={
          user ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <AnalyticsPage />
            </AppShell>
          ) : (
            <Navigate to="/login" replace />
          )
        }
      />
      <Route
        path="/admin"
        element={
          user && user.role === 'admin' ? (
            <AppShell user={user} onLoggedOut={() => setUser(null)}>
              <AdminPage />
            </AppShell>
          ) : (
            <Navigate to={user ? '/dashboard' : '/login'} replace />
          )
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </ToastProvider>
    </QueryClientProvider>
  );
}
