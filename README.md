# PlanCo

**Your house plan, checked before it goes for approval.**

**[Try it free at planco.onrender.com](https://planco.onrender.com)** · English and മലയാളം · no installation

![A hand sketch becomes a plan, is checked, shown in 3D by day and evening, and made into a sheet to share](.github/media/planco-demo.gif)

PlanCo turns a plot size, or a photo of a hand sketch, into an editable house plan. It checks the plan against the building rules (today Kerala's KPBR and KMBR 2019), shows it in 3D, and prepares the 1:100 drawing set, the estimate and the K-SMART papers for the engineer or licensee who signs and submits them. It works in English and Malayalam, and it is free to run.

> **Drafts, not approvals.** PlanCo prepares drafts for a registered engineer, architect or licensee to check, complete and sign. Rule checks name the clause they come from, but amendments after 2019 and local conditions are not consolidated, so nothing reports a final "Pass". PlanCo does not submit anything to K-SMART or any other portal.

## See it

The same small house all the way through: the sizes from a hand sketch, the plan PlanCo draws from them, its checks, the house in 3D, and the sheet to share.

| A hand sketch | The plan PlanCo draws | Checked as you go |
|---|---|---|
| ![A hand sketch of a 2-bedroom house, 24 by 32 feet](.github/media/sketch.jpg) | ![The plan drawn to scale with walls, doors, windows, sizes and furniture](.github/media/plan.jpg) | ![The checks panel: no problems found](.github/media/checks.jpg) |
| **The house in 3D** | **In the evening** | **A sheet to share** |
| ![The house in 3D from above the road](.github/media/house-3d.jpg) | ![The house at dusk with its lights on](.github/media/evening.jpg) | ![A presentation sheet with figures, a 3D picture, the plan and the four elevations](.github/media/sheet.jpg) |

## What you get

| | |
|---|---|
| **A plan from a sketch or a few sizes** | Type the plot size, photograph a paper sketch, or upload a PDF or DXF. The AI reads the sizes and you check every value before it is used; nothing is added without asking. |
| **Kerala rules, checked** | Setbacks, coverage, FAR, room sizes, stairs, doors and ventilation against KPBR / KMBR 2019, in plain words. A suggested fix changes the plan only when you press Apply, and Undo always works. |
| **The Panchayat drawing set** | Plan, elevation, section, site plan with roof drainage, title block and the Appendix J1 certificate at 1:100, as PDF (A4 to A1), AutoCAD DXF, IFC and a K-SMART file set (ZIP). |
| **The house in 3D** | Walk inside, take the roof off, see it at dusk, and make pictures for the family or the bank. Export GLB for SketchUp or Blender. |
| **Estimate, fees and after the permit** | The construction cost the K-SMART form asks for, permit fees and labour cess, then the plinth and completion steps and the property tax. |
| **Room sizes against real homes** | Each bedroom, bath, kitchen and living area is compared with what is usual in 17,000 real home plans of the same size (the ResPlan dataset). A guide only: nothing in your plan is changed. |
| **Your own AI key, if you want one** | Gemini and Groq have free keys; Anthropic Claude, OpenRouter (OpenAI GPT, Llama and others), NVIDIA and Hugging Face work too. The key is stored encrypted, used only for your own requests, and never shown again. |
| **Tell us what you need** | *Send feedback* (account menu) and *Contact us* (home page) reach the people who make PlanCo, who reply by e-mail. |
| **Vastu, if the family asks** | Where the kitchen, bedrooms, toilets, prayer room, stairs and main door sit against common Vastu guidance (JK Cement's Vastu guide), with a score on every design option. It is optional and never moves a room by itself. |

**Who it is for:** house owners who want to see and check their house before they build; draftsmen and engineers who want a first draft in minutes with a permit-style sheet; contractors and supervisors who need the estimate, the fees and the steps after the permit.

## How it compares

| | A draftsman or designer | A ready-made plan online | A home design app | **PlanCo** |
|---|---|---|---|---|
| What it costs | ₹2.50 to ₹10 a sq ft, more for 3D | ₹1,500 to ₹14,000 a plan | Free to start; exports often paid | **Free** |
| How long it takes | Days to weeks | 1 to 7 days | As long as it takes to learn | **Minutes for a first draft** |
| Made for your plot | Yes | No: a standard plot size | If you draw it | **Yes, from your sizes or sketch** |
| Checked for your setbacks and rules | Depends on the person | No: not made for your plot | No | **Yes, each check names its rule** |
| A Panchayat drawing set | Yes | Sometimes, at extra cost | No | **A draft for your engineer to sign** |

Typical prices from public listings of Indian designers and plan sellers, November 2026; they vary by place and scope. PlanCo does not replace the engineer: it gets the family to a checked draft first.

## Using PlanCo

### Easy mode (default)

Four steps, in English or Malayalam:

1. **Plot.** Type the sizes in feet or metres and tap the road side, or scan a paper sketch, or upload a plan as a photo or PDF. The AI reads it and you check the values before they are used. Add the location on Google Maps.
2. **House.** Choose bedrooms, toilets, floors and extras with + / − buttons, press **Design my house** and pick one of three designs (each shows its area and Vastu score).
3. **Change it by talking or tapping.** For example "make bedroom 1 12 by 12 feet" or "റോഡിന്റെ വീതി 6 മീറ്റർ ആക്കുക". Every change is shown first and applied only when you approve it. The checks and the Vastu card are here.
4. **Download.** The Panchayat drawing (PDF), the AutoCAD file (DXF), the K-SMART / Panchayat file set (ZIP) and the estimate.

Visitors create a free account to start (there is no demo login). **Advanced (CAD) mode** is one click away for engineers. Reading photos and PDFs needs an AI key (see below); without one, type the measurements. DWG files cannot be read directly: export a PDF or DXF from AutoCAD first.

### Advanced (CAD) mode

1. **Measure the site.** Enter the plot as a rectangle, as four measured sides plus a diagonal (taped on site, with the second diagonal as an optional check), or as corner coordinates. You can also just tell the assistant: *"Plot is 40 by 60 feet, road on the south, 6 m road, front setback 3 m, panchayat in Palakkad. Create a 2 bedroom house."*
2. **Describe the house.** Enter rooms, required sizes (these become locked), target area and preferences.
3. **Generate options.** A deterministic layout engine proposes several valid alternatives inside the setbacks. This works on rectangular and irregular plots.
4. **Edit.** Use the CAD editor (drag walls and rooms, place doors and windows, add dimensions and text, undo/redo) or the assistant (*"make the main bedroom 12 by 12 feet"*, *"move the kitchen next to the dining"*). The geometry engine validates every assistant operation before you approve it.
5. **Review.** Check geometry validation, preliminary rule checks with sources, the missing-information list, and the professional-review checklist with the jurisdiction's submission notes.
6. **Export** the permit sheet as PDF / DXF / DWG, then save versions, compare them and reopen the project later.
7. **See and price it:**
   - The **3D preview** (2D / 3D / split view) is built from the same model and updates after every edit.
   - The **Quantities** tab gives preliminary areas, wall lengths, tiling, paint and the door/window schedule, with methods and CSV export.
   - The **Site** tab edits roads, gates, plot size and building position, and imports existing DXF drawings as reference underlays.

Typical chat edits: *"Change the living room to 15 by 12 feet"*, *"Make bedroom two 10 feet wide and 12 feet long"*, *"Add a road along the eastern side, 12 feet wide"*, *"Change the plot length from 50 feet to 60 feet"*, *"Move the building 3 feet away from the southern boundary"*, *"Move the main entrance to the north wall"*, *"Undo the last change"*, *"Restore the previous version"*.

Undo/redo history is stored on the server, so it survives browser refreshes and restarts. The known limitations are listed below.

Privacy and terms are at `#/privacy` and `#/terms` in the app, written to match what the code does: no ads or tracking, passwords stored as salted hashes, pictures sent to an AI service only when you ask it to read them, and deleting a plan removes its history, chat and files.

## Quick start (Windows, macOS, Linux)

Requirements: Python 3.11+ and Node.js 18+.

**Windows, easiest:** double-click `start.bat` in this folder. The first time it installs everything (a few minutes); after that it starts the app and opens http://127.0.0.1:8000. Close its window to stop the app. If the app is already running, it just opens the browser. It uses the plans in `testing/rundata` when that folder exists.

If the server says *"only one usage of each socket address"* or *"address already in use"*, the app is already running (perhaps in another window): open http://127.0.0.1:8000, or close the other window first. In the classic Command Prompt (cmd.exe) type the paths with backslashes, `.venv\Scripts\python`; the forward-slash commands below are for PowerShell, Git Bash, macOS and Linux.

```bash
# backend
cd backend
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt     # macOS/Linux: .venv/bin/python
# frontend (built once, served by the backend)
cd ../frontend
npm install
npm run build
# run
cd ../backend
.venv/Scripts/python -m uvicorn app.main:build --factory --port 8000
```

Open http://127.0.0.1:8000. The automated browser tests start the server with `KBP_SEED_DEMO=1`, which adds a test account (**demo@example.com / demo-password**) with a fictitious sample project; it is off by default and never used in production. For frontend hot reload, run `npm run dev` (port 5173; it proxies `/api` to port 8000).

### Adding an AI key (optional)

The app works without any key: plan generation, editing, checks and all exports are ordinary code, and the assistant understands common requests offline (English plus some Malayalam). A key adds free-form understanding of typed requests and reading photos / PDFs of paper sketches.

**Easiest:** sign in on the computer that runs the server, open **Profile → AI service**, choose the service, paste the key, press **Save key**, then **Test AI connection**. The key is written to `backend/.env` and used immediately (keys can only be changed from that computer).

Or by hand:

1. Open `backend/.env` (a copy of `backend/.env.example`; it is git-ignored, so keys are never committed).
2. Remove the `#` in front of **one** key line and paste the key, e.g. `GEMINI_API_KEY=...`, `GROQ_API_KEY=...`, `NVIDIA_API_KEY=nvapi-...` or `ANTHROPIC_API_KEY=sk-ant-...`.
3. Restart the server. The home page's **AI service** card shows the provider; **Test AI connection** makes one real call and reports success or the error.

**On a shared server** (for example the free Render copy): nobody can change the server's AI settings from the web. Instead each person can save **their own** key in **Profile & settings → Your AI key** (Google Gemini, Groq, NVIDIA or Hugging Face; fixed official addresses only). It is stored encrypted with `KBP_SECRET_KEY`, shown only as its last four characters, and used only for that person's requests.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | SQLite in `$KBP_DATA_DIR/app.db` | Any SQLAlchemy URL; a hosted Postgres string (`postgresql://…`, e.g. Neon's pooled one) works as given |
| `DATABASE_URL_UNPOOLED` | – | Neon's direct connection, used only to create and upgrade the tables |
| `KBP_NO_ENV_FILE` | – | `1` on a public copy: never reads `backend/.env`, never takes AI settings from the web, no API docs |
| `KBP_SECRET_KEY` | a key file next to the database | Encrypts people's own AI keys (Render generates it; on a public copy keys are not kept without it) |
| `KBP_PUBLIC_URL` | the address the request came to | The site's address in e-mailed links |
| `KBP_FILES_IN_DB` | – | `1`: uploaded drawings and site photos are also kept in the database (hosts whose disk is wiped on restart) |
| `KBP_DESIGN_CACHE` | `$KBP_DATA_DIR/design_cache` | Where the gallery designs are kept; the Docker image makes them at build time |
| `KBP_DATA_DIR` | `testing/rundata` when it holds an `app.db`, else `backend/data` | Database and uploaded / exported files |
| `KBP_STORAGE_DIR` | `$KBP_DATA_DIR/artifacts` | Content-addressed export storage |
| `ANTHROPIC_API_KEY` | – | Claude (`claude-opus-5-5`) for the assistant and sketch reading |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `NVIDIA_API_KEY` | – | The same features through these services' OpenAI-compatible APIs |
| `KBP_LLM_API_KEY`, `KBP_LLM_BASE_URL`, `KBP_LLM_MODEL`, `KBP_VISION_MODEL` | – | Any other OpenAI-compatible service, or model overrides |
| `HF_TOKEN` | – | Hugging Face Inference Providers (`Qwen/Qwen3.6-35B-A3B`, text and images) |
| `KBP_AI_FALLBACK` | – | `all` (or e.g. `groq,huggingface`): when the main service is busy, rate-limited or unreachable, try the other services with a key. Off unless set; also a switch in Profile |
| `KBP_AI_PROVIDER` | `auto` | `auto` (first key found), `anthropic`, `gemini`, `groq`, `nvidia`, `openai_compatible` or `offline` |
| `KBP_ANTHROPIC_MODEL` | `claude-opus-5-5` | Model id |
| `KBP_SEED_DEMO` | `0` | Add the test-only demo account (browser tests) |
| `KBP_CORS_ORIGINS` | localhost:5173 | Allowed browser origins |
| `KBP_TOKEN_TTL_HOURS`, `KBP_MAX_MODEL_BYTES`, `KBP_MAX_ROOMS_PER_FLOOR`, `KBP_MAX_FLOORS` | | Session and size limits |

**DWG export** needs the free [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter) installed on the server. Without it, the DWG option is disabled and says why; DXF opens in AutoCAD and other CAD tools.

## Deploying

- **Free, for friends and testers:** Render (the app, from `render.yaml` and the `Dockerfile`) and Neon (the database), no card needed. Live at <https://planco.onrender.com>.
- **Your own server:** one container behind Caddy (automatic HTTPS), data in a volume, nightly backups.

Both are described step by step in [deploy/README.md](deploy/README.md).

## Architecture

```
backend/app
  model/schema.py          canonical, versioned building model (mm, stable ids)
  geometry/
    derive.py              walls, openings, clear areas, stairs, dimension chains, areas (pure; never mutates the model)
    validate.py            overlaps, gaps, disconnected rooms, invalid polygons, opening fit, junction clearance,
                           circulation / reachability, setback line, building inside plot
    operations.py          structured edit operations (shared by the editor and the AI); strict mode rejects
                           changes that add geometry errors, touch locked rooms or squeeze neighbours
    generator.py           seeded layout generation (band slicing + water-fill sizing + hard circulation constraints)
    openings_auto.py       draft door / window placement
    survey.py              plot from measured sides + diagonal; buildable region for irregular plots
  jurisdictions/           state packs (data only): a new state is a new folder of rule data
    packs/in-kl/           Kerala: KPBR 2019 (panchayat) and KMBR 2019 (municipality / corporation) draft rule sets,
                           14 districts, title template, K-SMART notes
    packs/in-tn/           Tamil Nadu skeleton (rules not configured)
  rules/engine.py          pass / fail / needs_info / requires_review / not_implemented, with source and verification
  rules/completeness.py    missing and conflicting information (authoritative; the LLM only rephrases it)
  ai/                      provider abstraction: Claude structured outputs, or the offline parser; compile + strict preview
  export/                  PDF (reportlab) and DXF/DWG (ezdxf) permit sheets; DXF is re-opened and audited on export
  review.py                professional review checklist
  storage/db.py            SQLAlchemy models: users, tokens, projects, versions, artifacts, audit log, chat
  main.py                  FastAPI app (token auth, project-level authorisation, optimistic concurrency)
frontend/src               React + TypeScript + Vite; SVG CAD editor; three-panel workspace
```

Key design decisions:
- **Walls are derived, never stored.** Room centreline polygons are the source of truth, and walls are computed from shared edges (exterior / interior / open). Duplicate or overlapping walls cannot exist, and walls always follow edits.
- **The LLM proposes, the engine decides.** Every AI operation is compiled to a typed operation and previewed in strict mode. The user approves validated operations; rejected ones show the engine's reason.
- **Nothing is invented.** Missing setbacks become recorded assumptions, locked sizes that can't be met are reported as conflicts, and infeasible programmes are refused with the reason.

## Exports

| Format | Contents |
|---|---|
| PDF | A3 permit sheet laid out like a Kerala permit drawing: front elevation and Section A-A on top, ground floor plan 1:100 and site plan 1:200 below, title, applicant, joinery, area details, notes and signature boxes; one sheet per upper floor; a review report that is not part of the submission drawing |
| DXF | AutoCAD 2000 format by default (opens in AutoCAD 2000, 2007 and later; 2004–2018 selectable). Model space in metres (`$INSUNITS=6`) or millimetres; layered (A-WALL, A-DOOR, A-GLAZ, A-DIMS, A-ELEV, A-SECT, L-PLOT, L-SITE, …); real DIMENSION entities; paper-space "A3 PERMIT SHEET" with four viewports plus one layout per floor |
| DWG | Only when the ODA File Converter is installed on the server (its free licence is for non-commercial use). Otherwise open the DXF in AutoCAD and use Save As → DWG |
| Paper | A3 (default; the usual size), A4 (each drawing on its own page so it stays readable at 1:100 / 1:200), A2, A1. The scale note on the sheet always states the scales actually used |
| IFC | IFC4 open-BIM model (walls, doors and windows cut into walls, slabs, rooms with areas, stairs, roof, stair cabin, overhead tank) made with IfcOpenShell, re-opened and schema-checked on every export. Opens in Bonsai / BlenderBIM, That Open, Revit (Link IFC / Open IFC, not tested here), Pascal (IFC converter). |
| GLB | The 3D view as shown (house, furniture, car, site), from the 3D toolbar. Opens in SketchUp (File > Import), Blender and Windows 3D Viewer |
| ZIP | K-SMART / Panchayat file set: drawings PDF, DXF, quantities CSV, application details and a checklist of what the engineer and owner still provide |

## 3D view

Views: exterior, walk inside, roof off, top, axonometric, front facade; styles: realistic, concept diagram (rooms coloured by use), exploded floors. Furniture, car, water tank and pipes, lights and fans can be switched off; evening lighting and colour schemes are available. Furniture models: Kenney Furniture Kit (CC0, `frontend/public/models/LICENSE.txt`), placed automatically per room; the car is drawn in code.

## Site works

Computed from the model and shared by the plan, 3D view, PDF, DXF and IFC: the car porch floor just above the ground (not on the plinth) with a drive and gate to the road, or a walkway and gate to the sit-out; trees (coconut, mango, frangipani) only where there is room; the well, septic tank and pits kept out of the way in; on flat roofs a stair cabin with a door onto the terrace and the overhead tank beside it with working space; rainwater down pipes at the back or by the rainwater pit. Checks warn about cramped or blocked parking, steep drives (road level), no roof access, and anything placed in front of the gate.

## Tests

```bash
cd backend && .venv/Scripts/python -m pytest          # geometry, operations, generator, survey, exports, rules, AI, API
cd frontend && npm test                               # units, view transforms, hit testing, undo/redo
cd frontend && npx playwright install chromium && npm run e2e   # full UI workflows (starts the backend if needed)
cd backend && .venv/Scripts/python scripts/phase12_regression.py   # real server processes: edits, restart, export integrity, AI failure, DXF import
cd backend && .venv/Scripts/python scripts/kerala_briefs.py   # typical Kerala briefs (2-4 BHK, 3.5-10 cents) through a running server
cd backend && .venv/Scripts/python scripts/accuracy_kerala_plan.py   # room sizes of a published Kerala plan reproduced and measured
cd backend && .venv/Scripts/python scripts/kerala_case_matrix.py      # 13 realistic Kerala cases: generate, check, export, re-open (writes its report to docs/reports/, a local folder)
```

## Known limitations

- Key KPBR 2019 values (yards, coverage, FAR, parking bay, bathroom size, well / septic distances) were compared with the official gazette text; amendments after 2019 and local conditions are not consolidated, so nothing reports PASS. KMBR values are still unverified drafts.
- The front elevation and Section A-A are drawn from the model with assumed heights (plinth 450, storey 3000, slab 150, parapet 900 mm); the sheet notes say so. A well, septic tank, soak pit and rainwater pit can be placed automatically on the site plan with a draft (unverified) 7.5 m well-to-septic check; sizes are drafting defaults, not a sanitary design. The site plan draws the drainage, rainwater-pipe and electric-line routes and the well, septic tank, soak pit, waste pit and rainwater pit (routes for the engineer to confirm, not a plumbing design). Structural drawings and sized details (footing, septic tank, percolation pit) are not generated. The checklist says so.
- K-SMART file-format, layer and attachment requirements have not been verified, and the tool does not submit to portals.
- Layout generation handles single-family homes of one or two storeys inside the largest rectangle that fits within the setbacks. Two-storey layouts share one footprint with the staircase in the same place; if a brief does not fit on one floor, two-storey options (and, where possible, one-floor options with smaller rooms) are offered. A third floor is not generated (add it with "add floor"). Very small plots may not fit with the assumed setbacks; entering the actual setbacks is then required.
- Walls are derived from rooms: free-standing walls and per-wall thickness overrides are not supported. Wall thicknesses are global settings.
- Generated room sizes, door and window sizes are drafting defaults and must be reviewed.
- Imported DXF drawings stay unchanged as reference underlays. "Make editable rooms" turns enclosed spaces between wall lines into rooms (no AI; measured F1 0.75 on a real plan): open-plan spaces merge, closets narrower than about 1 m are lost, and doors and windows are not read (draft ones are placed). Imported-file edits are limited to text, layers and translation, applied to a copy.
- Plots can be rectangles, or any shape from measured sides plus diagonals from corner A. Kerala local bodies (941 Grama Panchayats, 87 Municipalities, 6 Corporations) are listed for the sheet title; names come from public lists, so confirm the spelling on the land tax receipt.
- Lifelike pictures need a Google Gemini key (the server's, or the person's own); without one the app's own 3D pictures are used.
- On Render's free plan the app sleeps after 15 minutes without visitors (the next visit waits about a minute) and its disk is wiped on restart: plans and uploads live in the database (`KBP_FILES_IN_DB=1`), exports are made again on request.
- Jobs run synchronously (generation takes about 2–5 s); there is no background job queue yet.

## Credits and licences

- **PlanCo's code, drawings and pictures:** Copyright (C) 2026 Jishnu M. Licensed under the [GNU Affero General Public License v3.0](LICENSE): you may use, change and share PlanCo, and if you run a changed copy for other people (for example as a website), you must offer them its source code under the same licence. The third-party items below keep their own licences.
- **3D furniture:** Kenney Furniture Kit (CC0). **Textures:** Poly Haven (CC0). The car is drawn in code. **Photos on the home page:** Unsplash (Unsplash License), credited in `frontend/public/home/credits.json`. **Fonts:** Inter, Noto Sans Malayalam and JetBrains Mono (SIL Open Font License 1.1).
- **Room-size guide:** typical sizes learned from ResPlan, *A Large-Scale Vector-Graph Dataset of 17,000 Residential Floor Plans* (Abouagour and Garyfallidis, 2025), [github.com/m-agour/ResPlan](https://github.com/m-agour/ResPlan), data under CC BY 4.0. Only the fitted numbers are used; no plans from the dataset are included.
- **Libraries:** MIT, BSD and Apache licensed, plus IfcOpenShell and psycopg (LGPL-3.0), used unmodified as libraries.
- **Building rules:** rule values are quoted from the Kerala Panchayat and Municipality Building Rules with their clause numbers. Vastu guidance is summarised in PlanCo's own words from common guidance, as in JK Cement's Vastu guide, which the app names as its source.
- **Sample sketch:** drawn by PlanCo's own test script, not taken from a real house.
