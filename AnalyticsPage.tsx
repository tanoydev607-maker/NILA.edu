import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { BarChart3 } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { apiRequest } from '../api/client';
import { Card } from '../components/ui';

interface CourseAnalytics {
  course_id: number;
  course_title: string;
  enrolled_count: number;
  topic_count: number;
  avg_mastery: number;
  completion_rate: number;
  topic_difficulty: Array<{
    topic_id: number;
    title: string;
    attempts: number;
    mean_score: number | null;
    fail_rate: number;
    avg_mastery: number;
  }>;
  weekly_activity: Array<{
    week_start: string;
    submissions: number;
    passed: number;
  }>;
}

export function AnalyticsPage() {
  const [courseId, setCourseId] = useState<number | null>(null);
  const coursesQuery = useQuery({
    queryKey: ['courses'],
    queryFn: () => apiRequest<{ items: Array<{ id: number; title: string; code: string }> }>('/api/courses'),
  });
  const courses = coursesQuery.data?.items || [];
  const activeCourseId = courseId ?? courses[0]?.id ?? null;

  const analyticsQuery = useQuery({
    queryKey: ['analytics', activeCourseId],
    queryFn: () => apiRequest<CourseAnalytics>(`/api/analytics/courses/${activeCourseId}`),
    enabled: activeCourseId !== null,
  });

  const data = analyticsQuery.data;

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold">
            <BarChart3 className="h-5 w-5 text-[#10a37f]" />
            Cohort &amp; Mastery Analytics
          </h1>
          <p className="text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
            Dynamic topic difficulty, completion rates, and weekly submission trends.
          </p>
        </div>

        <select
          aria-label="Select course for analytics"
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

      {data && (
        <>
          <div className="grid gap-4 sm:grid-cols-4">
            <Card>
              <div className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">Enrolled Students</div>
              <div className="mt-1 text-2xl font-semibold">{data.enrolled_count}</div>
            </Card>
            <Card>
              <div className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">Topics</div>
              <div className="mt-1 text-2xl font-semibold">{data.topic_count}</div>
            </Card>
            <Card>
              <div className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">Avg Cohort Mastery</div>
              <div className="mt-1 text-2xl font-semibold text-[#10a37f]">{Math.round(data.avg_mastery * 100)}%</div>
            </Card>
            <Card>
              <div className="text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">Completion Rate</div>
              <div className="mt-1 text-2xl font-semibold">{Math.round(data.completion_rate * 100)}%</div>
            </Card>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <h2 className="mb-4 text-base font-semibold">Average Mastery by Topic (%)</h2>
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={data.topic_difficulty.map((t) => ({
                      name: t.title.slice(0, 14),
                      mastery: Math.round(t.avg_mastery * 100),
                      failRate: Math.round(t.fail_rate * 100),
                    }))}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#404040" />
                    <XAxis dataKey="name" tick={{ fill: '#a1a1a1', fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fill: '#a1a1a1', fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="mastery" name="Mastery %" fill="#10a37f" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="failRate" name="Fail Rate %" fill="#e11d48" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card>
              <h2 className="mb-4 text-base font-semibold">Weekly Submission Activity</h2>
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data.weekly_activity}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#404040" />
                    <XAxis dataKey="week_start" tick={{ fill: '#a1a1a1', fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fill: '#a1a1a1', fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="submissions" name="Submissions" fill="#737373" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="passed" name="Passed" fill="#10a37f" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
