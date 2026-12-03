import { Dot } from "./ui";

type SignalStripProps = {
  health?: string;
  connected: boolean;
  service?: string;
  digest?: string;
  version?: string;
};

export function SignalStrip({ health, connected, service, digest, version }: SignalStripProps) {
  const nominal = connected && health === "healthy";
  const state = nominal ? "nominal" : health ? "attention" : "connecting";

  return (
    <div className="signal-strip" role="status" aria-label="Platform signal strip">
      <div className="signal-strip-inner">
        <div className="signal-strip-item">
          <span className="signal-key">state</span>
          <span className="signal-value">
            <Dot tone={nominal ? "success" : health ? "warn" : "neutral"} pulse={nominal} />
            {state}
          </span>
        </div>
        <div className="signal-strip-item hidden sm:flex">
          <span className="signal-key">engine</span>
          <span className="signal-value mono">Oracle 26ai Free</span>
        </div>
        <div className="signal-strip-item hidden lg:flex">
          <span className="signal-key">endpoint</span>
          <span className="signal-value mono truncate" title={service}>
            {service ?? "127.0.0.1:1521/FREEPDB1"}
          </span>
        </div>
        <div className="signal-strip-item hidden xl:flex">
          <span className="signal-key">image</span>
          <span className="signal-value mono truncate" title={digest}>
            {digest ?? "digest pending"}
          </span>
        </div>
        <div className="signal-strip-item signal-strip-last">
          <span className="signal-key">build</span>
          <span className="signal-value mono">{version ?? "1.0.0"}</span>
        </div>
      </div>
    </div>
  );
}
