import { AlertCircle, AlertTriangle, Inbox, Loader2 } from "lucide-react";

export function LoadingState({ label = "Loading data..." }) {
  return (
    <div className="flex items-center justify-center gap-2.5 rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500">
      <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
      <span>{label}</span>
    </div>
  );
}

export function ErrorBanner({ title = "Request Failed", message }) {
  if (!message) return null;
  return (
    <div className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
      <div>
        <p className="font-medium">{title}</p>
        <p className="mt-0.5 text-rose-700">{message}</p>
      </div>
    </div>
  );
}

export function WarningBanner({ title = "Data Quality Notice", items = [] }) {
  if (!items || items.length === 0) return null;
  return (
    <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
      <div>
        <p className="font-medium">{title}</p>
        <ul className="mt-1 list-disc space-y-1 pl-4 text-amber-800">
          {items.map((item, idx) => (
            <li key={idx}>{item}</li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export function EmptyState({ title, description }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center">
      <Inbox className="h-6 w-6 text-slate-400" />
      <p className="mt-2 text-sm font-medium text-slate-800">{title}</p>
      {description && <p className="mt-1 max-w-md text-xs text-slate-500">{description}</p>}
    </div>
  );
}
