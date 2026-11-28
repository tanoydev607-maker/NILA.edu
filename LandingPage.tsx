import { Link } from 'react-router-dom';
import { ArrowRight, BrainCircuit, CheckCircle2, Film, ShieldCheck, Workflow } from 'lucide-react';
import { Badge, Button, Card } from '../components/ui';

export function LandingPage() {
  return (
    <div className="min-h-screen bg-white text-[#0d0d0d] dark:bg-[#212121] dark:text-[#ececec]">
      <header className="mx-auto flex max-w-5xl items-center justify-between border-b border-black/10 px-6 py-4 dark:border-white/10">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-full bg-[#0d0d0d] text-sm font-bold text-white dark:bg-white dark:text-[#0d0d0d]">
            N
          </div>
          <span className="text-base font-semibold tracking-tight">NILA.edu</span>
          <Badge tone="teal">Hack the Vibe 2026</Badge>
        </div>
        <div className="flex items-center gap-2.5">
          <Link to="/login">
            <Button variant="secondary" size="sm">
              Log in
            </Button>
          </Link>
          <Link to="/login?mode=register">
            <Button size="sm">Sign up</Button>
          </Link>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 py-16">
        <div className="mx-auto max-w-2xl text-center">
          <Badge tone="indigo" className="mb-4">
            Educational Problem Solver Track
          </Badge>
          <h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">
            Adaptive Study Planning &amp; Manim-Narrated Lessons
          </h1>
          <p className="mt-4 text-base text-[#5d5d5d] dark:text-[#a1a1a1]">
            NILA.edu combines a deterministic prerequisite study optimizer (A02) with a fault-tolerant 7-step ManimGL
            and Kokoro-82M video rendering pipeline (A07) inside a clean conversational workspace.
          </p>
          <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
            <Link to="/login">
              <Button>
                Open NILA.edu
                <ArrowRight className="h-4 w-4" />
              </Button>
            </Link>
            <a href="#architecture">
              <Button variant="secondary">Inspect Architecture</Button>
            </a>
          </div>
        </div>

        <section id="architecture" className="mt-16 grid gap-4 md:grid-cols-3">
          <Card>
            <BrainCircuit className="h-6 w-6 text-[#10a37f]" />
            <h2 className="mt-3 text-base font-semibold">A02: Constraint Study Planner</h2>
            <p className="mt-1.5 text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
              Topological prerequisite DAG + precedence-adjusted EDF scheduling. Detects infeasibility and computes
              verified minimal relaxations.
            </p>
          </Card>

          <Card>
            <Workflow className="h-6 w-6 text-[#10a37f]" />
            <h2 className="mt-3 text-base font-semibold">A07: Checkpointed Pipeline</h2>
            <p className="mt-1.5 text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
              7-stage workflow (Spec → Voice → Soundtrack → ManimGL → Mux → WebVTT → Atomic Publish) with retries,
              fault injection, and resume.
            </p>
          </Card>

          <Card>
            <Film className="h-6 w-6 text-[#10a37f]" />
            <h2 className="mt-3 text-base font-semibold">ManimGL + Kokoro-82M</h2>
            <p className="mt-1.5 text-sm text-[#5d5d5d] dark:text-[#a1a1a1]">
              AST-sandboxed curves, equations, and flow diagrams paired with offline neural narration, chapter markers,
              and synced transcripts.
            </p>
          </Card>
        </section>

        <Card className="mt-8">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h3 className="flex items-center gap-2 text-sm font-semibold">
                <ShieldCheck className="h-4 w-4 text-[#10a37f]" />
                Demo Accounts Ready for Judging
              </h3>
              <p className="mt-1 text-xs text-[#5d5d5d] dark:text-[#a1a1a1]">
                One-click fill on the login page for Student (<code>alice@nila.edu</code> / <code>bob@nila.edu</code>),
                Instructor (<code>teacher@nila.edu</code>), or Admin (<code>admin@nila.edu</code>) — password{' '}
                <code>NilaDemo!2026</code>.
              </p>
            </div>
            <div className="flex items-center gap-1.5 text-xs font-medium text-[#10a37f]">
              <CheckCircle2 className="h-4 w-4" />
              M01–M08 + A02 + A07
            </div>
          </div>
        </Card>
      </main>
    </div>
  );
}
