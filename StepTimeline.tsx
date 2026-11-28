import { AlertTriangle, CheckCircle2, Circle, Loader2, XCircle } from 'lucide-react';
import { Badge } from './ui';

export interface PipelineStepItem {
  name: string;
  status: string;
  attempt: number;
  duration_ms: number | null;
  error: string | null;
}

const LABELS: Record<string, string> = {
  validate_spec: '1. Validate Spec',
  synthesize_audio: '2. Kokoro / TTS Voice',
  build_soundtrack: '3. Build Soundtrack',
  render_video: '4. ManimGL Render',
  mux: '5. FFmpeg Mux',
  captions: '6. WebVTT Captions',
  publish: '7. Atomic Publish',
};

export function StepTimeline({ steps }: { steps: PipelineStepItem[] }) {
  return (
    <ol className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7">
      {steps.map((s) => {
        const icon =
          s.status === 'succeeded' ? (
            <CheckCircle2 className="h-4 w-4 text-[#10a37f]" />
          ) : s.status === 'running' ? (
            <Loader2 className="h-4 w-4 animate-spin text-[#ececec]" />
          ) : s.status === 'failed' ? (
            <XCircle className="h-4 w-4 text-rose-400" />
          ) : s.status === 'cancelled' ? (
            <AlertTriangle className="h-4 w-4 text-amber-400" />
          ) : (
            <Circle className="h-4 w-4 text-[#737373]" />
          );

        const tone =
          s.status === 'succeeded'
            ? 'teal'
            : s.status === 'running'
              ? 'indigo'
              : s.status === 'failed'
                ? 'rose'
                : 'slate';

        return (
          <li
            key={s.name}
            className="flex flex-col justify-between rounded-xl border border-black/10 bg-white p-3 dark:border-white/10 dark:bg-[#212121]"
          >
            <div className="flex items-start justify-between gap-2">
              <span className="text-xs font-medium">{LABELS[s.name] || s.name}</span>
              {icon}
            </div>
            <div className="mt-3 flex items-center justify-between gap-2">
              <Badge tone={tone}>{s.status}</Badge>
              <span className="text-[11px] text-[#5d5d5d] dark:text-[#a1a1a1]">
                att {s.attempt}
                {s.duration_ms != null ? ` • ${(s.duration_ms / 1000).toFixed(1)}s` : ''}
              </span>
            </div>
            {s.error && <p className="mt-2 line-clamp-2 text-[11px] text-rose-400">{s.error}</p>}
          </li>
        );
      })}
    </ol>
  );
}
