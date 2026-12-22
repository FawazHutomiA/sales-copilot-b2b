"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

import { RichText, Thinking } from "@/components/ChatBits";
import { ResultBlock } from "@/components/AnalyticsBits";
import { Tooltip } from "@/components/Controls";
import { Skeleton, Spinner } from "@/components/Loading";
import { QuotaNote } from "@/components/Quota";
import { useMe } from "@/components/Session";
import { Alert } from "@/components/ui";
import { api, ApiError, type ChatMessage, type ChatThread, type ChatThreadSummary } from "@/lib/api";

const EXAMPLES = [
  "Bagaimana tren penjualan 12 bulan terakhir?",
  "Wilayah mana yang paling turun bulan ini dibanding bulan lalu?",
  "5 pelanggan dengan pembelian terbesar 3 bulan terakhir, beserta marginnya",
];

export default function AskPage() {
  return (
    <Suspense fallback={<AskSkeleton />}>
      <Ask />
    </Suspense>
  );
}

function Ask() {
  const me = useMe();
  const router = useRouter();
  const params = useSearchParams();
  const threadParam = Number(params.get("t")) || null;

  const [threads, setThreads] = useState<ChatThreadSummary[] | null>(null);
  const [thread, setThread] = useState<ChatThread | null>(null);
  const [loading, setLoading] = useState(false);
  const [pending, setPending] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);

  const loadThreads = useCallback(() => {
    api<{ threads: ChatThreadSummary[] }>("/api/analytics/threads").then((r) => setThreads(r.threads)).catch(() => setThreads([]));
  }, []);
  useEffect(loadThreads, [loadThreads]);

  useEffect(() => {
    setError("");
    if (!threadParam) {
      setThread(null);
      return;
    }
    if (thread?.id === threadParam) return;
    setLoading(true);
    api<ChatThread>(`/api/analytics/threads/${threadParam}`)
      .then(setThread)
      .catch((e: ApiError) => { setThread(null); setError(e.message); })
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [threadParam]);

  useEffect(() => {
    if (thread?.messages.length || pending) bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [thread?.messages.length, pending]);

  function open(id: number | null) {
    router.push(id ? `/analitik/tanya?t=${id}` : "/analitik/tanya");
    input.current?.focus();
  }

  async function send(message: string) {
    message = message.trim();
    if (!message || pending) return;
    setError("");
    setPending(message);
    setText("");
    try {
      const updated = await api<ChatThread>("/api/analytics/ask", "POST", { thread_id: thread?.id ?? null, message });
      setThread(updated);
      if (updated.id !== threadParam) router.replace(`/analitik/tanya?t=${updated.id}`);
      loadThreads();
    } catch (e) {
      setError((e as ApiError).message);
      setText(message);
    } finally {
      setPending(null);
      input.current?.focus();
    }
  }

  async function remove(id: number) {
    await api(`/api/analytics/threads/${id}`, "DELETE").catch(() => null);
    if (id === thread?.id) open(null);
    loadThreads();
  }

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    send(text);
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send(text);
    }
  }

  const messages: ChatMessage[] = [...(thread?.messages ?? []), ...(pending ? [{ role: "user" as const, text: pending }] : [])];
  const empty = messages.length === 0 && !loading;

  return (
    <div className="grid h-[calc(100vh-12.5rem)] min-h-[520px] grid-cols-1 grid-rows-[auto_minmax(0,1fr)] gap-4 md:grid-cols-[15rem_minmax(0,1fr)] md:grid-rows-1">
      <aside className="flex max-h-44 min-h-0 flex-col md:max-h-none rounded-2xl border border-slate-200 bg-white">
        <div className="border-b border-slate-100 p-3">
          <button onClick={() => open(null)}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-dashed border-slate-300 px-3 py-2 text-sm font-medium text-slate-700 transition hover:border-brand-600 hover:bg-brand-50 hover:text-brand-800">
            <span aria-hidden className="text-base leading-none">+</span> Percakapan baru
          </button>
        </div>
        <nav className="min-h-0 flex-1 space-y-0.5 overflow-y-auto p-2" aria-label="Riwayat percakapan">
          {!threads && [0, 1, 2, 3].map((i) => <Skeleton key={i} className="m-1 h-8" />)}
          {threads?.length === 0 && <p className="px-2 py-4 text-center text-xs text-slate-400">Belum ada percakapan</p>}
          {threads?.map((t) => (
            <div key={t.id} className={`group flex items-center rounded-lg ${t.id === threadParam ? "bg-brand-50" : "hover:bg-slate-50"}`}>
              <button onClick={() => open(t.id)}
                className={`min-w-0 flex-1 truncate px-2.5 py-2 text-left text-sm ${t.id === threadParam ? "font-medium text-brand-800" : "text-slate-600"}`}>
                {t.title}
              </button>
              <Tooltip text="Hapus percakapan">
                <button onClick={() => remove(t.id)} aria-label={`Hapus percakapan ${t.title}`}
                  className="mr-1 grid h-7 w-7 place-items-center rounded-md text-slate-400 opacity-0 transition hover:bg-red-50 hover:text-red-600 focus:opacity-100 group-hover:opacity-100">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} className="h-3.5 w-3.5" aria-hidden>
                    <path d="M4 7h16M9 7V4.5h6V7M6.5 7l.8 12.5h9.4L17.5 7" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                </button>
              </Tooltip>
            </div>
          ))}
        </nav>
      </aside>

      <section className="flex min-h-0 min-w-0 flex-col rounded-2xl border border-slate-200 bg-white">
        <div className="min-h-0 flex-1 overflow-y-auto px-6 py-6">
          {loading && <div className="space-y-4"><Skeleton className="ml-auto h-10 w-2/3" /><Skeleton className="h-24 w-3/4" /></div>}
          {empty && (
            <div className="mx-auto flex min-h-full max-w-xl flex-col items-center justify-center text-center">
              <span className="grid h-12 w-12 place-items-center rounded-2xl bg-brand-50 text-brand-700">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} className="h-6 w-6" aria-hidden>
                  <path d="M4 19h16M7 16V10M12 16V5M17 16v-4" strokeLinecap="round" />
                </svg>
              </span>
              <h1 className="mt-4 text-xl font-semibold">Tanya data penjualan</h1>
              <p className="mt-1.5 text-sm text-slate-500">
                Bertanya dalam bahasa sehari-hari. Asisten menulis query hanya-baca pada data {me.tenant.name},
                lalu menjawab dengan tabel, grafik, dan ringkasan. Setiap query bisa dilihat.
              </p>
              <div className="mt-6 grid w-full gap-2">
                {EXAMPLES.map((example) => (
                  <button key={example} onClick={() => send(example)}
                    className="rounded-xl border border-slate-200 px-4 py-2.5 text-left text-sm text-slate-600 transition hover:border-brand-600 hover:bg-brand-50/60 hover:text-brand-800">
                    {example}
                  </button>
                ))}
              </div>
            </div>
          )}
          <div className="space-y-5">
            {messages.map((m, i) => {
              if (m.role === "user") {
                return (
                  <div key={i} className="flex justify-end">
                    <div className="max-w-[75%] whitespace-pre-wrap rounded-2xl rounded-br-md bg-brand-700 px-4 py-2.5 text-sm text-white">{m.text}</div>
                  </div>
                );
              }
              if (m.role === "event") {
                return (
                  <div key={i} className="flex justify-center">
                    <span className="rounded-full bg-brand-50 px-3 py-1 text-xs font-medium text-brand-800">{m.text}</span>
                  </div>
                );
              }
              return (
                <div key={i} className="flex gap-3">
                  <span aria-hidden className="mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-brand-700 text-xs font-semibold text-white">TN</span>
                  <div className="min-w-0 flex-1 text-sm text-ink">
                    <RichText text={m.text} />
                    {m.results?.map((r, j) => <ResultBlock key={j} result={r} />)}
                  </div>
                </div>
              );
            })}
            {pending && (
              <div className="flex gap-3">
                <span aria-hidden className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-brand-700 text-xs font-semibold text-white">TN</span>
                <Thinking label="Menjalankan query…" />
              </div>
            )}
          </div>
          <div ref={bottom} />
        </div>

        <form onSubmit={onSubmit} noValidate className="border-t border-slate-100 p-3">
          {error && <div className="mb-3"><Alert>{error}</Alert></div>}
          <div className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-white p-2 transition focus-within:border-brand-600 focus-within:ring-2 focus-within:ring-brand-100">
            <textarea ref={input} value={text} rows={1} maxLength={1000} autoFocus
              onChange={(e) => {
                setText(e.target.value);
                e.target.style.height = "auto";
                e.target.style.height = `${Math.min(e.target.scrollHeight, 160)}px`;
              }}
              onKeyDown={onKeyDown}
              placeholder="Mis. Siapa sales dengan capaian target tertinggi bulan ini?"
              aria-label="Pertanyaan tentang data penjualan"
              className="max-h-40 min-h-10 flex-1 resize-none bg-transparent px-2 py-2 text-sm outline-none placeholder:text-slate-400" />
            <button type="submit" disabled={!text.trim() || !!pending} aria-label="Kirim"
              className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-brand-700 text-white transition hover:bg-brand-800 disabled:cursor-not-allowed disabled:opacity-40">
              {pending ? <Spinner size={16} /> : (
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={2} className="h-4 w-4" aria-hidden>
                  <path d="M5 12h14M13 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              )}
            </button>
          </div>
          <div className="mt-1.5 flex flex-wrap justify-between gap-x-4 px-2 text-[11px] text-slate-500">
            <span>Enter untuk kirim, Shift+Enter untuk baris baru. Angka berasal dari hasil query, bukan tebakan AI.</span>
            <QuotaNote refresh={`${thread?.id}-${thread?.messages.length}-${error}`} />
          </div>
        </form>
      </section>
    </div>
  );
}

function AskSkeleton() {
  return (
    <div className="grid h-[calc(100vh-12.5rem)] grid-cols-1 grid-rows-[auto_minmax(0,1fr)] gap-4 md:grid-cols-[15rem_minmax(0,1fr)] md:grid-rows-1" role="status" aria-label="Memuat analitik">
      <div className="space-y-2 rounded-2xl border border-slate-200 bg-white p-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-8" />)}</div>
      <div className="rounded-2xl border border-slate-200 bg-white p-6"><Skeleton className="h-24 w-2/3" /></div>
    </div>
  );
}
