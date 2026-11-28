import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { BookOpen, Film, PlayCircle } from 'lucide-react';
import { apiRequest } from '../api/client';
import { ColumnDef, DataTable } from '../components/DataTable';
import { Badge, Card } from '../components/ui';

interface LessonRow {
  id: number;
  title: string;
  topic_id: number;
  topic_title: string;
  course_id: number;
  course_title: string;
  published_video_id: number | null;
  latest_version: number;
  tts_engine_used: string | null;
  duration_s: number | null;
}

export function LibraryPage() {
  const [onlyWithVideo, setOnlyWithVideo] = useState<'all' | 'video' | 'pending'>('all');

  const lessonsQuery = useQuery({
    queryKey: ['lessons'],
    queryFn: () => apiRequest<{ items: LessonRow[] }>('/api/lessons?limit=200'),
  });

  const rows = (lessonsQuery.data?.items || []).filter((r) => {
    if (onlyWithVideo === 'video') return r.published_video_id !== null;
    if (onlyWithVideo === 'pending') return r.published_video_id === null;
    return true;
  });

  const columns: ColumnDef<LessonRow>[] = [
    {
      key: 'title',
      header: 'Lesson',
      sortValue: (r) => r.title,
      render: (r) => (
        <div>
          <Link to={`/lessons/${r.id}`} className="font-semibold hover:underline">
            {r.title}
          </Link>
          <div className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">v{r.latest_version}</div>
        </div>
      ),
    },
    {
      key: 'course',
      header: 'Course / Topic',
      sortValue: (r) => r.course_title,
      render: (r) => (
        <div>
          <div className="text-xs font-medium">{r.course_title}</div>
          <div className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">{r.topic_title}</div>
        </div>
      ),
    },
    {
      key: 'video',
      header: 'Video Status',
      sortValue: (r) => (r.published_video_id ? 1 : 0),
      render: (r) =>
        r.published_video_id ? (
          <Badge tone="teal">
            <Film className="h-3 w-3" />
            Ready ({r.duration_s?.toFixed(1)}s • {r.tts_engine_used})
          </Badge>
        ) : (
          <Badge tone="slate">Spec only</Badge>
        ),
    },
    {
      key: 'action',
      header: 'Action',
      render: (r) => (
        <Link
          to={`/lessons/${r.id}`}
          className="inline-flex items-center gap-1 rounded-lg border border-black/10 px-3 py-1.5 text-xs font-medium hover:bg-black/5 dark:border-white/10 dark:hover:bg-white/10"
        >
          <PlayCircle className="h-3.5 w-3.5" />
          Open
        </Link>
      ),
    },
  ];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="flex items-center gap-2 text-2xl font-semibold">
          <BookOpen className="h-5 w-5 text-[#10a37f]" />
          Lesson Library
        </h1>
        <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
          Search, filter, and sort all ManimGL-narrated explainer lessons across your courses.
        </p>
      </div>

      <Card>
        <DataTable
          rows={rows}
          columns={columns}
          rowKey={(r) => r.id}
          searchPlaceholder="Filter lessons by title, topic, or course..."
          searchText={(r) => `${r.title} ${r.topic_title} ${r.course_title}`}
          filterSlot={
            <select
              aria-label="Filter by video status"
              value={onlyWithVideo}
              onChange={(e) => setOnlyWithVideo(e.target.value as 'all' | 'video' | 'pending')}
              className="rounded-xl border border-black/10 bg-white px-3 py-2 text-sm dark:border-white/10 dark:bg-[#2f2f2f]"
            >
              <option value="all">All lessons</option>
              <option value="video">Rendered videos only</option>
              <option value="pending">Not yet rendered</option>
            </select>
          }
        />
      </Card>
    </div>
  );
}
