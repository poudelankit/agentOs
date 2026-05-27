import Link from "next/link";
import { Bot, Zap, Shield, Activity, ArrowRight } from "lucide-react";

export default function Home() {
  return (
    <main className="min-h-screen bg-gradient-to-br from-gray-950 via-gray-900 to-gray-800 text-white">
      {/* Header */}
      <nav className="border-b border-white/10 px-8 py-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Bot className="h-6 w-6 text-blue-400" />
          <span className="text-xl font-bold">AgentOS</span>
        </div>
        <div className="flex gap-4">
          <Link
            href="/login"
            className="px-4 py-2 text-sm text-gray-300 hover:text-white transition"
          >
            Sign in
          </Link>
          <Link
            href="/register"
            className="px-4 py-2 text-sm bg-blue-600 hover:bg-blue-500 rounded-lg transition"
          >
            Get started
          </Link>
        </div>
      </nav>

      {/* Hero */}
      <div className="max-w-5xl mx-auto px-8 pt-24 pb-16 text-center">
        <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-blue-500/10 border border-blue-500/20 text-blue-400 text-sm mb-6">
          <Zap className="h-3.5 w-3.5" />
          Production-ready multi-agent orchestration
        </div>
        <h1 className="text-5xl md:text-6xl font-bold mb-6 bg-gradient-to-r from-white to-gray-400 bg-clip-text text-transparent">
          Build AI project teams
          <br />
          that actually work
        </h1>
        <p className="text-lg text-gray-400 max-w-2xl mx-auto mb-10">
          AgentOS lets you create multi-agent teams with structured workflows,
          human-in-the-loop controls, provider resilience, and a complete audit trail.
          Model-agnostic. RBAC-protected. Production-grade.
        </p>
        <div className="flex gap-4 justify-center">
          <Link
            href="/register"
            className="flex items-center gap-2 px-6 py-3 bg-blue-600 hover:bg-blue-500 rounded-lg font-medium transition"
          >
            Start building <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href="/docs"
            className="px-6 py-3 border border-white/20 hover:border-white/40 rounded-lg font-medium transition"
          >
            View docs
          </Link>
        </div>
      </div>

      {/* Features */}
      <div className="max-w-5xl mx-auto px-8 pb-24 grid md:grid-cols-3 gap-6">
        {[
          {
            icon: <Bot className="h-5 w-5 text-blue-400" />,
            title: "Multi-agent workflows",
            desc: "Supervisor, worker, and reviewer agents. Structured task communication. No random agent debate.",
          },
          {
            icon: <Shield className="h-5 w-5 text-green-400" />,
            title: "Human-in-the-loop",
            desc: "SLA-bound approval queues. Every wait state has a timeout. Human always overrides.",
          },
          {
            icon: <Activity className="h-5 w-5 text-purple-400" />,
            title: "Provider resilience",
            desc: "Circuit breakers, retry policies, fallback routing. OpenAI, Claude, Gemini — all in one.",
          },
        ].map((f) => (
          <div key={f.title} className="p-6 rounded-xl border border-white/10 bg-white/5 hover:bg-white/[0.07] transition">
            <div className="flex items-center gap-2 mb-3">
              {f.icon}
              <h3 className="font-semibold">{f.title}</h3>
            </div>
            <p className="text-sm text-gray-400">{f.desc}</p>
          </div>
        ))}
      </div>
    </main>
  );
}
