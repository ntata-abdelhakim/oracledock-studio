import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";

type ToastTone = "success" | "danger" | "warn" | "info";

interface ToastItem {
  id: number;
  message: string;
  tone: ToastTone;
}

interface ToastApi {
  push: (message: string, tone?: ToastTone) => void;
}

const ToastContext = createContext<ToastApi | null>(null);

let counter = 0;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const push = useCallback((message: string, tone: ToastTone = "info") => {
    counter += 1;
    const id = counter;
    setItems((current) => [...current.slice(-3), { id, message, tone }]);
    window.setTimeout(() => {
      setItems((current) => current.filter((item) => item.id !== id));
    }, 5000);
  }, []);

  const value = useMemo(() => ({ push }), [push]);

  return (
    <ToastContext.Provider value={value}>
      {children}
      {createPortal(
        <div className="toast-stack">
          {items.map((item) => (
            <div key={item.id} className="toast" role="status">
              <span
                className={
                  item.tone === "success"
                    ? "text-[var(--success)]"
                    : item.tone === "danger"
                      ? "text-[var(--danger)]"
                      : item.tone === "warn"
                        ? "text-[var(--warn)]"
                        : "text-[var(--teal)]"
                }
              >
                {item.tone === "success" ? (
                  <CheckCircle2 size={17} />
                ) : item.tone === "danger" ? (
                  <XCircle size={17} />
                ) : item.tone === "warn" ? (
                  <AlertTriangle size={17} />
                ) : (
                  <Info size={17} />
                )}
              </span>
              <span className="min-w-0 flex-1 leading-relaxed">{item.message}</span>
            </div>
          ))}
        </div>,
        document.body,
      )}
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const context = useContext(ToastContext);
  if (!context) throw new Error("useToast must be used inside ToastProvider");
  return context;
}
