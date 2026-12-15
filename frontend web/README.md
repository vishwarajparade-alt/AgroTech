# AgroTech AI — Frontend

A complete, premium AI-powered farming decision platform — the frontend for a final-year
project. Built with **React + Vite + Tailwind CSS + React Router + Framer Motion + Recharts
+ Axios + React Hook Form**, designed like a modern AI SaaS product (ChatGPT / Perplexity /
Linear) rather than a static agriculture website.

Tagline: **"From Soil to Sale — Intelligence for Every Farming Decision."**

## Getting started

```bash
npm install
npm run dev       # http://localhost:5173
npm run build      # production build -> dist/
npm run preview    # preview the production build
```

## Core concept: the AgroTech AI Decision Engine

The product's central innovation is visualized in two places:

- `src/components/landing/LandingDecisionEngine.jsx` — a teaser on the landing page (`#decision-engine`)
- `src/components/dashboard/DecisionEngine.jsx` — the full interactive view at `/decision-engine`

Both show how six input signals (weather, soil/water, crop, budget, market, disease risk)
are fused into seven outputs (crop success score, risk index, budget plan, seasonal plan,
harvest plan, market timing, personalized recommendation).

## The AI Chat workspace

`/ai-chat` (`src/components/dashboard/ChatPanel.jsx`) is a ChatGPT-style interface with:
- User/assistant message bubbles, a typing indicator, and quick-prompt chips
- Rich card responses (weather, crop, disease report, market table, score) rendered inline —
  see `src/components/dashboard/ChatCards.jsx`
- An input bar with attach / camera / voice / location / crop-context buttons
- `src/services/chatService.js` does simple intent matching on mock data today; replace the
  body of `sendMessage()` with a real `apiClient.post('/chat', ...)` call once FastAPI is live.

## Routing

All routes render real, non-stub pages.

```
/                       Landing page
/login /register /forgot-password    Auth flow (React Hook Form)

/dashboard              AI workspace home (module grid + quick stats)
/ai-chat                ChatGPT-style AI assistant
/decision-engine         Full Decision Engine visualization
/crop-recommendation     Input form -> AI recommendation cards
/disease-detection       Upload/drag-drop -> diagnosis, medicine, YouTube guidance
/weather                 Forecast chart + AI farming advisory
/soil-analysis            NPK / pH / moisture indicators + AI recommendation
/budget                  Expense breakdown + revenue/profit charts
/crop-success             Large circular score + explainable breakdown
/risk-index               Risk gauge + breakdown + mitigation tips
/seasonal-planner         Visual season timeline
/cultivation-guide        Tabbed stage-by-stage crop guide
/harvest-planner          Readiness, labor, storage, transport, buyer planning
/market-analysis          Multi-mandi price charts (Recharts)
/market-timing            Predicted price timeline + selling window
/best-buyer                Ranked, verified buyer cards
/government-schemes       Filterable scheme cards
/history                  Season history table + trend charts
/reports                  Report list (view / PDF / Excel / print — demo actions)
/profile                  Farmer profile (view + edit)
/settings                 Notifications, units, devices, account

/admin                   Admin overview (separate layout/sidebar)
/admin/farmers /admin/crops /admin/diseases /admin/market /admin/schemes
```

Every dashboard route shares one layout (`src/components/dashboard/DashboardLayout.jsx`):
left sidebar, top bar (search, language selector, notifications, profile), optional right
context panel (weather / crop success / tip of the day), a floating AI-assistant button, and
a mobile bottom nav (Home / AI / Scan / Market / Profile).

## Service layer (`src/services/`)

UI components never read mock data directly — they call a service function that returns a
Promise, matching the shape a real Axios call will have:

```
api.js              Centralized Axios client (baseURL, auth header interceptor)
cropService.js       Soil analysis, crop recommendation, success score, risk index
weatherService.js    Current conditions, 7-day forecast, farming advisory
diseaseService.js    Leaf image analysis, medicine recommendation
marketService.js     Price trend, nearby markets, market timing, best buyers
chatService.js       AI chat intent matching
schemeService.js     Government scheme list
budgetService.js     Budget breakdown + savings tips
farmerService.js     Profile, farm history, reports
adminService.js       Admin overview + farmers/crops/diseases/market/schemes tables
```

To connect the real FastAPI backend: set `VITE_API_BASE_URL` (defaults to
`http://127.0.0.1:8000`) and replace each service function's body with an `apiClient` call —
the function signatures and return shapes are already what the UI expects.

## Reusable components (`src/components/shared/`)

`GlassCard`, `StatsCard`, `ModuleCard`, `MetricBar`, `ProgressRing`, `RiskGauge`, `Reveal`,
`Counter`, `SectionHeader`, `Toast` (provider + `useToast`), `Modal`, `Loader`
(`PageLoader`, `SkeletonCard`, `SkeletonRow`), `EmptyState`, `ErrorState`.

## Design tokens

Defined once in `src/index.css` under Tailwind v4's `@theme`:

| Token     | Value     | Usage                        |
|-----------|-----------|-------------------------------|
| `emerald` | `#10B981` | Primary                       |
| `forest`  | `#14532D` | Primary (dark)                |
| `lime`    | `#84CC16` | Secondary                     |
| `earth`   | `#92600E` | Accent — earth brown          |
| `olive`   | `#6E7B3A` | Accent — olive green          |
| `wheat`   | `#D9A441` | Accent — golden wheat         |
| `sky`     | `#38BDF8` | Accent — soft sky blue        |
| `beige` / `soil` / `mistgreen` / `cream` | warm background gradients (no plain white) |

## Notes

- Demo/simulated AI results (disease detection, market timing) are explicitly labeled as such
  in the UI, per the brief.
- Auth is a lightweight `AuthContext` (`src/context/AuthContext.jsx`) storing a demo token in
  `localStorage` — swap `login`/`register`/`logout` for real Axios calls to `/auth/*`.
- Fully responsive: sidebar becomes a mobile drawer, tables scroll horizontally, and a mobile
  bottom nav appears under `lg`.
