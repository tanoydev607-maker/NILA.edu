import { FormEvent, useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUp, BookOpen, CalendarClock, CheckCircle2, Film, Plus, Wand2 } from 'lucide-react';
import { User, apiRequest } from '../api/client';
import {
  VIDEO_LENGTH_OPTIONS,
  VideoLengthPreset,
  getAiSettings,
  saveAiSettings,
} from '../lib/aiSettings';
import { AnimatedLessonCanvas, LessonSpecData } from '../components/AnimatedLessonCanvas';
import { DagTopic, DagView } from '../components/DagView';
import { PipelineStepItem, StepTimeline } from '../components/StepTimeline';
import { ChapterItem, VideoPlayer } from '../components/VideoPlayer';
import { Badge, Button, Modal, useToast } from '../components/ui';

interface CourseSummary {
  id: number;
  title: string;
  code: string;
  enrolled: boolean;
}

interface ChatResponse {
  reply: string;
  widget: 'plan' | 'video' | 'animation' | 'assessments' | 'dag' | 'pipeline' | null;
  data: Record<string, unknown> | null;
  source?: 'gemini' | 'local';
  suggestions: string[];
}

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  widget?: ChatResponse['widget'];
  data?: Record<string, unknown> | null;
  source?: 'gemini' | 'local';
  suggestions?: string[];
}

const STARTER_PROMPTS = [
  'Create an animation video on Derivatives',
  'Generate my study plan',
  'Test overloaded schedule (A02)',
  'Watch Functions Manim video',
];

export function DashboardPage({ user }: { user: User }) {
  const qc = useQueryClient();
  const { notify } = useToast();
  const [searchParams] = useSearchParams();
  const [courseId, setCourseId] = useState<number | null>(null);
  const [videoLength, setVideoLength] = useState<VideoLengthPreset>(() => getAiSettings().videoLength);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [joinOpen, setJoinOpen] = useState(false);
  const [joinCode, setJoinCode] = useState('');
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    function syncAi() {
      setVideoLength(getAiSettings().videoLength);
    }
    window.addEventListener('nila-ai-settings-changed', syncAi);
    return () => window.removeEventListener('nila-ai-settings-changed', syncAi);
  }, []);

  const newParam = searchParams.get('new');
  useEffect(() => {
    if (newParam) setMessages([]);
  }, [newParam]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const coursesQuery = useQuery({
    queryKey: ['courses'],
    queryFn: () => apiRequest<{ items: CourseSummary[] }>('/api/courses'),
  });
  const courses = coursesQuery.data?.items || [];
  const activeCourseId = courseId ?? courses.find((c) => c.enrolled || user.role !== 'student')?.id ?? courses[0]?.id ?? null;

  const chatMutation = useMutation({
    mutationFn: (text: string) =>
      apiRequest<ChatResponse>('/api/assistant/chat', {
        method: 'POST',
        body: JSON.stringify({
          message: text,
          course_id: activeCourseId,
          model: getAiSettings().model,
          video_length: videoLength,
        }),
      }),
    onSuccess: (res) => {
      setMessages((prev) => [
        ...prev,
        {
          id: `a-${Date.now()}`,
          role: 'assistant',
          text: res.reply,
          widget: res.widget,
          data: res.data,
          source: res.source,
          suggestions: res.suggestions,
        },
      ]);
    },
    onError: (err) => {
      notify(err instanceof Error ? err.message : 'Assistant request failed', 'error');
    },
  });

  const applyRelaxMutation = useMutation({
    mutationFn: ({ targetCourseId, payload }: { targetCourseId: number; payload: Record<string, unknown> }) =>
      apiRequest<Record<string, unknown>>(`/api/planner/${targetCourseId}/apply-relaxation`, {
        method: 'POST',
        body: JSON.stringify(payload),
      }),
    onSuccess: (plan) => {
      notify('Relaxation applied — schedule is now feasible!', 'success');
      setMessages((prev) => [
        ...prev,
        {
          id: `a-rel-${Date.now()}`,
          role: 'assistant',
          text: `Applied relaxation and rebuilt your study plan (**${String(plan.status)}**).`,
          widget: 'plan',
          data: plan,
        },
      ]);
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to apply relaxation', 'error'),
  });

  const joinMutation = useMutation({
    mutationFn: (code: string) =>
      apiRequest<CourseSummary>('/api/courses/join', { method: 'POST', body: JSON.stringify({ join_code: code }) }),
    onSuccess: (c) => {
      notify(`Joined ${c.title}`, 'success');
      setJoinCode('');
      setJoinOpen(false);
      setCourseId(c.id);
      void qc.invalidateQueries({ queryKey: ['courses'] });
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to join course', 'error'),
  });

  function sendMessage(text: string) {
    const trimmed = text.trim();
    if (!trimmed || chatMutation.isPending) return;
    setMessages((prev) => [...prev, { id: `u-${Date.now()}`, role: 'user', text: trimmed }]);
    setInput('');
    chatMutation.mutate(trimmed);
  }

  function handleFormSubmit(e: FormEvent) {
    e.preventDefault();
    sendMessage(input);
  }

  const composer = (
    <form onSubmit={handleFormSubmit} className="w-full">
      <div className="flex items-end gap-2 rounded-3xl border border-black/10 bg-[#f4f4f4] px-4 py-2.5 dark:border-white/10 dark:bg-[#2f2f2f]">
        <textarea
          rows={1}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              sendMessage(input);
            }
          }}
          placeholder="Message NILA.edu — ask for a study plan, Manim video, quizzes, or DAG..."
          aria-label="Message NILA.edu"
          className="max-h-36 flex-1 resize-none bg-transparent py-1 text-sm text-[#0d0d0d] placeholder:text-[#737373] focus:outline-none dark:text-[#ececec]"
        />
        <button
          type="submit"
          disabled={!input.trim() || chatMutation.isPending}
          aria-label="Send message"
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[#0d0d0d] text-white transition-opacity disabled:opacity-30 dark:bg-white dark:text-[#0d0d0d]"
        >
          <ArrowUp className="h-4 w-4" />
        </button>
      </div>
    </form>
  );

  const courseToolbar = (
    <div className="flex flex-wrap items-center justify-center gap-2 text-xs">
      <select
        aria-label="Active course"
        value={activeCourseId ?? ''}
        onChange={(e) => setCourseId(Number(e.target.value))}
        className="rounded-xl border border-black/10 bg-[#f4f4f4] px-3 py-1.5 text-xs font-medium dark:border-white/10 dark:bg-[#2f2f2f]"
      >
        {courses.map((c) => (
          <option key={c.id} value={c.id}>
            {c.code} — {c.title}
          </option>
        ))}
      </select>
      <select
        aria-label="Video length preset"
        value={videoLength}
        onChange={(e) => {
          const val = e.target.value as VideoLengthPreset;
          setVideoLength(val);
          saveAiSettings({ videoLength: val });
        }}
        className="rounded-xl border border-black/10 bg-[#f4f4f4] px-3 py-1.5 text-xs font-medium dark:border-white/10 dark:bg-[#2f2f2f]"
      >
        {VIDEO_LENGTH_OPTIONS.map((opt) => (
          <option key={opt.id} value={opt.id}>
            {opt.label}
          </option>
        ))}
      </select>
      <Button variant="ghost" size="sm" onClick={() => setJoinOpen(true)}>
        <Plus className="h-3.5 w-3.5" />
        Join Course
      </Button>
    </div>
  );

  return (
    <div className="mx-auto flex min-h-[calc(100vh-5.5rem)] max-w-3xl flex-col">
      {messages.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center space-y-6 py-8">
          <div className="space-y-2 text-center">
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              What do you want to learn today?
            </h1>
            <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
              Ask NILA for your A02 study plan, watch ManimGL + Kokoro videos, or check prerequisite mastery.
            </p>
          </div>

          {courseToolbar}

          <div className="w-full">{composer}</div>

          <div className="flex flex-wrap justify-center gap-2">
            {STARTER_PROMPTS.map((p) => (
              <button
                key={p}
                type="button"
                onClick={() => sendMessage(p)}
                className="rounded-full border border-black/10 bg-white px-3.5 py-1.5 text-xs text-[#5d5d5d] hover:bg-[#f4f4f4] hover:text-[#0d0d0d] dark:border-white/10 dark:bg-[#262626] dark:text-[#a1a1a1] dark:hover:bg-[#2f2f2f] dark:hover:text-white"
              >
                {p}
              </button>
            ))}
          </div>
        </div>
      ) : (
        <>
          <div className="mb-3 flex items-center justify-between border-b border-black/5 pb-3 dark:border-white/5">
            {courseToolbar}
          </div>

          <div className="flex-1 space-y-6 pb-6">
            {messages.map((m) => (
              <div key={m.id} className={m.role === 'user' ? 'flex justify-end' : 'flex items-start gap-3'}>
                {m.role === 'assistant' && (
                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-black/10 bg-[#f4f4f4] text-xs font-semibold dark:border-white/10 dark:bg-[#2f2f2f]">
                    N
                  </div>
                )}

                <div
                  className={
                    m.role === 'user'
                      ? 'max-w-[82%] rounded-3xl bg-[#f4f4f4] px-4 py-2.5 text-sm dark:bg-[#2f2f2f]'
                      : 'min-w-0 flex-1 space-y-3 text-sm leading-relaxed'
                  }
                >
                  <div className="flex items-start gap-2">
                    <p className="flex-1 whitespace-pre-wrap">{m.text.replace(/\*\*/g, '')}</p>
                    {m.role === 'assistant' && m.source === 'gemini' && <Badge tone="teal">Gemini</Badge>}
                  </div>

                  {m.widget === 'plan' && m.data && (
                    <InlinePlanWidget
                      plan={m.data}
                      onApplyRelaxation={(payload) => {
                        const cid = Number(m.data?.course_id || activeCourseId);
                        if (cid) applyRelaxMutation.mutate({ targetCourseId: cid, payload });
                      }}
                      applying={applyRelaxMutation.isPending}
                    />
                  )}

                  {m.widget === 'video' && m.data && <InlineVideoWidget data={m.data} />}

                  {m.widget === 'animation' && m.data && <InlineAnimationWidget data={m.data} />}

                  {m.widget === 'dag' && m.data && (
                    <div className="space-y-2">
                      <DagView topics={(m.data.topics as DagTopic[]) || []} />
                    </div>
                  )}

                  {m.widget === 'assessments' && m.data && (
                    <div className="grid gap-2 sm:grid-cols-2">
                      {((m.data.items as Array<{ id: number; title: string; topic_title: string; state: string; score: number | null }>) || []).map((a) => (
                        <Link
                          key={a.id}
                          to={`/assessments/${a.id}`}
                          className="flex items-center justify-between rounded-xl border border-black/10 bg-[#fafafa] p-3 hover:bg-[#f4f4f4] dark:border-white/10 dark:bg-[#262626] dark:hover:bg-[#2f2f2f]"
                        >
                          <div>
                            <div className="text-xs font-semibold">{a.title}</div>
                            <div className="text-[11px] text-[#5d5d5d] dark:text-[#a1a1a1]">{a.topic_title}</div>
                          </div>
                          <Badge tone={a.state === 'remediation_required' ? 'rose' : 'teal'}>
                            {a.state}
                            {a.score != null ? ` (${Math.round(a.score * 100)}%)` : ''}
                          </Badge>
                        </Link>
                      ))}
                    </div>
                  )}

                  {m.widget === 'pipeline' && m.data && (
                    <StepTimeline steps={(m.data.steps as PipelineStepItem[]) || []} />
                  )}

                  {m.suggestions && m.suggestions.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {m.suggestions.map((s) => (
                        <button
                          key={s}
                          type="button"
                          onClick={() => sendMessage(s)}
                          className="rounded-full border border-black/10 px-3 py-1 text-xs text-[#5d5d5d] hover:bg-black/5 dark:border-white/10 dark:text-[#a1a1a1] dark:hover:bg-white/10"
                        >
                          {s}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ))}

            {chatMutation.isPending && (
              <div className="flex items-center gap-3 text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
                <div className="flex h-7 w-7 items-center justify-center rounded-full border border-black/10 text-xs font-semibold dark:border-white/10">
                  N
                </div>
                <span>Thinking...</span>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <div className="sticky bottom-0 bg-white pt-2 pb-2 dark:bg-[#212121]">{composer}</div>
        </>
      )}

      <Modal open={joinOpen} onClose={() => setJoinOpen(false)} title="Join a Course">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (joinCode.trim()) joinMutation.mutate(joinCode.trim());
          }}
          className="space-y-4"
        >
          <input
            type="text"
            value={joinCode}
            onChange={(e) => setJoinCode(e.target.value)}
            placeholder="Enter join code (e.g. CALC2026 or PY2026)"
            className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
          />
          <div className="flex justify-end gap-2">
            <Button type="button" variant="secondary" size="sm" onClick={() => setJoinOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" size="sm" disabled={joinMutation.isPending}>
              Join Course
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}

function InlinePlanWidget({
  plan,
  onApplyRelaxation,
  applying,
}: {
  plan: Record<string, unknown>;
  onApplyRelaxation: (payload: Record<string, unknown>) => void;
  applying: boolean;
}) {
  const status = String(plan.status || '');
  const blocks = (plan.blocks as Array<{ date: string; topic_title: string; hours: number; kind: string }>) || [];
  const violations = (plan.violated_constraints as Array<{ code: string; message: string }>) || [];
  const relaxations =
    (plan.relaxations as Array<{ title: string; description: string; apply_payload: Record<string, unknown> }>) || [];

  return (
    <div className="space-y-3 rounded-2xl border border-black/10 bg-[#fafafa] p-4 dark:border-white/10 dark:bg-[#262626]">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs font-semibold">
          <CalendarClock className="h-4 w-4 text-[#10a37f]" />
          A02 Study Plan
        </div>
        <Badge tone={status === 'feasible' ? 'teal' : 'rose'}>{status}</Badge>
      </div>

      {status === 'infeasible' ? (
        <div className="space-y-3">
          {violations.map((v, i) => (
            <div key={i} className="rounded-xl border border-rose-500/25 bg-rose-500/10 p-2.5 text-xs">
              <div className="font-semibold">{v.code}</div>
              <p className="mt-0.5 opacity-90">{v.message}</p>
            </div>
          ))}
          {relaxations.length > 0 && (
            <div className="grid gap-2 sm:grid-cols-2">
              {relaxations.map((r, i) => (
                <div key={i} className="flex flex-col justify-between rounded-xl border border-black/10 bg-white p-3 dark:border-white/10 dark:bg-[#212121]">
                  <div>
                    <div className="text-xs font-semibold">{r.title}</div>
                    <p className="mt-1 text-[11px] text-[#5d5d5d] dark:text-[#a1a1a1]">{r.description}</p>
                  </div>
                  <Button
                    size="sm"
                    variant="teal"
                    className="mt-2.5"
                    disabled={applying}
                    onClick={() => onApplyRelaxation(r.apply_payload)}
                  >
                    <Wand2 className="h-3.5 w-3.5" />
                    Apply &amp; Re-Plan
                  </Button>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <div className="grid gap-2 sm:grid-cols-2">
          {blocks.slice(0, 6).map((b, i) => (
            <div key={i} className="flex items-center justify-between rounded-xl border border-black/10 bg-white px-3 py-2 text-xs dark:border-white/10 dark:bg-[#212121]">
              <div>
                <div className="font-medium">{b.topic_title}</div>
                <div className="text-[11px] text-[#5d5d5d] dark:text-[#a1a1a1]">{b.date}</div>
              </div>
              <Badge tone={b.kind === 'review' ? 'teal' : 'slate'}>
                {b.kind} • {b.hours}h
              </Badge>
            </div>
          ))}
        </div>
      )}

      <Link to="/planner" className="inline-flex items-center gap-1 text-xs font-medium text-[#10a37f] hover:underline">
        <CheckCircle2 className="h-3.5 w-3.5" />
        Open full Study Planner
      </Link>
    </div>
  );
}

function InlineVideoWidget({ data }: { data: Record<string, unknown> }) {
  const lessonId = Number(data.lesson_id);
  const title = String(data.title || 'Lesson');
  const spec = data.spec as LessonSpecData | null | undefined;
  const video = data.video as {
    id: number;
    video_url: string;
    captions_url: string;
    chapters: ChapterItem[];
    tts_engine_used: string;
    duration_s: number;
  } | null;

  return (
    <div className="space-y-3 rounded-2xl border border-black/10 bg-[#fafafa] p-4 dark:border-white/10 dark:bg-[#262626]">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2 text-xs font-semibold">
          <Film className="h-4 w-4 text-[#10a37f]" />
          {title}
        </div>
        <Link to={`/lessons/${lessonId}`} className="inline-flex items-center gap-1 text-xs text-[#10a37f] hover:underline">
          <BookOpen className="h-3.5 w-3.5" />
          Open Lesson Page
        </Link>
      </div>
      {video ? (
        <VideoPlayer videoUrl={video.video_url} captionsUrl={video.captions_url} chapters={video.chapters || []} />
      ) : spec ? (
        <AnimatedLessonCanvas spec={spec} />
      ) : (
        <p className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">No video rendered yet for this lesson.</p>
      )}
    </div>
  );
}

function InlineAnimationWidget({ data }: { data: Record<string, unknown> }) {
  const title = String(data.title || 'Animated Explainer');
  const spec = data.spec as LessonSpecData | undefined;
  const lessonId = data.lesson_id ? Number(data.lesson_id) : null;
  const runId = data.run_id ? Number(data.run_id) : null;

  return (
    <div className="space-y-3 rounded-2xl border border-black/10 bg-[#fafafa] p-4 dark:border-white/10 dark:bg-[#262626]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-semibold">
          <Film className="h-4 w-4 text-[#10a37f]" />
          {title}
        </div>
        <div className="flex items-center gap-3 text-xs">
          {runId && (
            <Link to="/pipeline" className="text-[#10a37f] hover:underline">
              ManimGL Render Run #{runId} →
            </Link>
          )}
          {lessonId && (
            <Link to={`/lessons/${lessonId}`} className="inline-flex items-center gap-1 text-[#5d5d5d] hover:underline dark:text-[#a1a1a1]">
              <BookOpen className="h-3.5 w-3.5" />
              Lesson
            </Link>
          )}
        </div>
      </div>
      {spec && <AnimatedLessonCanvas spec={spec} />}
    </div>
  );
}
