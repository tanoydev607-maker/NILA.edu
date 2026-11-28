import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, CalendarClock, CheckCircle2, Sparkles, Wand2 } from 'lucide-react';
import { apiRequest } from '../api/client';
import { Badge, Button, Card, useToast } from '../components/ui';

interface PlanBlock {
  date: string;
  topic_id: number;
  topic_title: string;
  hours: number;
  kind: 'study' | 'review';
  reason: string;
}

interface Violation {
  code: string;
  deadline: string | null;
  required_hours: number;
  available_hours: number;
  shortfall_hours: number;
  topic_titles: string[];
  message: string;
}

interface Relaxation {
  kind: string;
  title: string;
  description: string;
  apply_payload: Record<string, unknown>;
}

interface StudyPlanPayload {
  id: number;
  status: 'feasible' | 'infeasible';
  stale: boolean;
  blocks: PlanBlock[];
  violated_constraints: Violation[];
  relaxations: Relaxation[];
  explanation: string[];
  summary: Record<string, number>;
}

const WEEKDAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'] as const;

export function PlannerPage() {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [courseId, setCourseId] = useState<number | null>(null);

  const coursesQuery = useQuery({
    queryKey: ['courses'],
    queryFn: () => apiRequest<{ items: Array<{ id: number; title: string; code: string }> }>('/api/courses'),
  });

  const courses = coursesQuery.data?.items || [];
  const activeCourseId = courseId ?? courses[0]?.id ?? null;

  const constraintsQuery = useQuery({
    queryKey: ['constraints', activeCourseId],
    queryFn: () =>
      apiRequest<{
        daily_hours: Record<string, number>;
        blackout_dates: string[];
        target_mastery: number;
        max_block_hours: number;
      }>(`/api/planner/${activeCourseId}/constraints`),
    enabled: activeCourseId !== null,
  });

  const planQuery = useQuery({
    queryKey: ['plan', activeCourseId],
    queryFn: () => apiRequest<{ plan: StudyPlanPayload | null }>(`/api/planner/${activeCourseId}/plan`),
    enabled: activeCourseId !== null,
  });

  const [dailyHours, setDailyHours] = useState<Record<string, number>>({
    mon: 2,
    tue: 2,
    wed: 2,
    thu: 2,
    fri: 2,
    sat: 2,
    sun: 1,
  });
  const [blackoutsText, setBlackoutsText] = useState('');
  const [targetMastery, setTargetMastery] = useState(0.8);
  const [maxBlockHours, setMaxBlockHours] = useState(2);

  useEffect(() => {
    if (constraintsQuery.data) {
      setDailyHours(constraintsQuery.data.daily_hours);
      setBlackoutsText((constraintsQuery.data.blackout_dates || []).join(', '));
      setTargetMastery(constraintsQuery.data.target_mastery);
      setMaxBlockHours(constraintsQuery.data.max_block_hours);
    }
  }, [constraintsQuery.data]);

  const saveAndGenerate = useMutation({
    mutationFn: async () => {
      if (!activeCourseId) throw new Error('No course selected');
      const blackouts = blackoutsText
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean);
      await apiRequest(`/api/planner/${activeCourseId}/constraints`, {
        method: 'PUT',
        body: JSON.stringify({
          daily_hours: dailyHours,
          blackout_dates: blackouts,
          target_mastery: targetMastery,
          max_block_hours: maxBlockHours,
        }),
      });
      return apiRequest<StudyPlanPayload>(`/api/planner/${activeCourseId}/generate`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
    },
    onSuccess: (plan) => {
      void qc.invalidateQueries({ queryKey: ['plan', activeCourseId] });
      void qc.invalidateQueries({ queryKey: ['constraints', activeCourseId] });
      notify(
        plan.status === 'feasible'
          ? 'Feasible study plan generated!'
          : 'Constraints infeasible — minimal relaxations computed.',
        plan.status === 'feasible' ? 'success' : 'info',
      );
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to generate plan', 'error'),
  });

  const applyRelaxation = useMutation({
    mutationFn: (payload: Record<string, unknown>) =>
      apiRequest<StudyPlanPayload>(`/api/planner/${activeCourseId}/apply-relaxation`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['plan', activeCourseId] });
      void qc.invalidateQueries({ queryKey: ['constraints', activeCourseId] });
      notify('Relaxation applied and schedule rebuilt!', 'success');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to apply relaxation', 'error'),
  });

  const plan = planQuery.data?.plan;
  const blocksByDate = (plan?.blocks || []).reduce<Record<string, PlanBlock[]>>((acc, b) => {
    (acc[b.date] ||= []).push(b);
    return acc;
  }, {});

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold">
            <CalendarClock className="h-5 w-5 text-[#10a37f]" />
            A02 Adaptive Study Planner
          </h1>
          <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
            Precedence-adjusted EDF optimization with feasibility proofs and minimal relaxations.
          </p>
        </div>

        <select
          aria-label="Select course"
          value={activeCourseId ?? ''}
          onChange={(e) => setCourseId(Number(e.target.value))}
          className="rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
        >
          {courses.map((c) => (
            <option key={c.id} value={c.id}>
              {c.code} — {c.title}
            </option>
          ))}
        </select>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold">Study Constraints</h2>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => {
                setDailyHours({ mon: 0.25, tue: 0.25, wed: 0.25, thu: 0.25, fri: 0.25, sat: 0.25, sun: 0 });
                notify('Loaded tight capacity preset — click Generate to test A02 infeasibility.', 'info');
              }}
            >
              Test Overload
            </Button>
          </div>

          <div className="grid grid-cols-4 gap-2 sm:grid-cols-7 lg:grid-cols-2">
            {WEEKDAYS.map((day) => (
              <label key={day} className="block text-xs">
                <span className="mb-1 block font-medium uppercase text-[#5d5d5d] dark:text-[#a1a1a1]">{day} (h)</span>
                <input
                  type="number"
                  step="0.25"
                  min="0"
                  max="16"
                  value={dailyHours[day] ?? 0}
                  onChange={(e) =>
                    setDailyHours((prev) => ({ ...prev, [day]: Math.max(0, Number(e.target.value)) }))
                  }
                  className="w-full rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
                />
              </label>
            ))}
          </div>

          <label className="block text-xs">
            <span className="mb-1 block font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">
              Target Mastery ({Math.round(targetMastery * 100)}%)
            </span>
            <input
              type="range"
              min="0.4"
              max="1.0"
              step="0.05"
              value={targetMastery}
              onChange={(e) => setTargetMastery(Number(e.target.value))}
              className="w-full accent-[#10a37f]"
            />
          </label>

          <label className="block text-xs">
            <span className="mb-1 block font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">Max Study Block (hours)</span>
            <input
              type="number"
              step="0.25"
              min="0.5"
              max="6"
              value={maxBlockHours}
              onChange={(e) => setMaxBlockHours(Number(e.target.value))}
              className="w-full rounded-xl border border-black/15 bg-white px-3 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
            />
          </label>

          <label className="block text-xs">
            <span className="mb-1 block font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">
              Blackout Dates (YYYY-MM-DD, comma-separated)
            </span>
            <input
              type="text"
              value={blackoutsText}
              onChange={(e) => setBlackoutsText(e.target.value)}
              placeholder="2026-12-03, 2026-12-04"
              className="w-full rounded-xl border border-black/15 bg-white px-3 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
            />
          </label>

          <Button
            onClick={() => saveAndGenerate.mutate()}
            disabled={saveAndGenerate.isPending || activeCourseId === null}
            className="w-full"
          >
            <Sparkles className="h-4 w-4" />
            {saveAndGenerate.isPending ? 'Solving...' : 'Save & Generate Plan'}
          </Button>
        </Card>

        <div className="space-y-4 lg:col-span-2">
          {!plan ? (
            <Card>
              <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
                Click <strong>Save &amp; Generate Plan</strong> to compute your personalized study schedule.
              </p>
            </Card>
          ) : plan.status === 'infeasible' ? (
            <Card className="space-y-4 border-rose-500/30">
              <div className="flex items-center gap-2 text-rose-500 dark:text-rose-300">
                <AlertCircle className="h-5 w-5" />
                <h2 className="text-base font-semibold">Schedule Infeasible Under Current Constraints</h2>
              </div>

              <div className="space-y-2">
                {plan.violated_constraints.map((v, idx) => (
                  <div key={idx} className="rounded-xl border border-rose-500/25 bg-rose-500/10 p-3 text-sm">
                    <div className="font-semibold">{v.code.replace('_', ' ').toUpperCase()}</div>
                    <p className="mt-1 text-xs">{v.message}</p>
                  </div>
                ))}
              </div>

              {plan.relaxations.length > 0 && (
                <div className="space-y-3 pt-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-semibold text-[#10a37f]">
                    <Wand2 className="h-4 w-4" />
                    Verified Minimal Relaxations
                  </h3>
                  <div className="grid gap-3 sm:grid-cols-2">
                    {plan.relaxations.map((r, i) => (
                      <div
                        key={i}
                        className="flex flex-col justify-between rounded-xl border border-black/10 bg-white p-3 dark:border-white/10 dark:bg-[#212121]"
                      >
                        <div>
                          <div className="text-sm font-semibold">{r.title}</div>
                          <p className="mt-1 text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">{r.description}</p>
                        </div>
                        <Button
                          variant="teal"
                          size="sm"
                          className="mt-3"
                          disabled={applyRelaxation.isPending}
                          onClick={() => applyRelaxation.mutate(r.apply_payload)}
                        >
                          Apply &amp; Re-Plan
                        </Button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Card>
          ) : (
            <>
              <Card className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <CheckCircle2 className="h-5 w-5 text-[#10a37f]" />
                    <h2 className="text-base font-semibold">Feasible Study Schedule</h2>
                    <Badge tone="teal">{plan.summary.total_study_hours ?? 0}h study</Badge>
                    <Badge tone="slate">{plan.summary.total_review_hours ?? 0}h review</Badge>
                  </div>
                  {plan.stale && <Badge tone="amber">Outdated after quiz</Badge>}
                </div>

                {plan.explanation.length > 0 && (
                  <ul className="space-y-1 rounded-xl bg-black/5 p-3 text-xs text-[#5d5d5d] dark:bg-[#212121] dark:text-[#a1a1a1]">
                    {plan.explanation.map((line, i) => (
                      <li key={i}>• {line}</li>
                    ))}
                  </ul>
                )}
              </Card>

              <div className="grid gap-3 sm:grid-cols-2">
                {Object.entries(blocksByDate).map(([day, items]) => (
                  <Card key={day} className="p-4">
                    <div className="mb-2 flex items-center justify-between border-b border-black/10 pb-2 dark:border-white/10">
                      <span className="text-sm font-semibold">{day}</span>
                      <span className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">
                        {items.reduce((s, x) => s + x.hours, 0).toFixed(2)} h
                      </span>
                    </div>
                    <ul className="space-y-2">
                      {items.map((b, idx) => (
                        <li key={idx} className="rounded-xl bg-black/5 p-2.5 text-xs dark:bg-[#212121]">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold">{b.topic_title}</span>
                            <Badge tone={b.kind === 'review' ? 'teal' : 'slate'}>
                              {b.kind} • {b.hours}h
                            </Badge>
                          </div>
                          <p className="mt-1 text-[11px] text-[#5d5d5d] dark:text-[#a1a1a1]">{b.reason}</p>
                        </li>
                      ))}
                    </ul>
                  </Card>
                ))}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
