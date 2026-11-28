import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronLeft, ChevronRight, Download, Pause, Play, Volume2, VolumeX } from 'lucide-react';
import { clsx } from 'clsx';

export interface LessonBlockSpec {
  type: 'title' | 'bullets' | 'equation' | 'graph' | 'number_line' | 'bar_chart' | 'flow' | 'summary' | string;
  narration: string;
  title?: string;
  subtitle?: string;
  heading?: string;
  items?: string[];
  lines?: string[];
  highlight?: number | null;
  expression?: string;
  x_range?: [number, number];
  y_range?: [number, number];
  label?: string;
  min?: number;
  max?: number;
  points?: number[];
  labels?: string[];
  values?: number[];
  nodes?: string[];
  edges?: Array<[number, number]>;
  text?: string;
}

export interface LessonSpecData {
  title: string;
  theme?: string;
  blocks: LessonBlockSpec[];
}

// Safe recursive-descent math expression evaluator (no eval/Function)
function compileSafeMathExpr(expr: string): (x: number) => number {
  const src = (expr || 'x').replace(/\s+/g, '');
  let pos = 0;

  function peek(): string {
    return src[pos] || '';
  }

  function parseExpr(): number {
    let left = parseTerm();
    while (peek() === '+' || peek() === '-') {
      const op = src[pos++];
      const right = parseTerm();
      left = op === '+' ? left + right : left - right;
    }
    return left;
  }

  function parseTerm(): number {
    let left = parsePower();
    while (peek() === '*' || peek() === '/') {
      if (src.slice(pos, pos + 2) === '**') break;
      const op = src[pos++];
      const right = parsePower();
      left = op === '*' ? left * right : left / right;
    }
    return left;
  }

  function parsePower(): number {
    const base = parseUnary();
    if (src.slice(pos, pos + 2) === '**') {
      pos += 2;
      return Math.pow(base, parsePower());
    }
    if (peek() === '^') {
      pos += 1;
      return Math.pow(base, parsePower());
    }
    return base;
  }

  function parseUnary(): number {
    if (peek() === '-') {
      pos++;
      return -parseUnary();
    }
    if (peek() === '+') {
      pos++;
      return parseUnary();
    }
    return parsePrimary();
  }

  let currentX = 0;

  function parsePrimary(): number {
    if (peek() === '(') {
      pos++;
      const v = parseExpr();
      if (peek() === ')') pos++;
      return v;
    }
    const numMatch = src.slice(pos).match(/^\d+(\.\d+)?/);
    if (numMatch) {
      pos += numMatch[0].length;
      return Number(numMatch[0]);
    }
    const idMatch = src.slice(pos).match(/^[a-zA-Z_]+/);
    if (idMatch) {
      const id = idMatch[0];
      pos += id.length;
      if (id === 'x') return currentX;
      if (id === 'pi') return Math.PI;
      if (id === 'e') return Math.E;
      if (peek() === '(') {
        pos++;
        const arg = parseExpr();
        if (peek() === ')') pos++;
        if (id === 'sin') return Math.sin(arg);
        if (id === 'cos') return Math.cos(arg);
        if (id === 'tan') return Math.tan(arg);
        if (id === 'exp') return Math.exp(arg);
        if (id === 'log') return Math.log(arg);
        if (id === 'sqrt') return Math.sqrt(arg);
        if (id === 'abs') return Math.abs(arg);
      }
    }
    return NaN;
  }

  return (x: number) => {
    currentX = x;
    pos = 0;
    try {
      return parseExpr();
    } catch {
      return NaN;
    }
  };
}

function wrapLines(ctx: CanvasRenderingContext2D, text: string, maxWidth: number): string[] {
  const words = (text || '').split(/\s+/).filter(Boolean);
  const lines: string[] = [];
  let line = '';
  for (const w of words) {
    const cand = line ? `${line} ${w}` : w;
    if (ctx.measureText(cand).width > maxWidth && line) {
      lines.push(line);
      line = w;
    } else {
      line = cand;
    }
  }
  if (line) lines.push(line);
  return lines.length ? lines : [''];
}

function blockDurationMs(blk: LessonBlockSpec): number {
  const words = (blk.narration || '').split(/\s+/).filter(Boolean).length;
  return Math.max(4200, Math.round((words / 2.4 + 1.0) * 1000));
}

export function AnimatedLessonCanvas({ spec }: { spec: LessonSpecData }) {
  const blocks = useMemo(() => spec.blocks || [], [spec]);
  const [blockIdx, setBlockIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [progress, setProgress] = useState(1);
  const [recording, setRecording] = useState(false);
  const [playNonce, setPlayNonce] = useState(0);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const rafRef = useRef<number | null>(null);
  const blockStartRef = useRef<number>(0);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<BlobPart[]>([]);

  const safeIdx = Math.min(blockIdx, Math.max(0, blocks.length - 1));
  const activeBlock = blocks[safeIdx];
  const accent = '#10A37F';

  // Reset when spec changes
  useEffect(() => {
    if (recorderRef.current && recorderRef.current.state !== 'inactive') {
      recorderRef.current.onstop = null;
      recorderRef.current.stop();
      recorderRef.current = null;
    }
    setRecording(false);
    setBlockIdx(0);
    setPlaying(false);
    setProgress(1);
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      window.speechSynthesis.cancel();
    }
  }, [spec]);

  // Cleanup active recorder on unmount
  useEffect(() => {
    return () => {
      if (recorderRef.current && recorderRef.current.state !== 'inactive') {
        recorderRef.current.onstop = null;
        recorderRef.current.stop();
        recorderRef.current = null;
      }
    };
  }, []);

  function handleDownloadVideo() {
    const canvas = canvasRef.current;
    if (!canvas || recording) return;
    if (typeof MediaRecorder === 'undefined' || typeof canvas.captureStream !== 'function') return;

    const mimeType =
      ['video/webm;codecs=vp9', 'video/webm;codecs=vp8', 'video/webm'].find((t) =>
        MediaRecorder.isTypeSupported(t),
      ) || '';
    const stream = canvas.captureStream(30);
    const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
    chunksRef.current = [];
    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
    };
    recorder.onstop = () => {
      const blob = new Blob(chunksRef.current, { type: mimeType || 'video/webm' });
      const url = URL.createObjectURL(blob);
      const slug =
        (spec.title || 'lesson')
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, '-')
          .replace(/^-|-$/g, '') || 'lesson';
      const a = document.createElement('a');
      a.href = url;
      a.download = `${slug}-nila-edu.webm`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      recorderRef.current = null;
      setRecording(false);
    };

    recorderRef.current = recorder;
    setRecording(true);
    setMuted(true);
    setBlockIdx(0);
    setPlaying(true);
    setPlayNonce((n) => n + 1);
    recorder.start(200);
  }

  // Speak narration for current block when playing
  useEffect(() => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) return;
    window.speechSynthesis.cancel();
    if (!playing || muted || !activeBlock?.narration) return;
    const utter = new SpeechSynthesisUtterance(activeBlock.narration);
    utter.rate = 1.0;
    window.speechSynthesis.speak(utter);
    return () => {
      window.speechSynthesis.cancel();
    };
  }, [playing, muted, safeIdx, activeBlock]);

  // Animation loop
  useEffect(() => {
    if (!activeBlock) return;
    const reduced =
      typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
    if (!playing || (reduced && !recording)) {
      setProgress(1);
      return;
    }

    setProgress(0);
    blockStartRef.current = performance.now();
    const durMs = blockDurationMs(activeBlock);

    function tick(now: number) {
      const elapsed = now - blockStartRef.current;
      const p = Math.min(1, elapsed / durMs);
      setProgress(p);
      if (p < 1) {
        rafRef.current = requestAnimationFrame(tick);
      } else if (safeIdx < blocks.length - 1) {
        setBlockIdx((i) => i + 1);
      } else {
        setPlaying(false);
        if (recorderRef.current && recorderRef.current.state !== 'inactive') {
          recorderRef.current.stop();
        }
      }
    }

    rafRef.current = requestAnimationFrame(tick);
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, [playing, safeIdx, blocks.length, activeBlock, playNonce, recording]);

  // Draw current frame to 16:9 canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !activeBlock) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const W = canvas.width;
    const H = canvas.height;
    const t = Math.min(1, Math.max(0, progress * 1.45));

    ctx.fillStyle = '#0B1020';
    ctx.fillRect(0, 0, W, H);

    // Subtle header bar
    ctx.fillStyle = '#94A3B8';
    ctx.font = '500 16px Inter, system-ui, sans-serif';
    ctx.textAlign = 'left';
    const headerTag = `${safeIdx + 1}/${blocks.length}  •  ${activeBlock.type.toUpperCase()}`;
    ctx.fillText(headerTag, 48, 44);

    ctx.strokeStyle = 'rgba(255,255,255,0.12)';
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(48, 60);
    ctx.lineTo(W - 48, 60);
    ctx.stroke();

    // Watermark
    ctx.fillStyle = 'rgba(148,163,184,0.55)';
    ctx.font = '600 14px Inter, system-ui, sans-serif';
    ctx.textAlign = 'right';
    ctx.fillText('NILA.edu', W - 36, H - 24);

    ctx.save();
    ctx.globalAlpha = Math.min(1, t * 1.3);
    ctx.textAlign = 'left';

    const btype = activeBlock.type;
    if (btype === 'title') {
      ctx.textAlign = 'center';
      ctx.fillStyle = '#F8FAFC';
      ctx.font = '700 42px Inter, system-ui, sans-serif';
      const tLines = wrapLines(ctx, activeBlock.title || spec.title, W - 180);
      const startY = H / 2 - (tLines.length - 1) * 26 - 20;
      tLines.forEach((l, i) => ctx.fillText(l, W / 2, startY + i * 50));

      ctx.strokeStyle = accent;
      ctx.lineWidth = 4;
      const lineW = 240 * Math.min(1, t * 1.2);
      ctx.beginPath();
      ctx.moveTo(W / 2 - lineW / 2, H / 2 + 28);
      ctx.lineTo(W / 2 + lineW / 2, H / 2 + 28);
      ctx.stroke();

      if (activeBlock.subtitle) {
        ctx.fillStyle = '#A1A1A1';
        ctx.font = '400 22px Inter, system-ui, sans-serif';
        ctx.fillText(activeBlock.subtitle, W / 2, H / 2 + 72);
      }
    } else if (btype === 'bullets') {
      ctx.fillStyle = accent;
      ctx.font = '600 28px Inter, system-ui, sans-serif';
      ctx.fillText(activeBlock.heading || 'Key Concepts', 64, 120);

      const items = activeBlock.items || [];
      items.forEach((item, idx) => {
        const threshold = idx / Math.max(1, items.length);
        const alpha = Math.min(1, Math.max(0, (t - threshold * 0.6) * 2.5));
        if (alpha <= 0) return;
        ctx.save();
        ctx.globalAlpha = alpha;
        const y = 180 + idx * 58;
        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.arc(76, y - 7, 5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#ECECEC';
        ctx.font = '400 22px Inter, system-ui, sans-serif';
        ctx.fillText(String(item).slice(0, 72), 98, y);
        ctx.restore();
      });
    } else if (btype === 'equation') {
      const lines = activeBlock.lines || [];
      const hi = activeBlock.highlight;
      const startY = H / 2 - ((lines.length - 1) * 64) / 2;
      lines.forEach((line, idx) => {
        const y = startY + idx * 68;
        const isHi = hi !== null && hi !== undefined && idx === hi;
        ctx.font = '600 30px ui-monospace, SFMono-Regular, Menlo, monospace';
        ctx.textAlign = 'center';
        if (isHi) {
          const w = Math.min(W - 140, Math.max(260, ctx.measureText(line).width + 48));
          ctx.strokeStyle = accent;
          ctx.lineWidth = 2.5;
          ctx.strokeRect(W / 2 - w / 2, y - 36, w, 52);
          ctx.fillStyle = accent;
        } else {
          ctx.fillStyle = '#ECECEC';
        }
        ctx.fillText(String(line), W / 2, y);
      });
    } else if (btype === 'graph') {
      const xr = activeBlock.x_range || [-5, 5];
      const yr = activeBlock.y_range || [-5, 5];
      const padL = 110;
      const padR = 80;
      const padT = 115;
      const padB = 85;
      const plotW = W - padL - padR;
      const plotH = H - padT - padB;

      ctx.fillStyle = '#ECECEC';
      ctx.font = '600 22px Inter, system-ui, sans-serif';
      ctx.fillText(activeBlock.label || `y = ${activeBlock.expression || ''}`, padL, 96);

      const toX = (xv: number) => padL + ((xv - xr[0]) / (xr[1] - xr[0])) * plotW;
      const toY = (yv: number) => padT + plotH - ((yv - yr[0]) / (yr[1] - yr[0])) * plotH;

      // Grid & axes
      ctx.strokeStyle = 'rgba(148,163,184,0.28)';
      ctx.lineWidth = 1.5;
      const xAxisY = Math.min(padT + plotH, Math.max(padT, toY(0)));
      const yAxisX = Math.min(padL + plotW, Math.max(padL, toX(0)));
      ctx.beginPath();
      ctx.moveTo(padL, xAxisY);
      ctx.lineTo(padL + plotW, xAxisY);
      ctx.moveTo(yAxisX, padT);
      ctx.lineTo(yAxisX, padT + plotH);
      ctx.stroke();

      // Axis labels
      ctx.fillStyle = '#94A3B8';
      ctx.font = '400 14px Inter, system-ui, sans-serif';
      ctx.fillText(`${xr[0]}`, padL, xAxisY + 20);
      ctx.textAlign = 'right';
      ctx.fillText(`${xr[1]}`, padL + plotW, xAxisY + 20);
      ctx.textAlign = 'left';

      // Animated curve
      const fn = compileSafeMathExpr(activeBlock.expression || 'x');
      const samples = 220;
      const maxSample = Math.max(2, Math.floor(samples * Math.min(1, t)));
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      let penDown = false;
      for (let i = 0; i <= maxSample; i++) {
        const xv = xr[0] + (xr[1] - xr[0]) * (i / samples);
        let yv = fn(xv);
        if (!Number.isFinite(yv)) {
          yv = fn(xv + 1e-6);
        }
        if (!Number.isFinite(yv) || yv < yr[0] - 2 || yv > yr[1] + 2) {
          penDown = false;
          continue;
        }
        const cx = toX(xv);
        const cy = toY(Math.max(yr[0], Math.min(yr[1], yv)));
        if (!penDown) {
          ctx.moveTo(cx, cy);
          penDown = true;
        } else {
          ctx.lineTo(cx, cy);
        }
      }
      ctx.stroke();
    } else if (btype === 'number_line') {
      const nMin = activeBlock.min ?? -5;
      const nMax = activeBlock.max ?? 5;
      const pad = 110;
      const y = H / 2 + 10;
      ctx.strokeStyle = '#94A3B8';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(pad, y);
      ctx.lineTo(W - pad, y);
      ctx.stroke();

      ctx.fillStyle = '#94A3B8';
      ctx.font = '400 16px Inter, system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(String(nMin), pad, y + 32);
      ctx.fillText(String(nMax), W - pad, y + 32);

      (activeBlock.points || []).forEach((pt) => {
        const ratio = (pt - nMin) / Math.max(1e-6, nMax - nMin);
        const cx = pad + Math.max(0, Math.min(1, ratio)) * (W - 2 * pad);
        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.arc(cx, y, 8 * Math.min(1, t * 1.4), 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#ECECEC';
        ctx.fillText(String(pt), cx, y - 20);
      });
    } else if (btype === 'bar_chart') {
      const labels = activeBlock.labels || [];
      const values = activeBlock.values || [];
      const maxV = Math.max(...values.map((v) => Math.abs(v)), 1);
      const n = Math.max(1, labels.length);
      const areaW = W - 180;
      const slot = areaW / n;
      const barW = Math.min(72, slot * 0.62);
      const baseY = H - 100;
      labels.forEach((lbl, i) => {
        const val = values[i] || 0;
        const barH = Math.max(8, (Math.abs(val) / maxV) * 240 * Math.min(1, t * 1.2));
        const x = 90 + i * slot + (slot - barW) / 2;
        ctx.fillStyle = i % 2 === 0 ? accent : '#64748B';
        ctx.fillRect(x, baseY - barH, barW, barH);
        ctx.fillStyle = '#ECECEC';
        ctx.font = '600 16px Inter, system-ui, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(String(val), x + barW / 2, baseY - barH - 10);
        ctx.fillStyle = '#94A3B8';
        ctx.font = '400 14px Inter, system-ui, sans-serif';
        ctx.fillText(String(lbl).slice(0, 12), x + barW / 2, baseY + 24);
      });
    } else if (btype === 'flow') {
      const nodes = activeBlock.nodes || [];
      const edges = activeBlock.edges || [];
      const n = Math.max(1, nodes.length);
      const areaW = W - 120;
      const step = areaW / n;
      const boxW = Math.min(170, step * 0.72);
      const boxH = 68;
      const cy = H / 2;
      const centers = nodes.map((_, i) => 60 + i * step + step / 2);

      // Draw edges
      ctx.strokeStyle = accent;
      ctx.lineWidth = 2.5;
      edges.forEach(([u, v]) => {
        if (u < 0 || v < 0 || u >= n || v >= n) return;
        const x1 = centers[u] + boxW / 2;
        const x2 = centers[v] - boxW / 2;
        ctx.beginPath();
        ctx.moveTo(x1, cy);
        ctx.lineTo(x2, cy);
        ctx.stroke();
        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.moveTo(x2, cy);
        ctx.lineTo(x2 - 8, cy - 5);
        ctx.lineTo(x2 - 8, cy + 5);
        ctx.closePath();
        ctx.fill();
      });

      // Draw nodes
      nodes.forEach((lbl, i) => {
        const bx = centers[i] - boxW / 2;
        ctx.fillStyle = '#171717';
        ctx.strokeStyle = '#94A3B8';
        ctx.lineWidth = 1.5;
        ctx.fillRect(bx, cy - boxH / 2, boxW, boxH);
        ctx.strokeRect(bx, cy - boxH / 2, boxW, boxH);
        ctx.fillStyle = '#ECECEC';
        ctx.font = '600 15px Inter, system-ui, sans-serif';
        ctx.textAlign = 'center';
        ctx.fillText(String(lbl).slice(0, 16), centers[i], cy + 5);
      });
    } else {
      // summary
      const txt = activeBlock.text || activeBlock.narration || '';
      ctx.strokeStyle = accent;
      ctx.lineWidth = 2;
      ctx.fillStyle = '#141B2D';
      ctx.fillRect(88, 130, W - 176, H - 240);
      ctx.strokeRect(88, 130, W - 176, H - 240);
      ctx.fillStyle = '#ECECEC';
      ctx.font = '500 26px Inter, system-ui, sans-serif';
      ctx.textAlign = 'center';
      const lines = wrapLines(ctx, txt, W - 240);
      const startY = H / 2 - ((lines.length - 1) * 34) / 2;
      lines.forEach((l, i) => ctx.fillText(l, W / 2, startY + i * 38));
    }

    ctx.restore();
  }, [activeBlock, blocks.length, progress, safeIdx, spec.title]);

  if (!blocks.length) return null;

  return (
    <div className="space-y-3">
      <div className="overflow-hidden rounded-xl border border-black/10 bg-[#0B1020] dark:border-white/10">
        <canvas ref={canvasRef} width={960} height={540} className="aspect-video w-full block" />
      </div>

      {/* Controls + Live Narration Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-black/10 bg-white px-3 py-2 text-xs dark:border-white/10 dark:bg-[#212121]">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setPlaying((p) => !p)}
            aria-label={playing ? 'Pause animation' : 'Play animation with voice'}
            className="inline-flex items-center gap-1.5 rounded-lg bg-[#0d0d0d] px-3 py-1.5 font-medium text-white dark:bg-white dark:text-[#0d0d0d]"
          >
            {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            {playing ? 'Pause' : 'Play with Voice'}
          </button>

          <button
            type="button"
            onClick={() => {
              setPlaying(false);
              setBlockIdx((i) => Math.max(0, i - 1));
            }}
            disabled={safeIdx === 0}
            aria-label="Previous slide"
            className="rounded-lg border border-black/10 p-1.5 disabled:opacity-30 dark:border-white/10"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              setPlaying(false);
              setBlockIdx((i) => Math.min(blocks.length - 1, i + 1));
            }}
            disabled={safeIdx >= blocks.length - 1}
            aria-label="Next slide"
            className="rounded-lg border border-black/10 p-1.5 disabled:opacity-30 dark:border-white/10"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>

          <button
            type="button"
            onClick={() => setMuted((m) => !m)}
            aria-label={muted ? 'Unmute narration' : 'Mute narration'}
            className="rounded-lg border border-black/10 p-1.5 dark:border-white/10"
          >
            {muted ? <VolumeX className="h-3.5 w-3.5" /> : <Volume2 className="h-3.5 w-3.5" />}
          </button>

          <button
            type="button"
            onClick={handleDownloadVideo}
            disabled={recording}
            aria-label="Download animation video"
            className="inline-flex items-center gap-1.5 rounded-lg border border-black/10 px-2.5 py-1.5 text-xs font-medium text-[#0d0d0d] hover:bg-black/5 disabled:opacity-50 dark:border-white/10 dark:text-[#ececec] dark:hover:bg-white/5"
          >
            <Download className="h-3.5 w-3.5" />
            {recording ? 'Saving…' : 'Save Video'}
          </button>
        </div>

        <div className="flex flex-wrap gap-1">
          {blocks.map((b, i) => (
            <button
              key={i}
              type="button"
              onClick={() => {
                setBlockIdx(i);
                setPlaying(true);
              }}
              className={clsx(
                'rounded-md px-2 py-1 text-[11px] font-medium transition-colors',
                i === safeIdx
                  ? 'bg-[#10a37f] text-white'
                  : 'border border-black/10 text-[#5d5d5d] hover:bg-black/5 dark:border-white/10 dark:text-[#a1a1a1]',
              )}
            >
              {i + 1}. {b.type}
            </button>
          ))}
        </div>
      </div>

      <p className="rounded-xl border border-black/10 bg-[#fafafa] px-3 py-2 text-xs text-[#5d5d5d] dark:border-white/10 dark:bg-[#262626] dark:text-[#ececec]">
        <span className="mr-2 font-semibold text-[#10a37f]">Narration:</span>
        {activeBlock?.narration}
      </p>
    </div>
  );
}
