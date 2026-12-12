import type { ReactNode } from "react";
import ReactAvatar from "react-avatar";

export function Card({
  title,
  value,
  hint,
  accent,
}: {
  title: string;
  value: ReactNode;
  hint?: ReactNode;
  accent?: "green" | "red" | "blue" | "amber";
}) {
  return (
    <div className={`card ${accent ? `card-${accent}` : ""}`}>
      <div className="card-title">{title}</div>
      <div className="card-value">{value}</div>
      {hint !== undefined && <div className="card-hint">{hint}</div>}
    </div>
  );
}

// ============================================
// Avatares (react-avatar: iniciales, sin emojis)
// ============================================
const AVATAR_COLORS = [
  "#4f7cff",
  "#1f9d63",
  "#b7791f",
  "#7c5cd6",
  "#d6456b",
  "#0e9f9a",
];

export function avatarColor(seed: string): string {
  let hash = 0;
  for (let i = 0; i < seed.length; i += 1) {
    hash = (hash * 31 + seed.charCodeAt(i)) | 0;
  }
  return AVATAR_COLORS[Math.abs(hash) % AVATAR_COLORS.length];
}

const NAME_STOPWORDS = new Set([
  "de",
  "del",
  "la",
  "las",
  "el",
  "los",
  "y",
  "en",
  "para",
  "con",
  "of",
  "the",
  "and",
]);

function initialsFor(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  const meaningful = parts.filter((p) => !NAME_STOPWORDS.has(p.toLowerCase()));
  const chosen = (meaningful.length ? meaningful : parts).slice(0, 2);
  return chosen.map((p) => p[0]?.toUpperCase() ?? "").join("") || "?";
}

export function Avatar({
  seed,
  name,
  size = "md",
}: {
  seed?: string;
  name?: string;
  role?: string;
  tags?: string[];
  size?: "sm" | "md" | "lg" | "xl";
}) {
  const label = name?.trim() || seed || "Agente";
  const px = { sm: 30, md: 36, lg: 54, xl: 76 }[size];
  return (
    <ReactAvatar
      name={label}
      initials={initialsFor(label)}
      size={`${px}`}
      round
      color={avatarColor(seed ?? label)}
      maxInitials={2}
      textSizeRatio={2.45}
      className="avatar-react"
    />
  );
}

export function formatClock(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return d.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

const STATUS_CLASS: Record<string, string> = {
  completed: "pill-green",
  running: "pill-blue",
  pending: "pill-amber",
  failed: "pill-red",
  cancelled: "pill-gray",
  success: "pill-green",
  error: "pill-red",
};

export function StatusPill({ status }: { status: string }) {
  return <span className={`pill ${STATUS_CLASS[status] ?? "pill-gray"}`}>{status}</span>;
}

export function Spinner() {
  return <span className="spinner" aria-label="cargando" />;
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

export function formatDuration(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined) return "—";
  if (seconds < 60) return `${seconds.toFixed(1)}s`;
  const m = Math.floor(seconds / 60);
  const s = Math.round(seconds % 60);
  return `${m}m ${s}s`;
}

function parseIsoDate(iso: string): Date {
  const hasZone = iso.endsWith("Z") || /[+-]\d{2}:\d{2}$/.test(iso);
  return new Date(hasZone ? iso : `${iso}Z`);
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return parseIsoDate(iso).toLocaleString();
}

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = parseIsoDate(iso).getTime();
  if (Number.isNaN(d)) return "—";
  const diff = Math.max(0, Date.now() - d);
  const s = Math.floor(diff / 1000);
  if (s < 60) return `hace ${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `hace ${m}m`;
  const h = Math.floor(m / 60);
  if (h < 24) return `hace ${h}h`;
  return `hace ${Math.floor(h / 24)}d`;
}

export function ErrorBanner({ error }: { error: string | null }) {
  if (!error) return null;
  return <div className="error-banner">{error}</div>;
}
