import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, Bug, Play, RotateCcw, XCircle } from 'lucide-react';
import { User, apiRequest } from '../api/client';
import { PipelineStepItem, StepTimeline } from '../components/StepTimeline';
import { Badge, Button, Card, useToast } from '../components/ui';

interface PipelineRunItem {
  id: number;
  lesson_id: number | null;
  lesson_title: string | null;
  published_video_id: number | null;
  status: string;
  current_step: string | null;
  attempts: number;
  error: string | null;
  inject_failure: { step: string; mode: string } | null;
  logs_tail: string[];
  created_at: string;
  steps: PipelineStepItem[];
}

const STEPS = ['validate_spec', 'synthesize_audio', 'build_soundtrack', 'render_video', 'mux', 'captions', 'publish'];

export function PipelinePage({ user }: { user: User }) {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [selectedLessonId, setSelectedLessonId] = useState<number | null>(null);
  const [injectStep, setInjectStep] = useState('render_video');
  const [injectMode, setInjectMode] = useState<'once' | 'always'>('once');

  const lessonsQuery = useQuery({
    queryKey: ['lessons'],
    queryFn: () => apiRequest<{ items: Array<{ id: number; title: string }> }>('/api/lessons?limit=100'),
  });

  const runsQuery = useQuery({
    queryKey: ['pipeline-runs'],
    queryFn: () => apiRequest<{ items: PipelineRunItem[] }>('/api/pipeline/runs?limit=20'),
    refetchInterval: (q) => {
      const hasActive = q.state.data?.items.some((r) => r.status === 'queued' || r.status === 'running');
      return hasActive ? 1000 : 5000;
    },
  });

  const lessons = lessonsQuery.data?.items || [];
  const activeLessonId = selectedLessonId ?? lessons[0]?.id ?? null;

  const triggerMutation = useMutation({
    mutationFn: (withFault: boolean) =>
      apiRequest<{ run_id: number; deduplicated: boolean }>(`/api/lessons/${activeLessonId}/render`, {
        method: 'POST',
        body: JSON.stringify(
          withFault ? { inject_failure: { step: injectStep, mode: injectMode } } : {},
        ),
      }),
    onSuccess: (res) => {
      void qc.invalidateQueries({ queryKey: ['pipeline-runs'] });
      notify(res.deduplicated ? `Deduplicated to active run #${res.run_id}` : `Run #${res.run_id} queued!`, 'info');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to trigger run', 'error'),
  });

  const resumeMutation = useMutation({
    mutationFn: (runId: number) =>
      apiRequest(`/api/pipeline/runs/${runId}/resume`, {
        method: 'POST',
        body: JSON.stringify({ clear_injection: true }),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['pipeline-runs'] });
      notify('Run re-queued from last checkpoint!', 'success');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to resume', 'error'),
  });

  const cancelMutation = useMutation({
    mutationFn: (runId: number) => apiRequest(`/api/pipeline/runs/${runId}/cancel`, { method: 'POST', body: '{}' }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['pipeline-runs'] });
      notify('Run cancelled; prior published video remains live.', 'info');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to cancel', 'error'),
  });

  const runs = runsQuery.data?.items || [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold">
          <Activity className="h-5 w-5 text-[#10a37f]" />
          A07 Video Pipeline Monitor
        </h1>
        <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
          7-step ManimGL + Kokoro-82M pipeline with hash checkpoints, exponential retries, and atomic rollback.
        </p>
      </div>

      {(user.role === 'instructor' || user.role === 'admin') && (
        <Card className="space-y-4">
          <div className="flex flex-wrap items-end gap-3">
            <label className="min-w-[220px] flex-1 text-xs">
              <span className="mb-1 block font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">Lesson to Render</span>
              <select
                value={activeLessonId ?? ''}
                onChange={(e) => setSelectedLessonId(Number(e.target.value))}
                className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
              >
                {lessons.map((l) => (
                  <option key={l.id} value={l.id}>
                    {l.title}
                  </option>
                ))}
              </select>
            </label>

            <Button onClick={() => triggerMutation.mutate(false)} disabled={!activeLessonId || triggerMutation.isPending}>
              <Play className="h-4 w-4" />
              Render Lesson Video
            </Button>
          </div>

          {user.role === 'admin' && (
            <div className="flex flex-wrap items-end gap-3 border-t border-black/10 pt-3 dark:border-white/10">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-amber-500">
                <Bug className="h-4 w-4" />
                Admin Fault Injection (A07 Demo)
              </div>
              <select
                aria-label="Fault injection step"
                value={injectStep}
                onChange={(e) => setInjectStep(e.target.value)}
                className="rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
              >
                {STEPS.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
              <select
                aria-label="Fault injection mode"
                value={injectMode}
                onChange={(e) => setInjectMode(e.target.value as 'once' | 'always')}
                className="rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
              >
                <option value="once">once (auto-retry succeeds)</option>
                <option value="always">always (fails; manual resume)</option>
              </select>
              <Button
                variant="secondary"
                size="sm"
                onClick={() => triggerMutation.mutate(true)}
                disabled={!activeLessonId || triggerMutation.isPending}
              >
                Run With Fault Injection
              </Button>
            </div>
          )}
        </Card>
      )}

      <div className="space-y-4">
        {runs.length === 0 ? (
          <Card>
            <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
              No pipeline runs yet. Trigger a render above to watch live progress.
            </p>
          </Card>
        ) : (
          runs.map((run) => {
            const tone =
              run.status === 'succeeded'
                ? 'teal'
                : run.status === 'running' || run.status === 'queued'
                  ? 'indigo'
                  : run.status === 'failed'
                    ? 'rose'
                    : 'amber';
            return (
              <Card key={run.id} className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold">Run #{run.id}</span>
                    <Badge tone={tone}>{run.status}</Badge>
                    {run.lesson_title && (
                      <Link to={`/lessons/${run.lesson_id}`} className="text-sm font-medium hover:underline">
                        {run.lesson_title}
                      </Link>
                    )}
                    {run.published_video_id && (
                      <Badge tone="emerald">Live Video #{run.published_video_id}</Badge>
                    )}
                    {run.inject_failure && (
                      <Badge tone="amber">
                        Injected: {run.inject_failure.step} ({run.inject_failure.mode})
                      </Badge>
                    )}
                  </div>

                  {(user.role === 'instructor' || user.role === 'admin') && (
                    <div className="flex items-center gap-2">
                      {(run.status === 'failed' || run.status === 'interrupted' || run.status === 'cancelled') && (
                        <Button
                          size="sm"
                          variant="teal"
                          onClick={() => resumeMutation.mutate(run.id)}
                          disabled={resumeMutation.isPending}
                        >
                          <RotateCcw className="h-3.5 w-3.5" />
                          Resume from Checkpoint
                        </Button>
                      )}
                      {(run.status === 'queued' || run.status === 'running') && (
                        <Button
                          size="sm"
                          variant="danger"
                          onClick={() => cancelMutation.mutate(run.id)}
                          disabled={cancelMutation.isPending}
                        >
                          <XCircle className="h-3.5 w-3.5" />
                          Cancel
                        </Button>
                      )}
                    </div>
                  )}
                </div>

                <StepTimeline steps={run.steps} />

                {run.error && (
                  <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-400">
                    {run.error}
                  </div>
                )}

                {run.logs_tail.length > 0 && (
                  <details className="rounded-xl border border-black/10 bg-[#171717] p-3 text-xs text-[#ececec] dark:border-white/10">
                    <summary className="cursor-pointer font-medium text-[#a1a1a1]">
                      Execution Logs ({run.logs_tail.length} lines)
                    </summary>
                    <pre className="mt-2 max-h-48 overflow-auto font-mono text-[11px] text-[#d4d4d4]">
                      {run.logs_tail.join('\n')}
                    </pre>
                  </details>
                )}
              </Card>
            );
          })
        )}
      </div>
    </div>
  );
}
