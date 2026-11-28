import React, { useMemo, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, CheckCircle2, CheckSquare, Film, ShieldAlert } from 'lucide-react';
import { User, apiRequest } from '../api/client';
import { Badge, Button, Card, useToast } from '../components/ui';

interface AssessmentItem {
  id: number;
  topic_id: number;
  topic_title: string;
  title: string;
  max_attempts: number;
  due_at: string | null;
  pass_threshold: number;
  question_count: number;
  attempts_used: number;
  latest_submission: {
    id: number;
    state: string;
    score: number | null;
    recommended_video_id: number | null;
  } | null;
}

interface AssessmentDetail {
  id: number;
  course_id: number;
  topic_id: number;
  topic_title: string;
  title: string;
  max_attempts: number;
  due_at: string | null;
  pass_threshold: number;
  questions: Array<{
    id: string;
    prompt: string;
    type: string;
    options?: string[];
  }>;
  submissions: Array<{
    id: number;
    attempt_no: number;
    state: string;
    score: number | null;
    raw_score: number | null;
    submitted_at: string | null;
    recommended_video_id: number | null;
  }>;
}

export function AssessmentsPage({ user }: { user: User }) {
  const { id } = useParams();
  if (id) {
    return <TakeAssessmentView assessmentId={Number(id)} user={user} />;
  }
  return <AssessmentsListView />;
}

function AssessmentsListView() {
  const [courseId, setCourseId] = useState<number | null>(null);
  const coursesQuery = useQuery({
    queryKey: ['courses'],
    queryFn: () => apiRequest<{ items: Array<{ id: number; title: string; code: string }> }>('/api/courses'),
  });
  const courses = coursesQuery.data?.items || [];
  const activeCourseId = courseId ?? courses[0]?.id ?? null;

  const assessQuery = useQuery({
    queryKey: ['course-assessments', activeCourseId],
    queryFn: () => apiRequest<{ items: AssessmentItem[] }>(`/api/courses/${activeCourseId}/assessments`),
    enabled: activeCourseId !== null,
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold">
            <CheckSquare className="h-5 w-5 text-[#10a37f]" />
            Assessments &amp; Mastery Checkpoints
          </h1>
          <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
            Prerequisite-gated quizzes with late penalties, idempotent submission, and video remediation.
          </p>
        </div>

        <select
          aria-label="Filter assessments by course"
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

      <div className="grid gap-4 md:grid-cols-2">
        {(assessQuery.data?.items || []).map((a) => {
          const latest = a.latest_submission;
          const tone =
            latest?.state === 'mastered' || latest?.state === 'passed'
              ? 'teal'
              : latest?.state === 'remediation_required'
                ? 'rose'
                : 'slate';
          return (
            <Card key={a.id} className="flex flex-col justify-between gap-4">
              <div>
                <div className="flex items-center justify-between gap-2">
                  <Badge tone={tone}>{latest ? latest.state : 'assigned'}</Badge>
                  <span className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">
                    Attempts: {a.attempts_used}/{a.max_attempts}
                  </span>
                </div>
                <h2 className="mt-2 text-base font-semibold">{a.title}</h2>
                <p className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">
                  Topic: {a.topic_title} • Pass: {Math.round(a.pass_threshold * 100)}%
                  {a.due_at ? ` • Due ${new Date(a.due_at).toLocaleDateString()}` : ''}
                </p>
                {latest?.score != null && (
                  <p className="mt-2 text-sm font-medium">Latest score: {Math.round(latest.score * 100)}%</p>
                )}
              </div>

              <Link to={`/assessments/${a.id}`}>
                <Button size="sm" className="w-full">
                  Open Assessment
                </Button>
              </Link>
            </Card>
          );
        })}
      </div>
    </div>
  );
}

function TakeAssessmentView({ assessmentId, user }: { assessmentId: number; user: User }) {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [override, setOverride] = useState(false);
  const [attemptKey, setAttemptKey] = useState(() => `sub-${assessmentId}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
  const [lastResult, setLastResult] = useState<{
    submission: { id: number; state: string; score: number; raw_score: number; recommended_video_id: number | null };
    deduplicated: boolean;
  } | null>(null);

  const detailQuery = useQuery({
    queryKey: ['assessment', assessmentId],
    queryFn: () => apiRequest<AssessmentDetail>(`/api/assessments/${assessmentId}`),
  });

  const submitMutation = useMutation({
    mutationFn: () =>
      apiRequest<{
        submission: { id: number; state: string; score: number; raw_score: number; recommended_video_id: number | null };
        deduplicated: boolean;
      }>(`/api/assessments/${assessmentId}/submit`, {
        method: 'POST',
        body: JSON.stringify({
          answers,
          idempotency_key: attemptKey,
          override,
        }),
      }),
    onSuccess: (res) => {
      setLastResult(res);
      setAttemptKey(`sub-${assessmentId}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`);
      void qc.invalidateQueries({ queryKey: ['assessment', assessmentId] });
      void qc.invalidateQueries({ queryKey: ['course-assessments'] });
      notify(
        `Graded: ${Math.round(res.submission.score * 100)}% (${res.submission.state})`,
        res.submission.state === 'remediation_required' ? 'error' : 'success',
      );
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Submission blocked', 'error'),
  });

  const assess = detailQuery.data;
  const allAnswered = useMemo(() => {
    if (!assess) return false;
    return assess.questions.every((q) => (answers[q.id] ?? '').toString().trim().length > 0);
  }, [assess, answers]);

  if (detailQuery.isLoading) return <div className="text-sm text-[#a1a1a1]">Loading assessment...</div>;
  if (!assess) return <div className="text-sm text-rose-400">Assessment not found.</div>;

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    submitMutation.mutate();
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <Link to="/assessments" className="text-xs text-[#5d5d5d] hover:underline dark:text-[#a1a1a1]">
          ← All Assessments
        </Link>
        <h1 className="mt-1 text-2xl font-semibold">{assess.title}</h1>
        <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
          Topic: {assess.topic_title} • Pass threshold: {Math.round(assess.pass_threshold * 100)}% • Max attempts:{' '}
          {assess.max_attempts}
        </p>
      </div>

      {lastResult && (
        <Card className={lastResult.submission.state === 'remediation_required' ? 'border-rose-500/30' : 'border-[#10a37f]/30'}>
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-2">
              {lastResult.submission.state === 'remediation_required' ? (
                <AlertTriangle className="h-5 w-5 text-rose-400" />
              ) : (
                <CheckCircle2 className="h-5 w-5 text-[#10a37f]" />
              )}
              <div>
                <div className="font-semibold">
                  Outcome: {lastResult.submission.state} ({Math.round(lastResult.submission.score * 100)}%)
                </div>
                <p className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">
                  Raw score: {Math.round(lastResult.submission.raw_score * 100)}%
                  {lastResult.deduplicated ? ' • Deduplicated retry' : ''}
                </p>
              </div>
            </div>
            {lastResult.submission.recommended_video_id && (
              <Link to="/library" className="inline-flex items-center gap-1.5 text-xs font-semibold text-[#10a37f] hover:underline">
                <Film className="h-4 w-4" />
                Review Remedial Lesson Video
              </Link>
            )}
          </div>
        </Card>
      )}

      <Card>
        <form onSubmit={handleSubmit} className="space-y-5">
          {assess.questions.map((q, idx) => (
            <fieldset key={q.id} className="space-y-2 rounded-xl border border-black/10 p-4 dark:border-white/10">
              <legend className="px-1 text-sm font-semibold">
                Q{idx + 1}. {q.prompt}
              </legend>
              {q.options && q.options.length > 0 ? (
                <div className="space-y-2 pt-1">
                  {q.options.map((opt) => (
                    <label key={opt} className="flex cursor-pointer items-center gap-2.5 text-sm">
                      <input
                        type="radio"
                        name={q.id}
                        value={opt}
                        checked={answers[q.id] === opt}
                        onChange={(e) => setAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
                        className="accent-[#10a37f]"
                      />
                      <span>{opt}</span>
                    </label>
                  ))}
                </div>
              ) : (
                <input
                  type="text"
                  aria-label={`Answer for question ${idx + 1}`}
                  value={answers[q.id] ?? ''}
                  onChange={(e) => setAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
                  placeholder="Enter numeric answer..."
                  className="mt-1 w-full max-w-xs rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
                />
              )}
            </fieldset>
          ))}

          {(user.role === 'instructor' || user.role === 'admin') && (
            <label className="flex items-center gap-2 text-xs text-amber-500">
              <input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} />
              <ShieldAlert className="h-4 w-4" />
              Grant instructor prerequisite override (audit logged)
            </label>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <span className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">Idempotency key: {attemptKey}</span>
            <Button type="submit" disabled={submitMutation.isPending || !allAnswered}>
              {submitMutation.isPending ? 'Grading...' : 'Submit Assessment'}
            </Button>
          </div>
        </form>
      </Card>

      {assess.submissions.length > 0 && (
        <Card>
          <h2 className="mb-3 text-base font-semibold">Previous Attempts</h2>
          <ul className="space-y-2 text-sm">
            {assess.submissions.map((s) => (
              <li
                key={s.id}
                className="flex items-center justify-between rounded-xl border border-black/10 px-3 py-2 dark:border-white/10"
              >
                <span>Attempt #{s.attempt_no}</span>
                <div className="flex items-center gap-3">
                  <span>{s.score != null ? `${Math.round(s.score * 100)}%` : '—'}</span>
                  <Badge tone={s.state === 'remediation_required' ? 'rose' : 'teal'}>{s.state}</Badge>
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}
