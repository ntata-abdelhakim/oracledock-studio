# OracleDock Studio — Presentation Script

**8-minute jury presentation · 10 slides + 2 appendix slides**
**Deck:** `docs/JURY_PRESENTATION.pptx` · **Report:** `docs/JURY_REPORT.pdf`
**Version:** 17 December 2026

> **How to use this file**
> - Read the **SAY** lines aloud — they are written to be spoken, not read.
> - Lines in `[brackets]` are **stage directions** (click, pause, breathe) — do not say them.
> - The whole script is about **760 spoken words**. At a calm pace (100–110 words per minute) with pauses, that is **7:30–8:00**.
> - The same script is also in the **speaker notes of every slide** in PowerPoint (View → Notes Page).
> - If you only remember five words: **Monday. Five jobs. Safety. Proof. Thank you.**

---

## 1. The story in one breath

> A class starts in five minutes. The operator has three questions — **Is it ready? Is it safe? Can I prove it?** — and today those answers live in different tools. OracleDock Studio answers all three in one authenticated, local-only console: it operates the container, observes the database, explores data safely, protects it with verified backups, and proves every action with a signed audit trail.

**The one-sentence version to memorise:**
*“One place to operate a real Oracle 26ai database — with safety enforced in code and evidence you can show.”*

---

## 2. Before you start (T-15 minutes)

| Check | What good looks like |
|---|---|
| Docker Desktop | Running; `oracledock-oracle` is **healthy** |
| Console | Open `http://127.0.0.1:8090`, signed in as the administrator |
| Overview | Shows **6/6 acceptance**, “healthy”, “DB connected” |
| SQL Workbench | Sample query already run once — results visible |
| Backups | 7 dumps, all “verified” |
| Audit | “chain valid” and “signatures valid” |
| Screen | Light theme, 1920×1080, browser zoom 90% |
| Distractions | Notifications off, bookmarks bar hidden, one tab per screen |
| Recording | OBS or Clipchamp ready, 1080p, microphone tested |

**Pre-flight commands (only if the console is down):**

```powershell
.\scripts\start.ps1      # Oracle container
.\scripts\studio.ps1     # console on 127.0.0.1:8090
.\scripts\doctor.ps1     # expect: 13 PASS · 0 WARN · 0 FAIL
```

**Never do on camera:** run `RESTORE`, run `PRUNE`, enable the backup schedule, open a terminal during the live demo, or debug a login failure in front of the jury.

---

## 3. The script — slide by slide

### 0:00 – 0:30 · Slide 1 — Title
*“One console. From container to proof.”*

**SHOW:** Title slide. Stand still. Look at the jury, not the screen.

**SAY:**
> Good morning. My project is **OracleDock Studio** — a local operations console for **Oracle 26ai Free**.
> In the next eight minutes, I will not walk you through a list of features. I will show you **one ordinary morning** in the life of a database operator, and how this console turns a risky manual routine into a **safe, observable and provable** workflow.

**CUE:** `[Click to slide 2]`

**Memory hook:** *Morning · console · guarantees.*

---

### 0:30 – 1:20 · Slide 2 — The situation
*“A Monday morning problem.”*

**SHOW:** Slide 2. Point to the clock pill “08:55 → 09:00”.

**SAY:**
> Imagine it is **08:55**. A class starts in five minutes, and the Oracle demo database must be ready.
> The operator has three questions: **Is it ready? Is it safe? Can I prove what happened?**
> Today, those answers live in different places — Docker Desktop, a terminal, SQL*Plus, a backup folder, maybe a notebook. One wrong command can stop the database, overwrite a schema, or delete the only good backup.
> **The database is powerful. The operations around it are fragile.**

**CUE:** `[Pause one second after “fragile”. Click to slide 3.]`

**Memory hook:** *Ready · Safe · Prove.*

---

### 1:20 – 2:10 · Slide 3 — The idea
*“One console. Five jobs.”*

**SHOW:** Slide 3. Gesture across the five rows, then at the screenshot.

**SAY:**
> OracleDock Studio puts those answers in one place. It is a local web console with **five jobs**.
> **Operate** the container. **Observe** the database. **Explore** schema and data. **Protect** with verified backups. And **prove** every action with a signed audit trail.
> Everything runs on one laptop: the browser, the console, Docker and Oracle. No cloud dependency, no telemetry.
> The screenshot on the right is the **real console**, not a mock-up.

**CUE:** `[Click to slide 4]`

**Memory hook:** *Operate · Observe · Explore · Protect · Prove.*

---

### 2:10 – 2:55 · Slide 4 — Architecture
*“Local by design.”*

**SHOW:** Slide 4. Move left to right along the diagram: Browser → FastAPI → Oracle.

**SAY:**
> Architecturally, it is deliberately simple.
> A **React** single-page app talks to a **FastAPI** backend on localhost. The backend owns authentication, jobs, SQL execution, monitoring and the audit chain.
> It talks to Docker and to **Oracle 26ai Free**, which stores its data in a named Docker volume.
> State that is not in Oracle — jobs, schedules, sessions, audit events — lives in **SQLite**. Backups are **Data Pump** dumps in a mounted folder, each with a **SHA-256** sidecar.
> The whole system is **loopback-only**: nothing leaves the laptop.

**CUE:** `[Click to slide 5]`

**Memory hook:** *React → FastAPI → Oracle · SQLite + dumps · loopback.*

---

### 2:55 – 3:50 · Slide 5 — Safety model
*“Safety is enforced, not promised.”*

**SHOW:** Slide 5. Point to each of the four cards as you name it.

**SAY:**
> Safety is the part I am most proud of, because it is **enforced in code**, not only promised in a document.
> **Monitoring is read-only**: it can never start, stop or delete anything.
> The **SQL workbench accepts only SELECT**, and every statement also runs inside a read-only Oracle transaction.
> Lifecycle and restore actions require a **typed confirmation token**, validated on the server.
> **Retention** only considers dumps with a verified checksum, and it never deletes the newest verified dump.
> Secrets stay in the environment file and are **never sent to the browser**.

**CUE:** `[Click to slide 6]`

**Memory hook:** *Read-only · SELECT-only · typed tokens · verified retention.*

---

### 3:50 – 4:40 · Slide 6 — Overview
*“One screen answers the first question.”*

**SHOW:** Slide 6. Let the jury look at the screenshot for a second; point to the green pills and the 6/6 line.

**SAY:**
> Back to 08:55. I open the console and sign in.
> The overview answers the first question immediately. The container is **healthy**. The database is **connected and read-write**. The endpoint is local. The image is **pinned by digest**. The volume is **preserved**. And the acceptance panel reports **six out of six checks**.
> In one screen, the operator knows the platform is ready — without opening a terminal.

**CUE:** `[Click to slide 7]`

**Memory hook:** *Healthy · connected · 6/6.*

---

### 4:40 – 5:25 · Slide 7 — SQL workbench
*“Ask a real question. Safely.”*

**SHOW:** Slide 7. Point to “5 rows” and “SELECT” on the left.

**SAY:**
> At 09:05, a student asks whether the data is correct.
> I open the SQL workbench and run a join across departments and employees. The console shows **five rows in 233 milliseconds**.
> More importantly, the workbench is **SELECT-only by design**: a **DELETE is rejected before it reaches Oracle**. The query also runs in a **read-only transaction**, so the database is protected even if a guard were bypassed.

**CUE:** `[Click to slide 8]`

**Memory hook:** *5 rows · 233 ms · DELETE rejected.*

---

### 5:25 – 6:30 · Slide 8 — Proof: backups + audit
*“Proof, not promises.”*

**SHOW:** Slide 8. Left side first (dumps), then right side (audit chain), then the bottom sentence.

**SAY:**
> At 17:00, the class is over. The operator took a backup before the session.
> The backups page shows **seven dumps**, all with a **verified SHA-256 checksum**. Restore is **non-destructive**: it imports into a separate verification schema and never touches the live demo schema.
> And every action — sign-in, query, backup, restore, even monitoring alerts — is written to the **audit trail**.
> Here the **chain is valid**, the **signatures are valid**, and more than **280 events** have been recomputed and checked.
> This is the difference between saying *“it worked”* and being able to **prove it**.

**CUE:** `[Click to slide 9]`

**Memory hook:** *7 dumps · 280+ signed events · restore separate.*

---

### 6:30 – 7:20 · Slide 9 — Evidence
*“Measured on the live environment.”*

**SHOW:** Slide 9. Do not read every card — sweep your hand across them and say only the key numbers.

**SAY:**
> So what is the evidence?
> **Six of six** acceptance checks pass against the live environment. **149 backend tests** and **30 browser checks** pass. **Seven verified dumps** are present. Monitoring reports **zero open alerts** and a tablespace peak of **0.2 percent**. And the audit chain has verified more than **280 events**.
> These are measurements from the running system, **not mock data**.
> And where a claim has a limit — local signing is **tamper-evident**, not remote attestation — the console says so.

**CUE:** `[Click to slide 10. Stop. Breathe.]`

**Memory hook:** *6/6 · 149 · 30 · 7 · 0 · 280+.*

---

### 7:20 – 8:00 · Slide 10 — Conclusion
*“A small console with strong guarantees.”*

**SHOW:** Slide 10. Step away from the keyboard. Speak to the jury.

**SAY:**
> To conclude: OracleDock Studio is **one place to operate** a real Oracle 26ai database; **safety enforced in code**; and **evidence you can show**.
> **A small console with strong guarantees.**
> Thank you. I am happy to take your questions.

**CUE:** `[Stay on slide 10 for the Q&A. Appendix slides 11–12 are only if asked.]`

**Memory hook:** *Operate · Trust · Prove → thank you.*

---

## 4. Timing checkpoints (keep an eye on the clock)

| Time | You should be on | If you are late… |
|---|---|---|
| **2:10** | Slide 4 (Architecture) | Cut the SQLite/backup detail; say “state and backups stay local” and move on. |
| **4:40** | Slide 7 (Workbench) | Drop the “233 ms” detail; say “five rows, SELECT-only” and click. |
| **6:30** | Slide 9 (Evidence) | Read only three numbers: 6/6, 149 tests, 0 alerts. Then conclude. |
| **7:20** | Slide 10 (Conclusion) | Stop adding detail. Deliver the closing lines slowly. |

**If you only have 6 minutes:** slides **1 → 2 → 3 → 5 → 6 → 8 → 10**.
Skip slide 4 (fold “local-first” into slide 3), skip the live-query story on slide 7, and read only two evidence cards on slide 9.

**If you have 10 minutes:** add the **6-minute-warm-up** moment on slide 6 (one backup taken live), and show **Observability** briefly after slide 7 (“0 alerts, 0.2% tablespace”). Never restore or PRUNE.

---

## 5. Appendix slides (only if asked)

- **Slide 11 — Under the hood:** React 19 + TypeScript + Vite + Tailwind; Python 3.11 + FastAPI + python-oracledb; Oracle 26ai Free; SQLite; Data Pump + SHA-256; pytest + Playwright. Boundaries: loopback-only, every data route needs a session, hashed session token, local tamper-evident audit.
- **Slide 12 — Honest limits & next steps:** single admin by design; local signing; in-process throttling; monitoring depends on the bootstrap observability user; baseline CSRF (JSON + SameSite). Next: roles, external audit shipping, HTTPS, scheduled retention after review, alert notifications.

---

## 6. Q&A cheat sheet

| Question | Short answer (15 seconds) |
|---|---|
| Why not Enterprise Manager or a cloud console? | Broader tools are heavier; this is deliberately narrow, local-first and built for one operator in a teaching workflow — no cloud dependency. |
| Is the audit trail tamper-proof? | No — **tamper-evident**. Edits, deletions and reordering break the chain; truncation is detectable by comparing the chain head with an external copy. The UI says this. |
| What happens if someone runs DELETE? | The parser guard rejects it before Oracle, and the statement runs in a read-only transaction. Tested in backend and browser. |
| Can a restore overwrite the live schema? | No — restore imports into `ORACLEDOCK_DEMO_RESTORE`, requires a typed RESTORE token validated server-side, and never touches the live schema or volume. |
| What if the newest backup is corrupt? | It is not a retention candidate. Only checksum-verified dumps are considered, and the newest verified dump is always kept. |
| Is the login strong enough? | scrypt hash, constant-time comparison, random token stored only as SHA-256, HttpOnly cookie, 8 attempts / 300 s throttling, fail-closed 503. Single admin is a scope choice; HTTPS is a next step. |
| What did you build yourself? | The console, API, safety guards, audit chain, monitoring queries, tests and scripts — on standard libraries and the official Oracle image. |
| What would you do with more time? | Roles, external audit shipping, HTTPS, scheduled retention after an evidence review, and alert notifications. |
| Why is Docker/Oracle not running? | It is not part of the demo right now; the console shows the real degraded state honestly. The screenshots were captured from the same running environment earlier. |

**If you don’t know an answer:**
> “That’s a fair question. The short answer is … — and I’d be glad to show you the detail in the report after the presentation.”
Never improvise a security claim. Never say “it’s fully secure” or “it can’t be hacked.” Say what is **enforced** and what is **documented as a limit**.

---

## 7. Emergency lines (memorise these three)

1. **Docker or Oracle is down:**
   > “The live environment is restarting. The screens in this deck were captured from the same running system this morning — let me show you the same workflow.”
   `[Go to slides 6–8 and present the screenshots as planned. Do not open a terminal.]`

2. **The console shows degraded / reconnecting:**
   > “The console is showing the real state honestly — it never fabricates health. That is part of the design: explainable safety.”

3. **You lose your place:**
   > Pause. Look at the slide title. Say: “The question here is simple — is it ready, safe, or provable?” Then continue with the matching script section.

---

## 8. Rehearsal plan (about 45 minutes total)

- **Pass 1 — read aloud (5 min):** read the SAY lines only, with a timer. No slides. Mark words you stumble on.
- **Pass 2 — slides + clicks (15 min):** rehearse with the PPTX open. Click exactly where the CUE says. Check the time at each checkpoint.
- **Pass 3 — dress rehearsal (15 min):** record yourself once. Watch it muted (posture, pointing), then listen once without video (pace, fillers: “euh”, “voilà”, “actually”).
- **Day of — 60-second pre-flight (1 min):** Docker healthy → console open → Overview 6/6 → Workbench query once → Backups 7 verified → Audit chain valid → back to slide 1.

**Pace rule:** if you feel yourself speeding up, stop and say the memory hook slowly. A two-second pause makes you look prepared, not lost.

---

## 9. Final checklist

- [ ] Deck open in PowerPoint; presenter notes visible on your screen
- [ ] Report PDF open in a second tab (`docs/JURY_REPORT.pdf`)
- [ ] Console open and signed in (`http://127.0.0.1:8090`)
- [ ] Docker container healthy; 7 verified dumps; audit chain valid
- [ ] Phone on silent; notifications off; bookmarks hidden
- [ ] Timer visible (phone face-up or OBS timer)
- [ ] You can say the closing line without reading: **“A small console with strong guarantees.”**
