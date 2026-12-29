"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Bot, Send, Settings, Sparkles, User, Wrench } from "lucide-react";
import { useApp } from "@/components/AppProvider";
import { apiFetch } from "@/lib/api";
import type { ChatMessage } from "@/lib/types";
import { Badge, Button, Card, Input } from "@/components/ui";

export default function AssistantPage() {
  const { activeBusiness, toast } = useApp();
  const [status, setStatus] = useState<{
    llm_configured: boolean;
    provider: string | null;
    model: string | null;
    disclosure: string;
    suggested_questions: string[];
  } | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!activeBusiness) return;
    setMessages([]);
    setSessionId(null);
    apiFetch(`/businesses/${activeBusiness.id}/assistant/status`)
      .then((res) => setStatus(res as typeof status))
      .catch(() => {});
  }, [activeBusiness?.id]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending]);

  async function sendQuestion(text: string) {
    if (!activeBusiness || !text.trim() || sending) return;
    const q = text.trim();
    setInput("");
    const userMsg: ChatMessage = {
      id: `local-${Date.now()}`,
      role: "user",
      content: q,
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setSending(true);
    try {
      const res = await apiFetch<{ session_id: string; message: ChatMessage }>(
        `/businesses/${activeBusiness.id}/assistant/chat`,
        {
          method: "POST",
          body: JSON.stringify({ message: q, session_id: sessionId }),
        }
      );
      setSessionId(res.session_id);
      setMessages((prev) => [...prev, res.message]);
    } catch (err) {
      toast(err instanceof Error ? err.message : "Assistant error", "error");
    } finally {
      setSending(false);
    }
  }

  function renderSimpleMarkdown(text: string) {
    // Lightweight safe renderer for bold, headings, lists, and code
    return text.split("\n").map((line, i) => {
      if (line.startsWith("### ")) {
        return <h4 key={i} className="font-semibold text-[#0f3d2e] text-sm mt-3 mb-1">{line.slice(4)}</h4>;
      }
      if (line.startsWith("> ")) {
        return <div key={i} className="border-l-2 border-amber-400 bg-amber-50/70 px-3 py-1.5 text-xs text-amber-900 rounded-r my-1">{line.slice(2)}</div>;
      }
      if (line.startsWith("---")) {
        return <hr key={i} className="my-2 border-[#e5ece8]" />;
      }
      const formatted = line
        .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
        .replace(/(^|[\s(])_([^_]+?)_(?=[\s).,;:]|$)/g, "$1<em class='text-[#5f6f68]'>$2</em>")
        .replace(/`(.+?)`/g, "<code class='bg-[#f1f5f3] px-1 rounded text-[11px] font-mono'>$1</code>");
      if (line.trim().startsWith("- ")) {
        return (
          <div key={i} className="flex gap-2 text-sm leading-relaxed pl-1">
            <span className="text-[#10b981]">•</span>
            <span dangerouslySetInnerHTML={{ __html: formatted.replace(/^\s*-\s*/, "") }} />
          </div>
        );
      }
      if (!line.trim()) return <div key={i} className="h-2" />;
      return <p key={i} className="text-sm leading-relaxed" dangerouslySetInnerHTML={{ __html: formatted }} />;
    });
  }

  return (
    <div className="flex flex-col h-[calc(100vh-8rem)] max-h-[820px] space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0f3d2e] flex items-center gap-2">
            AI Business Assistant
          </h1>
          <p className="text-xs text-[#5f6f68] mt-0.5">
            {status?.disclosure || "Calls deterministic Python analytical tools before answering."}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {messages.length > 0 && (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setMessages([]);
                setSessionId(null);
              }}
            >
              New Chat
            </Button>
          )}
          {status?.llm_configured ? (
            <Badge variant="emerald">
              <Sparkles className="size-3" /> {status.provider?.toUpperCase()} · {status.model}
            </Badge>
          ) : (
            <Link href="/settings">
              <Badge variant="amber" className="cursor-pointer hover:bg-amber-100">
                <Settings className="size-3" /> Configure LLM Key (Deterministic Mode Active)
              </Badge>
            </Link>
          )}
        </div>
      </div>

      {/* Messages Container */}
      <Card className="flex-1 flex flex-col overflow-hidden">
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {messages.length === 0 ? (
            <div className="h-full flex flex-col items-center justify-center text-center max-w-xl mx-auto space-y-5">
              <div className="flex size-14 items-center justify-center rounded-2xl bg-[#0f3d2e] text-white shadow-sm">
                <Bot className="size-7 text-[#34d399]" />
              </div>
              <div>
                <h2 className="text-lg font-semibold text-[#18221e]">
                  Ask anything about {activeBusiness?.name || "your business"}
                </h2>
                <p className="text-sm text-[#5f6f68] mt-1">
                  BizMind runs real analytical tools against your uploaded data and cites every number, source sheet, and date range.
                </p>
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                {(status?.suggested_questions || []).map((q) => (
                  <button
                    key={q}
                    onClick={() => sendQuestion(q)}
                    className="rounded-xl border border-[#dce6e0] bg-[#f8fbf9] px-3.5 py-2 text-xs font-medium text-[#0f3d2e] hover:bg-[#ecfdf5] hover:border-[#a7f3d0] transition cursor-pointer"
                  >
                    {q}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((m) => (
              <div key={m.id} className={`flex gap-3 ${m.role === "user" ? "justify-end" : "justify-start"}`}>
                {m.role === "assistant" && (
                  <div className="flex size-8 shrink-0 items-center justify-center rounded-xl bg-[#0f3d2e] text-[#34d399]">
                    <Bot className="size-4" />
                  </div>
                )}
                <div
                  className={`max-w-[82%] rounded-2xl px-4 py-3 ${
                    m.role === "user"
                      ? "bg-[#0f3d2e] text-white text-sm"
                      : "bg-[#f8fbf9] border border-[#e5ece8] text-[#18221e]"
                  }`}
                >
                  {m.role === "user" ? m.content : (
                    <div className="space-y-2">
                      <div className="space-y-0.5">{renderSimpleMarkdown(m.content)}</div>
                      {m.metadata?.structured?.evidence && m.metadata.structured.evidence.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-2">
                          {m.metadata.structured.evidence.map((ev, idx) => (
                            <div key={idx} className="rounded-lg border border-[#dce6e0] bg-white px-2.5 py-1">
                              <span className="text-[9px] uppercase tracking-wider text-[#6e7f78] block">{ev.label}</span>
                              <span className="text-[11px] font-mono font-semibold text-[#0f3d2e]">{ev.value}</span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                  {m.role === "assistant" && m.metadata && (
                    <div className="mt-3 pt-2 border-t border-[#e5ece8] flex flex-wrap items-center gap-1.5">
                      {m.metadata.ai_status === "ok" && m.metadata.provider && (
                        <Badge variant="emerald" className="text-[10px]">
                          {m.metadata.provider.toUpperCase()} · {m.metadata.model}
                        </Badge>
                      )}
                      {m.metadata.ai_status === "unconfigured" && (
                        <Badge variant="amber" className="text-[10px]">Not Configured</Badge>
                      )}
                      {m.metadata.ai_status === "error" && (
                        <Badge variant="red" className="text-[10px]">Provider Error</Badge>
                      )}
                      {m.metadata.tool_calls && m.metadata.tool_calls.length > 0 && (
                        <>
                          <Wrench className="size-3 text-[#6e7f78] ml-1" />
                          {m.metadata.tool_calls.map((tc, idx) => (
                            <Badge key={idx} variant="forest" className="text-[10px] font-mono">
                              {tc.tool}()
                            </Badge>
                          ))}
                        </>
                      )}
                      {m.metadata.latency_ms ? (
                        <span className="text-[10px] text-[#7c8e86] ml-1">
                          {m.metadata.latency_ms}ms{m.metadata.tokens ? ` · ${m.metadata.tokens} tok` : ""}
                        </span>
                      ) : null}
                    </div>
                  )}
                </div>
                {m.role === "user" && (
                  <div className="flex size-8 shrink-0 items-center justify-center rounded-xl bg-[#ecfdf5] text-[#0f3d2e]">
                    <User className="size-4" />
                  </div>
                )}
              </div>
            ))
          )}
          {sending && (
            <div className="flex items-center gap-2 text-xs text-[#5f6f68]">
              <div className="flex size-8 items-center justify-center rounded-xl bg-[#0f3d2e] text-[#34d399]">
                <Bot className="size-4 animate-pulse" />
              </div>
              Calling analytical tools & synthesizing response...
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Input Bar */}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            sendQuestion(input);
          }}
          className="border-t border-[#eef3f0] p-3 flex items-center gap-2 bg-white"
        >
          <Input
            aria-label="Ask a question about your business"
            placeholder="e.g., Why did my profit change? Which products sell slowly? Predict next 30 days..."
            value={input}
            onChange={(e) => setInput(e.target.value)}
            className="flex-1"
          />
          <Button type="submit" loading={sending} disabled={!input.trim()}>
            <Send className="size-4" /> Ask
          </Button>
        </form>
      </Card>
    </div>
  );
}
