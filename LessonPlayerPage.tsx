import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ArrowLeft, Film, Sparkles } from 'lucide-react';
import { User, apiRequest } from '../api/client';
import { AnimatedLessonCanvas, LessonSpecData } from '../components/AnimatedLessonCanvas';
import { ChapterItem, VideoPlayer } from '../components/VideoPlayer';
import { Badge, Button, Card, useToast } from '../components/ui';

interface LessonDetail {
  id: number;
  title: string;
  topic_id: number;
  topic_title: string;
  course_id: number;
  course_title: string;
  published_video_id: number | null;
  published_video: {
    id: number;
    duration_s: number;
    tts_engine_used: string;
    degraded: boolean;
    video_url: string;
    captions_url: string;
    chapters: ChapterItem[];
  } | null;
  versions: Array<{
    id: number;
    version: number;
    spec: LessonSpecData;
  }>;
}

export function LessonPlayerPage({ user }: { user: User }) {
  const { id } = useParams();
  const navigate = useNavigate();
  const { notify } = useToast();
  const [tab, setTab] = useState<'auto' | 'canvas' | 'mp4'>('auto');

  const lessonQuery = useQuery({
    queryKey: ['lesson', id],
    queryFn: () => apiRequest<LessonDetail>(`/api/lessons/${id}`),
  });

  const renderMutation = useMutation({
    mutationFn: () =>
      apiRequest<{ run_id: number; deduplicated: boolean }>(`/api/lessons/${id}/render`, {
        method: 'POST',
        body: JSON.stringify({}),
      }),
    onSuccess: (res) => {
      notify(
        res.deduplicated ? `Reused active run #${res.run_id}` : `Queued Manim render run #${res.run_id}`,
        'success',
      );
      navigate('/pipeline');
    },
    onError: (err) => notify(err instanceof Error ? err.message : 'Render failed to queue', 'error'),
  });

  const lesson = lessonQuery.data;
  if (lessonQuery.isLoading) return <div className="text-sm text-[#a1a1a1]">Loading lesson...</div>;
  if (!lesson) return <div className="text-sm text-rose-400">Lesson not found.</div>;

  const latestSpec = lesson.versions[0]?.spec;
  const hasRealMp4 = Boolean(lesson.published_video && !lesson.published_video.degraded);
  const activeView =
    tab === 'canvas' ? 'canvas' : tab === 'mp4' ? 'mp4' : hasRealMp4 ? 'mp4' : 'canvas';

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <Link to="/library" className="mb-2 inline-flex items-center gap-1 text-xs text-[#5d5d5d] hover:underline dark:text-[#a1a1a1]">
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Library
          </Link>
          <h1 className="text-2xl font-semibold">{lesson.title}</h1>
          <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
            {lesson.course_title} • {lesson.topic_title}
          </p>
        </div>

        {(user.role === 'instructor' || user.role === 'admin') && (
          <Button onClick={() => renderMutation.mutate()} disabled={renderMutation.isPending}>
            <Sparkles className="h-4 w-4" />
            {renderMutation.isPending ? 'Queueing...' : 'Render with NILA (ManimGL)'}
          </Button>
        )}
      </div>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            {lesson.published_video ? (
              <>
                <Badge tone="teal">
                  <Film className="h-3.5 w-3.5" />
                  Video #{lesson.published_video.id}
                </Badge>
                <Badge tone="slate">Voice: {lesson.published_video.tts_engine_used}</Badge>
                {lesson.published_video.degraded && <Badge tone="amber">Fallback TTS</Badge>}
              </>
            ) : (
              <Badge tone="teal">Interactive Manim Canvas</Badge>
            )}
          </div>

          {lesson.published_video && latestSpec && (
            <div className="inline-flex rounded-xl border border-black/10 bg-black/5 p-1 text-xs dark:border-white/10 dark:bg-[#171717]">
              <button
                type="button"
                onClick={() => setTab('canvas')}
                className={`rounded-lg px-2.5 py-1 font-medium ${
                  activeView === 'canvas' ? 'bg-white text-[#0d0d0d] dark:bg-[#2f2f2f] dark:text-white' : 'text-[#5d5d5d] dark:text-[#a1a1a1]'
                }`}
              >
                Interactive Animation
              </button>
              <button
                type="button"
                onClick={() => setTab('mp4')}
                className={`rounded-lg px-2.5 py-1 font-medium ${
                  activeView === 'mp4' ? 'bg-white text-[#0d0d0d] dark:bg-[#2f2f2f] dark:text-white' : 'text-[#5d5d5d] dark:text-[#a1a1a1]'
                }`}
              >
                MP4 Video
              </button>
            </div>
          )}
        </div>

        {activeView === 'mp4' && lesson.published_video ? (
          <VideoPlayer
            videoUrl={lesson.published_video.video_url}
            captionsUrl={lesson.published_video.captions_url}
            chapters={lesson.published_video.chapters}
          />
        ) : latestSpec ? (
          <AnimatedLessonCanvas spec={latestSpec} />
        ) : (
          <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">No lesson specification available yet.</p>
        )}
      </Card>

      {latestSpec && (
        <Card>
          <h2 className="mb-3 text-base font-semibold">
            Lesson Script &amp; Visual Blocks (v{lesson.versions[0]?.version})
          </h2>
          <div className="grid gap-3 md:grid-cols-2">
            {latestSpec.blocks.map((blk, i) => (
              <div key={i} className="rounded-xl border border-black/10 p-3 text-xs dark:border-white/10">
                <div className="mb-1 flex items-center justify-between">
                  <Badge tone="slate">{String(blk.type)}</Badge>
                  <span className="text-[#5d5d5d] dark:text-[#a1a1a1]">Block #{i + 1}</span>
                </div>
                <p className="mt-2 text-[#5d5d5d] dark:text-[#a1a1a1]">{String(blk.narration || '')}</p>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
