# MandiVoice — Structure Steering

## Layout
```
docker-compose.yml  .env.example  models.lock.json  README.md  LICENSE  NOTICE  THIRD_PARTY_NOTICES.md
backend/   pyproject.toml uv.lock Dockerfile
  app/
    main.py config.py
    api/        routers only (parse → call service → serialize)
    domain/     pure logic, no I/O (units, money, terms hash, state machines, matching, market math)
    services/   use cases (auth, market, listings, offers, trades, approvals, history)
    tools/      Pydantic contracts, registry, adapters over services
    agent/      state, planner, validator, stateguard, evaluator, composer, graph
    voice/      asr, tts, speechtext, audio_decode
    models/     manager (download, verify, readiness)
    providers/  market/*, llm/*
    db/         connection, migrations/*.sql, repositories
    resources/  languages.yaml, language_status.json, lexicon/, i18n/
  tests/        all fixtures live here and only here
frontend/       Vite + React + TS + Tailwind (src/components, src/screens, src/i18n, src/lib)
data/snapshots/ dated Agmarknet snapshot + manifest.json
scripts/        build_snapshot.py, loc_count.py, eval_language.py, smoke.sh
docs/           PRD FRD SRD TRD ARCHITECTURE DECISIONS MODEL_EVALUATION TEST_PLAN HACKATHON_COMPLIANCE reviews/
.kiro/          specs/voice-to-deal/*, steering/*
```

## Dependency direction
`api → services → domain`; `tools → services`; `agent → tools`; `domain` imports nothing from the other packages; providers are injected through interfaces declared in `services`. An import-lint test enforces this. Nothing under `app/` may import from `tests/` or from fixture/fake-data libraries.

## Naming
- Python: `snake_case` modules and functions, `PascalCase` classes, Pydantic models suffixed `In`/`Out` for tool contracts.
- Tools: lower snake case exactly as in `design.md` §7.2.
- Ids: UUID4 strings. Money: `*_paise`, `price_paise_per_kg`. Quantity: `*_g`.
- Requirement ids `R-AREA-NN`, tasks `TASK-x.y`, tests `TC-AREA-NN`. Reference them in docstrings, test names and commit messages (`TASK-1.9: …`).
- SQL migrations: `NNNN_description.sql`, forward only.
- React: one component per file, `PascalCase.tsx`; screens in `src/screens`; no global state library.

## Where things go
- New business rule → `domain/` first, with tests, then service, then tool adapter, then route.
- New message → `resources/i18n/<lang>.yaml` template id, plus the template id list in `design.md` §9.4.
- New language → `languages.yaml`, lexicon, i18n catalog, evaluation set; status stays `experimental` until evaluated.
- New tool → contract in `tools/contracts/`, entry in `design.md` §7, test cases in `docs/TEST_PLAN.md`.
