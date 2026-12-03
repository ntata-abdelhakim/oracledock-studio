import { Archive, Database, Fingerprint, ShieldCheck } from "lucide-react";

type GuaranteeRibbonProps = {
  image: string;
  volume: string;
  dumps: number;
  passed: number;
  total: number;
  loading?: boolean;
};

export function GuaranteeRibbon({
  image,
  volume,
  dumps,
  passed,
  total,
  loading = false,
}: GuaranteeRibbonProps) {
  const steps = [
    {
      key: "image",
      label: "Image pinned",
      value: image || "unknown",
      detail: "Digest-locked Oracle 26ai Free image",
      icon: Fingerprint,
      accent: true,
    },
    {
      key: "volume",
      label: "Volume preserved",
      value: volume || "unknown",
      detail: "Single named volume holds database state",
      icon: Database,
      accent: false,
    },
    {
      key: "dumps",
      label: "Dumps sealed",
      value: loading ? "—" : `${dumps} dumps`,
      detail: "Data Pump exports with SHA-256 checksums",
      icon: Archive,
      accent: false,
    },
    {
      key: "checks",
      label: "Evidence passing",
      value: loading ? "—" : `${passed}/${total} checks`,
      detail: "Live acceptance checks from the backend",
      icon: ShieldCheck,
      accent: false,
    },
  ];

  return (
    <section className="guarantee" aria-label="Platform guarantees">
      <div className="guarantee-caption">
        <span className="eyebrow">Proof chain</span>
        <span className="faint mono text-[9.5px]">container → state → recovery → evidence</span>
      </div>
      <div className="guarantee-grid">
        {steps.map((step, index) => (
          <div className="guarantee-step" key={step.key}>
            <div className="guarantee-head">
              <span className={`guarantee-icon ${step.accent ? "accent" : ""}`}>
                <step.icon size={14} strokeWidth={1.9} />
              </span>
              <span className="guarantee-index mono">0{index + 1}</span>
            </div>
            <div className="guarantee-label">{step.label}</div>
            <div className="guarantee-value mono" title={step.detail}>
              {step.value}
            </div>
            <div className="guarantee-detail" title={step.detail}>
              {step.detail}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}
