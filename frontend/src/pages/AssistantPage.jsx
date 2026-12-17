import { useState } from "react";
import { Bot, Loader2, Plus, Send, User } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { sendAgentChat } from "../services/api";
import { ErrorBanner } from "../components/StateNotice";

const STARTER_PROMPTS = {
  parent: [
    "Show my child's upcoming sessions.",
    "What progress has my child made?",
    "Show my child's roadmap.",
    "How long is a mentor session?",
    "Please reschedule my next session.",
  ],
  teen: [
    "Hello",
    "When is my next session?",
    "What's left on my roadmap?",
    "How do I reschedule a session?",
    "I want to change my coach.",
  ],
  coach: [
    "List all my assigned students.",
    "What is the escalation SLA?",
    "What retention discount can a coach offer?",
    "Summarize my students' upcoming sessions.",
  ],
  admin: ["How can you help me today?"],
};

function makeConversationId() {
  return `conv_${Date.now().toString(36)}`;
}

export function AssistantPage() {
  const { session } = useAuth();
  const [conversationId, setConversationId] = useState(() => makeConversationId());
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const startNewConversation = () => {
    setConversationId(makeConversationId());
    setMessages([]);
    setError("");
  };

  const submitMessage = async (textToSend) => {
    const trimmed = textToSend.trim();
    if (!trimmed || loading) return;

    setError("");
    setInput("");
    const userMsg = {
      id: `u_${Date.now()}`,
      role: "user",
      content: trimmed,
    };
    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);

    try {
      const response = await sendAgentChat({
        conversationId,
        message: trimmed,
        auth: session,
      });

      const assistantMsg = {
        id: `a_${Date.now()}`,
        role: "assistant",
        content: response.answer,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err) {
      setError(
        err.message ||
          "Sorry, we could not complete your request right now. Please try again."
      );
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    submitMessage(input);
  };

  const starters = STARTER_PROMPTS[session?.role] || STARTER_PROMPTS.parent;

  return (
    <div className="flex h-[calc(100vh-8.5rem)] flex-col rounded-xl border border-slate-200 bg-white">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-5 py-3.5">
        <div>
          <h1 className="text-base font-semibold text-slate-900">
            Alcovia Assistant
          </h1>
          <p className="text-xs text-slate-500">
            Ask questions about sessions, progress, roadmaps, or program policies
          </p>
        </div>
        <button
          type="button"
          onClick={startNewConversation}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <Plus className="h-3.5 w-3.5" />
          <span>New Chat</span>
        </button>
      </div>

      {/* Messages */}
      <div className="flex-1 space-y-4 overflow-y-auto p-5">
        {messages.length === 0 && (
          <div className="mx-auto max-w-xl py-8 text-center">
            <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <Bot className="h-5 w-5" />
            </div>
            <h2 className="mt-3 text-sm font-semibold text-slate-900">
              How can I help you today?
            </h2>
            <p className="mt-1 text-xs text-slate-500">
              Choose a quick question below or type your own message.
            </p>
            <div className="mt-5 flex flex-wrap justify-center gap-2">
              {starters.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => submitMessage(prompt)}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-700 hover:border-indigo-300 hover:bg-indigo-50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`flex gap-3 ${msg.role === "user" ? "justify-end" : "justify-start"}`}
          >
            {msg.role === "assistant" && (
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-50 text-indigo-600">
                <Bot className="h-4 w-4" />
              </div>
            )}

            <div
              className={`max-w-2xl rounded-xl px-4 py-3 text-sm ${
                msg.role === "user"
                  ? "bg-indigo-600 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-800"
              }`}
            >
              <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>
            </div>

            {msg.role === "user" && (
              <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-200 text-slate-700">
                <User className="h-4 w-4" />
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
            <span>Thinking...</span>
          </div>
        )}
      </div>

      {/* Error + Composer */}
      <div className="space-y-3 border-t border-slate-200 p-4">
        <ErrorBanner title="Something went wrong" message={error} />
        <form onSubmit={handleSubmit} className="flex gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Type a message..."
            disabled={loading}
            className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none disabled:bg-slate-50"
          />
          <button
            type="submit"
            disabled={loading || !input.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            <span>Send</span>
          </button>
        </form>
      </div>
    </div>
  );
}
