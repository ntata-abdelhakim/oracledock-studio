import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  ClipboardCheck,
  Database,
  Gauge,
  LayoutDashboard,
  Moon,
  ScrollText,
  Search,
  Settings,
  ShieldCheck,
  Sun,
  Table2,
  TerminalSquare,
} from "lucide-react";
import { api } from "../lib/api";
import { useTheme } from "../lib/theme";
import { useToast } from "./Toast";

type Item = {
  id: string;
  label: string;
  hint: string;
  icon: typeof LayoutDashboard;
  run: () => void;
};

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  const navigate = useNavigate();
  const { dark, toggle } = useTheme();
  const toast = useToast();
  const queryClient = useQueryClient();
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const backup = useMutation({
    mutationFn: api.runBackup,
    onSuccess: () => {
      toast.push("Backup queued", "success");
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      navigate("/backups");
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const tests = useMutation({
    mutationFn: () => api.runTests("safe"),
    onSuccess: () => {
      toast.push("Test suite queued", "success");
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
      navigate("/tests");
    },
    onError: (error: Error) => toast.push(error.message, "danger"),
  });

  const items = useMemo<Item[]>(() => {
    const go = (path: string) => () => {
      navigate(path);
      onClose();
    };
    return [
      { id: "overview", label: "Overview", hint: "Monitor", icon: LayoutDashboard, run: go("/") },
      { id: "schema", label: "Schema Explorer", hint: "Explore", icon: Database, run: go("/schema") },
      { id: "data", label: "Data Browser", hint: "Explore", icon: Table2, run: go("/data") },
      { id: "sql", label: "SQL Workbench", hint: "Explore", icon: TerminalSquare, run: go("/sql") },
      { id: "operations", label: "Operations", hint: "Operate", icon: Gauge, run: go("/operations") },
      { id: "audit", label: "Audit Trail", hint: "Operate", icon: ShieldCheck, run: go("/audit") },
      { id: "backups", label: "Backups & Restore", hint: "Operate", icon: Archive, run: go("/backups") },
      { id: "tests", label: "Test Center", hint: "Operate", icon: ClipboardCheck, run: go("/tests") },
      { id: "logs", label: "Logs", hint: "Operate", icon: ScrollText, run: go("/logs") },
      { id: "settings", label: "Settings", hint: "System", icon: Settings, run: go("/settings") },
      {
        id: "backup-now",
        label: "Create backup now",
        hint: "Action",
        icon: Archive,
        run: () => {
          onClose();
          backup.mutate();
        },
      },
      {
        id: "tests-safe",
        label: "Run safe test suite",
        hint: "Action",
        icon: ClipboardCheck,
        run: () => {
          onClose();
          tests.mutate();
        },
      },
      {
        id: "theme",
        label: dark ? "Switch to light theme" : "Switch to dark theme",
        hint: "Action",
        icon: dark ? Sun : Moon,
        run: () => {
          toggle();
          onClose();
        },
      },
    ];
  }, [dark, navigate, onClose, toggle, backup, tests]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return items;
    return items.filter((item) =>
      `${item.label} ${item.hint}`.toLowerCase().includes(needle),
    );
  }, [items, query]);

  useEffect(() => {
    if (open) {
      setQuery("");
      setIndex(0);
      window.setTimeout(() => inputRef.current?.focus(), 40);
    }
  }, [open]);

  useEffect(() => {
    setIndex(0);
  }, [query]);

  if (!open) return null;

  const choose = (item: Item | undefined) => {
    if (item) item.run();
  };

  return (
    <div
      className="fixed inset-0 z-[70] flex items-start justify-center bg-black/60 px-4 pt-[12vh] backdrop-blur-md"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className="dialog w-full max-w-[560px] overflow-hidden"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            event.preventDefault();
            onClose();
          } else if (event.key === "ArrowDown") {
            event.preventDefault();
            setIndex((current) => Math.min(current + 1, filtered.length - 1));
          } else if (event.key === "ArrowUp") {
            event.preventDefault();
            setIndex((current) => Math.max(current - 1, 0));
          } else if (event.key === "Enter") {
            event.preventDefault();
            choose(filtered[index]);
          }
        }}
      >
        <div className="flex items-center gap-2 border-b border-[var(--border)] px-4">
          <Search size={16} className="text-[var(--muted)]" />
          <input
            ref={inputRef}
            className="h-12 w-full bg-transparent text-[13px] outline-none placeholder:text-[var(--faint)]"
            placeholder="Jump to a page or run an action..."
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <span className="kbd">esc</span>
        </div>
        <div className="max-h-[46vh] overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <div className="muted px-3 py-8 text-center text-[12.5px]">No matches</div>
          ) : (
            filtered.map((item, itemIndex) => (
              <button
                key={item.id}
                type="button"
                className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[12.5px] ${
                  itemIndex === index
                    ? "bg-[var(--accent-weak)] text-[var(--text)]"
                    : "text-[var(--text-soft)] hover:bg-[var(--panel-2)]"
                }`}
                onMouseEnter={() => setIndex(itemIndex)}
                onClick={() => choose(item)}
              >
                <item.icon
                  size={15}
                  className={itemIndex === index ? "text-[var(--accent)]" : "text-[var(--muted)]"}
                />
                <span className="flex-1">{item.label}</span>
                <span className="faint text-[10px] uppercase tracking-[0.1em]">{item.hint}</span>
              </button>
            ))
          )}
        </div>
        <div className="muted flex items-center gap-3 border-t border-[var(--border)] px-4 py-2 text-[10px]">
          <span>
            <span className="kbd">↑</span> <span className="kbd">↓</span> navigate
          </span>
          <span><span className="kbd">↵</span> select</span>
          <span><span className="kbd">esc</span> close</span>
        </div>
      </div>
    </div>
  );
}
