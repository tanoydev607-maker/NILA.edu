import { useEffect, useRef, useState } from 'react';
import { clsx } from 'clsx';
import { ListVideo, Subtitles } from 'lucide-react';
import { apiUrl } from '../api/client';

export interface ChapterItem {
  index: number;
  title: string;
  start_s: number;
  end_s: number;
}

interface VttCue {
  start: number;
  end: number;
  text: string;
}

function parseTimestamp(ts: string): number {
  const parts = ts.trim().split(':');
  if (parts.length !== 3) return 0;
  const h = Number(parts[0]) || 0;
  const m = Number(parts[1]) || 0;
  const s = Number(parts[2]) || 0;
  return h * 3600 + m * 60 + s;
}

function parseVtt(raw: string): VttCue[] {
  const blocks = raw.replace(/\r\n/g, '\n').split('\n\n');
  const cues: VttCue[] = [];
  for (const b of blocks) {
    const lines = b.trim().split('\n');
    const arrowIdx = lines.findIndex((l) => l.includes('-->'));
    if (arrowIdx === -1) continue;
    const [a, c] = lines[arrowIdx].split('-->');
    const text = lines.slice(arrowIdx + 1).join(' ').trim();
    if (text) {
      cues.push({ start: parseTimestamp(a), end: parseTimestamp(c), text });
    }
  }
  return cues;
}

export function VideoPlayer({
  videoUrl,
  captionsUrl,
  chapters,
}: {
  videoUrl: string;
  captionsUrl: string;
  chapters: ChapterItem[];
}) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const [currentTime, setCurrentTime] = useState(0);
  const [cues, setCues] = useState<VttCue[]>([]);
  const resolvedVideoUrl = apiUrl(videoUrl);
  const resolvedCaptionsUrl = apiUrl(captionsUrl);

  useEffect(() => {
    let cancelled = false;
    fetch(resolvedCaptionsUrl, { credentials: 'include' })
      .then((r) => (r.ok ? r.text() : ''))
      .then((txt) => {
        if (!cancelled && txt) setCues(parseVtt(txt));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [resolvedCaptionsUrl]);

  function seekTo(sec: number) {
    if (videoRef.current) {
      videoRef.current.currentTime = sec;
      void videoRef.current.play().catch(() => {});
    }
  }

  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <div className="space-y-3 lg:col-span-2">
        <div className="overflow-hidden rounded-xl border border-black/10 bg-black dark:border-white/10">
          <video
            ref={videoRef}
            controls
            crossOrigin="use-credentials"
            onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
            className="aspect-video w-full"
            src={resolvedVideoUrl}
          >
            <track kind="captions" src={resolvedCaptionsUrl} srcLang="en" label="English" default />
          </video>
        </div>

        {chapters.length > 0 && (
          <div className="space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-medium text-[#5d5d5d] dark:text-[#a1a1a1]">
              <ListVideo className="h-3.5 w-3.5" />
              Chapters
            </div>
            <div className="flex flex-wrap gap-2">
              {chapters.map((ch) => {
                const active = currentTime >= ch.start_s && currentTime < ch.end_s;
                return (
                  <button
                    key={ch.index}
                    type="button"
                    onClick={() => seekTo(ch.start_s)}
                    className={clsx(
                      'rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors',
                      active
                        ? 'border-[#0d0d0d] bg-[#0d0d0d] text-white dark:border-white dark:bg-white dark:text-[#0d0d0d]'
                        : 'border-black/10 text-[#5d5d5d] hover:bg-black/5 dark:border-white/10 dark:text-[#a1a1a1] dark:hover:bg-white/10',
                    )}
                  >
                    {ch.index + 1}. {ch.title} ({ch.start_s.toFixed(1)}s)
                  </button>
                );
              })}
            </div>
          </div>
        )}
      </div>

      <div className="flex max-h-[420px] flex-col rounded-xl border border-black/10 bg-white p-4 dark:border-white/10 dark:bg-[#212121]">
        <div className="mb-3 flex items-center gap-2 text-sm font-medium">
          <Subtitles className="h-4 w-4 text-[#10a37f]" />
          Synced Transcript
        </div>
        <div className="flex-1 space-y-1.5 overflow-y-auto pr-1 text-sm">
          {cues.length === 0 ? (
            <p className="text-xs text-[#a1a1a1]">Transcript will appear once captions load.</p>
          ) : (
            cues.map((cue, idx) => {
              const active = currentTime >= cue.start && currentTime <= cue.end + 0.15;
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() => seekTo(cue.start)}
                  className={clsx(
                    'block w-full rounded-lg p-2 text-left text-xs transition-colors',
                    active
                      ? 'bg-[#10a37f]/15 text-[#0d8c6d] dark:text-[#34d399]'
                      : 'text-[#5d5d5d] hover:bg-black/5 dark:text-[#a1a1a1] dark:hover:bg-white/5',
                  )}
                >
                  <span className="mr-2 font-mono text-[10px] opacity-60">{cue.start.toFixed(1)}s</span>
                  {cue.text}
                </button>
              );
            })
          )}
        </div>
      </div>
    </div>
  );
}
