"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { motion } from "framer-motion";
import {
  ArrowRight,
  BarChart3,
  Bot,
  Database,
  ShieldCheck,
  Sparkles,
  TrendingUp,
} from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import type { User } from "@/lib/types";
import { Badge, Button, Card, Input } from "@/components/ui";

export default function LandingPage() {
  const router = useRouter();
  const { user, loadingAuth, loginWithToken, toast } = useApp();

  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);

  useEffect(() => {
    if (!loadingAuth && user) {
      router.replace("/dashboard");
    }
  }, [loadingAuth, user, router]);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    try {
      const path = mode === "login" ? "/auth/login" : "/auth/register";
      const body =
        mode === "login"
          ? { email, password }
          : { email, full_name: fullName, password };
      const res = await apiFetch<{ access_token: string; user: User }>(path, {
        method: "POST",
        body: JSON.stringify(body),
      });
      await loginWithToken(res.access_token, res.user);
      toast(`Welcome to BizMind AI, ${res.user.full_name}!`, "success");
      router.push("/dashboard");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Authentication failed", "error");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDemoMode() {
    setDemoLoading(true);
    try {
      const res = await apiFetch<{ access_token: string; user: User }>("/auth/demo", {
        method: "POST",
      });
      await loginWithToken(res.access_token, res.user);
      toast("Loaded 4 synthetic demo businesses across industries!", "success");
      router.push("/dashboard");
    } catch (err) {
      toast(err instanceof Error ? err.message : "Could not enter Demo Mode. Is backend running?", "error");
    } finally {
      setDemoLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-white text-[#18221e] flex flex-col">
      {/* Top Bar */}
      <header className="border-b border-[#eef3f0] bg-white/90 backdrop-blur">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="flex size-8 items-center justify-center rounded-xl bg-[#0f3d2e] text-white">
              <Sparkles className="size-4" />
            </div>
            <span className="text-[16px] font-semibold tracking-tight text-[#0f3d2e]">
              BizMind <span className="text-[#10b981]">AI</span>
            </span>
          </div>
          <div className="flex items-center gap-3">
            <Badge variant="emerald">Universal Dataset Engine</Badge>
            <Button variant="secondary" size="sm" loading={demoLoading} onClick={handleDemoMode}>
              Try Live Demo
            </Button>
          </div>
        </div>
      </header>

      {/* Main Split Hero + Auth */}
      <main className="flex-1 max-w-7xl mx-auto w-full px-6 py-12 lg:py-20 grid lg:grid-cols-12 gap-12 items-center">
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4 }}
          className="lg:col-span-7 space-y-6"
        >
          <Badge variant="forest">Built for MSMEs · Zero Spreadsheet Redesign</Badge>
          <h1 className="text-4xl lg:text-5xl font-bold tracking-tight text-[#0f3d2e] leading-[1.1]">
            Turn any business Excel or CSV into real{" "}
            <span className="text-[#10b981]">AI intelligence.</span>
          </h1>
          <p className="text-base lg:text-lg text-[#54655e] max-w-xl leading-relaxed">
            Upload messy, unfamiliar spreadsheets from Retail, Restaurants, Textiles,
            or Manufacturing. BizMind profiles columns, validates quality, runs real
            ML forecasts, detects anomalies, and grounds every AI answer in exact
            Python calculations.
          </p>

          <div className="grid sm:grid-cols-2 gap-4 pt-2">
            {[
              { icon: Database, title: "Universal Mapping", desc: "Auto-detects columns, sheets & joins across industries." },
              { icon: TrendingUp, title: "Real ML Forecasting", desc: "ETS, ARIMA & XGBoost validated via chronological splits." },
              { icon: Bot, title: "Tool-Calling AI", desc: "Gemini, OpenAI & Groq with zero fabricated numbers." },
              { icon: ShieldCheck, title: "Strict Provenance", desc: "Immutable raw uploads, isolated workspaces & encrypted keys." },
            ].map((f) => (
              <div key={f.title} className="flex items-start gap-3 p-3.5 rounded-xl border border-[#eef3f0] bg-[#f9fbfa]">
                <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-[#ecfdf5] text-[#0f3d2e]">
                  <f.icon className="size-4" />
                </div>
                <div>
                  <p className="text-sm font-semibold text-[#18221e]">{f.title}</p>
                  <p className="text-xs text-[#64756e] mt-0.5">{f.desc}</p>
                </div>
              </div>
            ))}
          </div>

          <div className="flex flex-wrap items-center gap-3 pt-2">
            <Button size="lg" variant="emerald" loading={demoLoading} onClick={handleDemoMode}>
              <BarChart3 className="size-4" />
              Explore 4 Synthetic Demo Businesses
              <ArrowRight className="size-4" />
            </Button>
            <span className="text-xs text-[#6e7f78]">
              Supermarket · Restaurant · Textiles · Manufacturing
            </span>
          </div>
        </motion.div>

        {/* Auth Card */}
        <motion.div
          initial={{ opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, delay: 0.08 }}
          className="lg:col-span-5"
        >
          <Card className="p-7 shadow-[0_12px_40px_rgba(15,61,46,0.08)] border-[#e1eae5]">
            <div className="flex rounded-xl bg-[#f1f6f3] p-1 mb-6">
              <button
                type="button"
                onClick={() => setMode("login")}
                className={`flex-1 rounded-lg py-2 text-xs font-semibold transition cursor-pointer ${
                  mode === "login" ? "bg-white text-[#0f3d2e] shadow-sm" : "text-[#5f6f68]"
                }`}
              >
                Sign In
              </button>
              <button
                type="button"
                onClick={() => setMode("register")}
                className={`flex-1 rounded-lg py-2 text-xs font-semibold transition cursor-pointer ${
                  mode === "register" ? "bg-white text-[#0f3d2e] shadow-sm" : "text-[#5f6f68]"
                }`}
              >
                Create Account
              </button>
            </div>

            <h2 className="text-lg font-semibold text-[#18221e]">
              {mode === "login" ? "Sign in to your workspace" : "Start your BizMind workspace"}
            </h2>
            <p className="text-xs text-[#64756e] mt-1 mb-5">
              {mode === "login"
                ? "Access your isolated business datasets and forecasts."
                : "Create a free account to upload your own Excel or CSV files."}
            </p>

            <form onSubmit={handleSubmit} className="space-y-4">
              {mode === "register" && (
                <div>
                  <label className="block text-xs font-medium text-[#42524b] mb-1">Full Name</label>
                  <Input
                    required
                    placeholder="Priya Sharma"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                  />
                </div>
              )}
              <div>
                <label className="block text-xs font-medium text-[#42524b] mb-1">Work Email</label>
                <Input
                  required
                  type="email"
                  placeholder="owner@business.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-[#42524b] mb-1">Password</label>
                <Input
                  required
                  type="password"
                  minLength={6}
                  placeholder="••••••••"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <Button type="submit" className="w-full" size="lg" loading={submitting}>
                {mode === "login" ? "Sign In" : "Create Account"}
              </Button>
            </form>

            <div className="relative my-5">
              <div className="absolute inset-0 flex items-center">
                <div className="w-full border-t border-[#e8efeb]" />
              </div>
              <div className="relative flex justify-center text-[11px] uppercase tracking-wider text-[#84958e]">
                <span className="bg-white px-2">or explore instantly</span>
              </div>
            </div>

            <Button
              type="button"
              variant="secondary"
              className="w-full"
              loading={demoLoading}
              onClick={handleDemoMode}
            >
              Launch Demonstration Mode (Synthetic Data)
            </Button>
          </Card>
        </motion.div>
      </main>
    </div>
  );
}
