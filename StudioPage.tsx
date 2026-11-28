import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Film, Plus, Sparkles, Wand2, Wrench } from 'lucide-react';
import { z } from 'zod';
import { apiRequest } from '../api/client';
import {
  VIDEO_LENGTH_OPTIONS,
  VideoLengthPreset,
  getAiSettings,
  saveAiSettings,
} from '../lib/aiSettings';
import { DagView } from '../components/DagView';
import { Button, Card, useToast } from '../components/ui';

const lessonSpecSchema = z.object({
  title: z.string().min(2),
  theme: z.string().regex(/^#[0-9A-Fa-f]{6}$/, 'Theme must be a 6-digit hex color like #10A37F'),
  blocks: z.array(z.object({ type: z.string(), narration: z.string().min(10).max(2500) }).passthrough()).min(1).max(120),
});

export function StudioPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { notify } = useToast();

  const [courseTitle, setCourseTitle] = useState('');
  const [courseCode, setCourseCode] = useState('');
  const [selectedCourseId, setSelectedCourseId] = useState<number | null>(null);
  const [topicTitle, setTopicTitle] = useState('');
  const [topicHours, setTopicHours] = useState(2);
  const [selectedLessonId, setSelectedLessonId] = useState<number | null>(null);
  const [aiPrompt, setAiPrompt] = useState('');
  const [videoLength, setVideoLength] = useState<VideoLengthPreset>(() => getAiSettings().videoLength);
  const [specText, setSpecText] = useState('');
  const [specError, setSpecError] = useState<string | null>(null);

  useEffect(() => {
    function syncAi() {
      setVideoLength(getAiSettings().videoLength);
    }
    window.addEventListener('nila-ai-settings-changed', syncAi);
    return () => window.removeEventListener('nila-ai-settings-changed', syncAi);
  }, []);

  const coursesQuery = useQuery({
    queryKey: ['courses'],
    queryFn: () => apiRequest<{ items: Array<{ id: number; title: string; code: string; join_code: string | null }> }>('/api/courses'),
  });
  const courses = coursesQuery.data?.items || [];
  const activeCourseId = selectedCourseId ?? courses[0]?.id ?? null;

  const detailQuery = useQuery({
    queryKey: ['course-detail', activeCourseId],
    queryFn: () =>
      apiRequest<{
        topics: Array<{
          id: number;
          title: string;
          mastery: number;
          prerequisite_ids: number[];
          lesson_id: number | null;
        }>;
      }>(`/api/courses/${activeCourseId}`),
    enabled: activeCourseId !== null,
  });

  const topics = detailQuery.data?.topics || [];
  const activeLessonId = selectedLessonId ?? topics.find((t) => t.lesson_id)?.lesson_id ?? null;

  const lessonQuery = useQuery({
    queryKey: ['lesson', activeLessonId],
    queryFn: () =>
      apiRequest<{ id: number; title: string; versions: Array<{ id: number; version: number; spec: unknown }> }>(
        `/api/lessons/${activeLessonId}`,
      ),
    enabled: activeLessonId !== null,
  });

  useEffect(() => {
    const latest = lessonQuery.data?.versions[0]?.spec;
    if (latest) {
      setSpecText(JSON.stringify(latest, null, 2));
      setSpecError(null);
    }
  }, [lessonQuery.data]);

  function validateSpecText(raw: string) {
    setSpecText(raw);
    try {
      const parsed = JSON.parse(raw);
      const res = lessonSpecSchema.safeParse(parsed);
      setSpecError(res.success ? null : res.error.issues.map((i) => i.message).join('; '));
    } catch (err) {
      setSpecError(err instanceof Error ? err.message : 'Invalid JSON');
    }
  }

  const createCourse = useMutation({
    mutationFn: () =>
      apiRequest<{ id: number }>('/api/courses', {
        method: 'POST',
        body: JSON.stringify({ title: courseTitle, code: courseCode, description: 'Created in Instructor Studio' }),
      }),
    onSuccess: (c) => {
      setCourseTitle('');
      setCourseCode('');
      setSelectedCourseId(c.id);
      void qc.invalidateQueries({ queryKey: ['courses'] });
      notify('Course created!', 'success');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to create course', 'error'),
  });

  const createTopic = useMutation({
    mutationFn: () =>
      apiRequest(`/api/courses/${activeCourseId}/topics`, {
        method: 'POST',
        body: JSON.stringify({ title: topicTitle, base_hours: topicHours, weight: 4 }),
      }),
    onSuccess: () => {
      setTopicTitle('');
      void qc.invalidateQueries({ queryKey: ['course-detail', activeCourseId] });
      notify('Topic & starter lesson created!', 'success');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to create topic', 'error'),
  });

  const aiGenerate = useMutation({
    mutationFn: () =>
      apiRequest<{ version: number; spec: unknown; run_id: number | null; ai_generated: boolean; model?: string }>(
        `/api/lessons/${activeLessonId}/ai-generate`,
        {
          method: 'POST',
          body: JSON.stringify({
            prompt: aiPrompt.trim() || 'Explain this topic visually with examples',
            auto_render: true,
            model: getAiSettings().model,
            video_length: videoLength,
          }),
        },
      ),
    onSuccess: (res) => {
      setSpecText(JSON.stringify(res.spec, null, 2));
      setSpecError(null);
      setAiPrompt('');
      void qc.invalidateQueries({ queryKey: ['lesson', activeLessonId] });
      notify(
        res.ai_generated
          ? `Gemini generated v${res.version} and queued Manim render #${res.run_id}!`
          : `Saved v${res.version} and queued render #${res.run_id}`,
        'success',
      );
      if (res.run_id) navigate('/pipeline');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'AI generation failed', 'error'),
  });

  const saveAndRender = useMutation({
    mutationFn: async () => {
      if (!activeLessonId) throw new Error('No lesson selected');
      const parsed = JSON.parse(specText);
      const ver = await apiRequest<{ id: number }>(`/api/lessons/${activeLessonId}/versions`, {
        method: 'POST',
        body: JSON.stringify({ spec: parsed }),
      });
      return apiRequest<{ run_id: number }>(`/api/lessons/${activeLessonId}/render`, {
        method: 'POST',
        body: JSON.stringify({ version_id: ver.id }),
      });
    },
    onSuccess: (res) => {
      notify(`Saved new version & queued ManimGL run #${res.run_id}`, 'success');
      navigate('/pipeline');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Failed to save/render', 'error'),
  });

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold">
          <Wrench className="h-5 w-5 text-[#10a37f]" />
          Instructor Studio &amp; Gemini Animation Generator
        </h1>
        <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
          Author courses, prerequisite topics, and Gemini-generated ManimGL animation specs.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="space-y-4">
          <h2 className="text-base font-semibold">Courses &amp; Topics</h2>
          <select
            aria-label="Select course to edit"
            value={activeCourseId ?? ''}
            onChange={(e) => {
              setSelectedCourseId(Number(e.target.value));
              setSelectedLessonId(null);
            }}
            className="w-full rounded-xl border border-black/15 bg-white px-3 py-2 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
          >
            {courses.map((c) => (
              <option key={c.id} value={c.id}>
                {c.code} — {c.title} {c.join_code ? `(${c.join_code})` : ''}
              </option>
            ))}
          </select>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (courseTitle && courseCode) createCourse.mutate();
            }}
            className="space-y-2 border-t border-black/10 pt-3 dark:border-white/10"
          >
            <p className="text-xs font-semibold text-[#5d5d5d] dark:text-[#a1a1a1]">New Course</p>
            <div className="flex gap-2">
              <input
                type="text"
                value={courseCode}
                onChange={(e) => setCourseCode(e.target.value)}
                placeholder="Code"
                className="w-24 rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
              />
              <input
                type="text"
                value={courseTitle}
                onChange={(e) => setCourseTitle(e.target.value)}
                placeholder="Course title"
                className="flex-1 rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
              />
            </div>
            <Button type="submit" size="sm" variant="secondary" disabled={createCourse.isPending}>
              <Plus className="h-3.5 w-3.5" />
              Create Course
            </Button>
          </form>

          {activeCourseId !== null && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (topicTitle) createTopic.mutate();
              }}
              className="space-y-2 border-t border-black/10 pt-3 dark:border-white/10"
            >
              <p className="text-xs font-semibold text-[#5d5d5d] dark:text-[#a1a1a1]">Add Topic to Course</p>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={topicTitle}
                  onChange={(e) => setTopicTitle(e.target.value)}
                  placeholder="Topic title"
                  className="flex-1 rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
                />
                <input
                  type="number"
                  step="0.5"
                  min="0.5"
                  value={topicHours}
                  onChange={(e) => setTopicHours(Number(e.target.value))}
                  aria-label="Base study hours"
                  className="w-20 rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
                />
              </div>
              <Button type="submit" size="sm" variant="secondary" disabled={createTopic.isPending}>
                <Plus className="h-3.5 w-3.5" />
                Add Topic
              </Button>
            </form>
          )}
        </Card>

        <Card className="space-y-4 lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-base font-semibold">
              <Film className="h-4 w-4 text-[#10a37f]" />
              Lesson Spec JSON (ManimGL + Kokoro)
            </h2>
            <select
              aria-label="Select topic lesson"
              value={activeLessonId ?? ''}
              onChange={(e) => setSelectedLessonId(Number(e.target.value))}
              className="rounded-xl border border-black/15 bg-white px-3 py-1.5 text-sm dark:border-white/15 dark:bg-[#2f2f2f]"
            >
              {topics
                .filter((t) => t.lesson_id !== null)
                .map((t) => (
                  <option key={t.id} value={t.lesson_id!}>
                    {t.title}
                  </option>
                ))}
            </select>
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (activeLessonId) aiGenerate.mutate();
            }}
            className="flex flex-wrap gap-2 rounded-xl border border-black/10 bg-black/5 p-3 dark:border-white/10 dark:bg-[#212121]"
          >
            <input
              type="text"
              value={aiPrompt}
              onChange={(e) => setAiPrompt(e.target.value)}
              placeholder="Describe the visual animation you want Gemini to script & render..."
              className="min-w-[220px] flex-1 rounded-xl border border-black/15 bg-white px-3 py-1.5 text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
            />
            <select
              aria-label="Studio video length"
              value={videoLength}
              onChange={(e) => {
                const val = e.target.value as VideoLengthPreset;
                setVideoLength(val);
                saveAiSettings({ videoLength: val });
              }}
              className="rounded-xl border border-black/15 bg-white px-2.5 py-1.5 text-xs dark:border-white/15 dark:bg-[#2f2f2f]"
            >
              {VIDEO_LENGTH_OPTIONS.map((opt) => (
                <option key={opt.id} value={opt.id}>
                  {opt.label}
                </option>
              ))}
            </select>
            <Button type="submit" size="sm" variant="teal" disabled={!activeLessonId || aiGenerate.isPending}>
              <Wand2 className="h-3.5 w-3.5" />
              {aiGenerate.isPending ? 'Generating...' : 'Generate Animation with Gemini AI'}
            </Button>
          </form>

          <textarea
            aria-label="Lesson specification JSON"
            value={specText}
            onChange={(e) => validateSpecText(e.target.value)}
            rows={12}
            className="w-full rounded-xl border border-black/15 bg-[#171717] p-3 font-mono text-xs text-[#ececec] dark:border-white/15"
          />

          {specError && (
            <div role="alert" className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-400">
              {specError}
            </div>
          )}

          <div className="flex justify-end">
            <Button
              onClick={() => saveAndRender.mutate()}
              disabled={Boolean(specError) || !activeLessonId || saveAndRender.isPending}
            >
              <Sparkles className="h-4 w-4" />
              {saveAndRender.isPending ? 'Queueing...' : 'Save Version & Render with NILA (Manim)'}
            </Button>
          </div>
        </Card>
      </div>

      <Card>
        <h2 className="mb-3 text-base font-semibold">Course DAG Preview</h2>
        <DagView
          topics={topics}
          onSelect={(tid) => {
            const t = topics.find((x) => x.id === tid);
            if (t?.lesson_id) setSelectedLessonId(t.lesson_id);
          }}
        />
      </Card>
    </div>
  );
}
