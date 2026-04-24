**ScamScope**
ScamScope (SearchAI) est un MVP de recherche verticale orientee risque. Il combine un crawler, un extracteur de contenu, une API et une UI pour detecter, suivre et investiguer des pages suspectes (phishing, faux supports, usurpation de marque, etc.).

**Objectif**
Donner un point d'entree unique pour explorer des pages et domaines a risque, surveiller des plateformes sociales, piloter un crawler et enrichir le graphe d'URL avec des seeds et des feeds externes.

**Fonctionnalites**
- Recherche de pages avec filtres (mot cle, domaine, risque minimal) et resultats detaillees (titre, snippet, texte, OCR, langue).
- Recherche de domaines avec score de risque agrege et dernier passage.
- Monitoring avance des pages crawl (filtres multi-criteres, tri, pagination, stats globales).
- Monitoring des publications X (Twitter) avec stats par compte, pages detectees, et details.
- Crawler pilotable (start, pause, stop, reset) avec statut temps reel, progression, compteurs et logs.
- Bootstrap de la frontier (injection de seeds) + export JSON des seeds injectes.
- Modes de crawl (all, social_only, non_social_only) et sous-mode social (default, seed_based).
- Gestion des seeds sociaux, mots cles, alias, candidats d'alias, et plateformes autorisees.
- Conformite robots.txt configurable (compliance_first vs non_compliant).
- Stockage securise des secrets (URLhaus, sessions sociales) avec chiffrement.
- OCR images (et video optionnelle) pour capter du texte non visible.
- Coverage metrics (couverture interne, reference feeds, estimation par overlap).
- Alertes reverse-API pour signaler des chutes de rendement sur plateformes.

**Flux De Données**
```mermaid
flowchart LR
  A[Feeds + Seeds] --> B[Frontier URLs]
  B --> C[Crawler]
  C --> D[Pages raw_html + entities + links]
  D --> E[Extractor]
  E --> F[Pages text + snippet + lang + hash]
  F --> G[API]
  G --> H[UI]
  C --> I[Crawl logs + status]
  D --> J[Monitoring + Alerts]
```

**Composants**
- `ui/`: application React/Vite pour recherche, monitoring, crawler control, settings.
- `backend/`: API FastAPI (endpoints, logique admin, seeds, settings, stats, alerts).
- `crawler/`: worker Python qui consomme la frontier, fetch, parse, et remplit la table pages.
- `extractor/`: worker Python qui extrait le texte et met a jour les pages.
- `docker-compose.yml`: orchestre Postgres, Meilisearch, API, crawler, extractor, UI.
- `docs/`: runbook et notes (architecture placeholder).

**Stack Technique**
- UI: React 18, React Router, TypeScript, Vite.
- API: FastAPI, Pydantic v2, SQLAlchemy v2, httpx, cryptography (Fernet).
- Crawler: Python, httpx, BeautifulSoup, lxml, robotexclusionrulesparser, Playwright (optionnel), pytesseract + Pillow (OCR).
- Extractor: trafilatura, readability-lxml, BeautifulSoup, langdetect.
- Data: PostgreSQL 16 (JSONB, index), Meilisearch (service present, integration pas encore branchee).
- Infra locale: Docker Compose.

**Fonctionnement Global**
1. Des seeds (feeds externes, seeds manuels, bootstrap automatique) entrent dans `frontier_urls`.
2. Le crawler prend des URLs NEW par priorite puis par date de decouverte.
3. Il respecte (ou non) robots.txt selon le mode compliance.
4. Il fetch via HTTP ou via navigateur Playwright selon domaine et config.
5. Il extrait liens, metadonnees, JSON-LD, JSON embarque, data plateformes, et OCR.
6. Il enregistre `pages` (raw_html, entities, out_links, ocr_text) et met a jour les logs et le status.
7. L'extractor transforme `raw_html` en texte, snippet, langue, hash et simhash.
8. L'API sert la recherche, le monitoring, les stats et la gestion admin.

**Modes De Crawl**
- `all`: crawl tous les domaines.
- `social_only`: ne garde que les domaines sociaux supportes.
- `non_social_only`: ignore les domaines sociaux.
- `default` (social_submode): exploration classique via seeds generiques.
- `seed_based` (social_submode): exploration guidee par mots cles et alias.

**Seed-Based Social**
- Les seeds sont generes a partir de `seed_keywords` (person, orga, key) et `seed_aliases`.
- Le crawler appelle l'API interne pour recuperer ces seeds et les URLs de recherche.
- Reddit ne genere que des requetes seed-based contenant au moins un `key`, pour limiter les resultats hors sujet.
- Chaque page sociale est analysee: titres, meta, JSON-LD, JSON embarque, texte, OCR.
- Si aucun match n'est detecte, la page n'est pas stockee.
- Les alias candidats sont proposes via fuzzy matching et pousses en base pour validation UI.

**OCR Et Extraction**
- OCR images via Tesseract si `CRAWLER_OCR_ENABLED=true`.
- OCR video optionnelle (frames) si `CRAWLER_OCR_VIDEO_ENABLED=true` et ffmpeg disponible.
- OCR est cache en base (`ocr_cache`) pour eviter les recomputations.

**Modele Donnees**
- `frontier_urls`: queue d'URL a crawler (status, priorite, source, crawl_id).
- `pages`: pages fetch (raw_html, text, ocr_text, entities, risk_score, out_links).
- `domains`: aggregation par domaine (risk_score_domain, pages_count).
- `crawler_state`: statut temps reel, modes, heartbeat.
- `crawler_logs`: log de fetch, erreurs, blocages.
- `crawl_runs`: resume des runs (counts, status).
- `bootstrap_runs`: historique des bootstraps (URLs injectees).
- `social_seeds`, `seed_keywords`, `seed_aliases`: configuration seed-based.
- `secrets`: stockage chiffre des tokens et secrets.
- `social_auth_status`: etat des sessions sociales.

**API Endpoints**
- `GET /api/search/pages`: recherche pages (q, risk_min, lang, pagination).
- `GET /api/search/domains`: recherche domaines (q, risk_min, pagination).
- `GET /api/page?url=...`: details complets d'une page.
- `GET /api/domain/{registrable_domain}`: details d'un domaine.
- `GET /api/monitor/pages`: monitoring pages avec filtres et tri.
- `GET /api/monitor/options`: options de filtres (domains, crawl_ids, status).
- `GET /api/monitor/x-publications`: publications X par compte.
- `GET /api/stats/coverage`: couverture interne, reference, estimation.
- `GET /api/alerts`: alertes reverse-API par plateforme.
- `GET /api/crawl/status`: statut crawler et progression.
- `GET /api/crawl/logs`: logs recents.
- `POST /api/admin/crawl/start|pause|stop|reset`: controle crawler.
- `POST /api/admin/crawl/bootstrap`: demande bootstrap.
- `GET /api/crawl/bootstrap/latest?since=...`: dernier bootstrap.
- `POST /api/admin/crawl/mode`: change mode global.
- `POST /api/admin/crawl/social_submode`: change sous-mode social.
- `POST /api/admin/crawl/seed_platforms`: selection plateformes seed-based.
- `POST /api/admin/crawl/compliance`: mode robots.
- `GET /api/settings/urlhaus` + `POST /api/settings/urlhaus`: cle URLhaus.
- `GET /api/settings/x-auth` + `POST /api/settings/x-auth`: session X.
- `GET /api/settings/social-auth` + `POST /api/settings/social-auth`: sessions sociales.
- `GET /api/settings/social-auth/status`: health tokens (valid/invalid/unknown).
- `POST /api/admin/social-auth/test`: test session (queue une URL probe).
- `GET /api/admin/social-seeds` + CRUD: seeds custom.
- `GET /api/admin/seed-keywords` + CRUD: mots cles.
- `GET /api/admin/seed-aliases` + CRUD: alias.
- `POST /api/feedback`: feedback manuel (label, comment).
- `GET /api/internal/*`: endpoints internes pour crawler (secrets, seeds, seed-based URLs).

**Configuration API**
| Variable | Role | Defaut |
| --- | --- | --- |
| `DATABASE_URL` | URL Postgres | `postgresql+psycopg://scamscope:scamscope@db:5432/scamscope` |
| `MEILI_URL` | URL Meilisearch | `http://meilisearch:7700` |
| `MEILI_MASTER_KEY` | Cle Meili | vide |
| `SETTINGS_MASTER_KEY` | Cle Fernet pour secrets | vide |
| `UI_ORIGINS` | CORS UI | `http://localhost:3000` |
| `ADMIN_API_TOKEN` | token requis pour `/api/admin/*` | vide |
| `INTERNAL_API_TOKEN` | token requis pour `/api/internal/*` | vide |
| `URLHAUS_AUTH_KEY` | cle feed URLhaus | vide |
| `PHISHTANK_API_KEY` | cle PhishTank | vide |
| `PHISHTANK_USER_AGENT` | user agent PhishTank | vide |
| `FEED_USER_AGENT` | user agent feeds | vide |

**Configuration Crawler**
| Variable | Role | Defaut |
| --- | --- | --- |
| `CRAWLER_MODE` | all, social_only, non_social_only | `all` |
| `CRAWLER_COMPLIANCE_MODE` | compliance_first / non_compliant | `compliance_first` |
| `INTERNAL_API_TOKEN` | token service pour appels `/api/internal/*` | vide |
| `CRAWLER_ENABLE_BROWSER` | Playwright on/off | `false` |
| `CRAWLER_BROWSER_DOMAINS` | domains rendus en browser | `x.com,twitter.com,tiktok.com,reddit.com,old.reddit.com` |
| `CRAWLER_BROWSER_EXCLUDE_DOMAINS` | domains exclus | vide |
| `CRAWLER_BROWSER_WAIT_UNTIL` | strategie wait | `networkidle` |
| `CRAWLER_BROWSER_SCROLLS` | nb scrolls | `4` |
| `CRAWLER_BROWSER_SCROLL_PAUSE` | pause scroll | `1.0` |
| `CRAWLER_BROWSER_BLOCK_MEDIA` | bloque images/video | `true` |
| `CRAWLER_BROWSER_FALLBACK_HTTP` | fallback HTTP | `true` |
| `CRAWLER_MAX_BYTES` | taille max HTML | `5000000` |
| `CRAWLER_MAX_LINKS` | liens par page | `250` |
| `CRAWLER_MAX_LINKS_SOCIAL` | liens sociaux | `800` |
| `CRAWLER_MAX_SITEMAP_LINKS` | liens sitemap | `4000` |
| `CRAWLER_CONCURRENCY` | threads | `2` |
| `CRAWLER_PER_HOST_DELAY` | delai par host | `3.0` |
| `CRAWLER_USER_AGENT` | UA | `ScamScopeBot/0.1 (+contact)` |
| `CRAWLER_EXTRACT_EMBEDDED_JSON` | extraire JSON embarque | `true` |
| `CRAWLER_EMPTY_HTML_BYTES` | seuil HTML vide | `200` |
| `CRAWLER_OCR_ENABLED` | OCR image | `true` |
| `CRAWLER_OCR_VIDEO_ENABLED` | OCR video | `false` |
| `CRAWLER_SEED_MAX_QUERIES_PER_PLATFORM` | seed-based URLs par plateforme | `40` |
| `CRAWLER_SEED_INCLUDE_ALIASES` | inclure alias | `false` |
| `CRAWLER_SEED_PLATFORMS` | filtrer plateformes | vide |
| `CRAWLER_AUTO_BOOTSTRAP` | bootstrap auto | `true` |
| `CRAWLER_BOOTSTRAP_URLS` | seeds bootstrap | voir `crawler/config.py` |
| `CRAWLER_BOOTSTRAP_PRIORITY` | priorite bootstrap | `88` |
| `CRAWLER_BOOTSTRAP_INTERVAL` | intervalle bootstrap (s) | `300` |

**Configuration Extractor**
| Variable | Role | Defaut |
| --- | --- | --- |
| `DATABASE_URL` | URL Postgres | idem API |
| `EXTRACTOR_BATCH_SIZE` | batch extraction | `5` |

**Configuration UI**
| Variable | Role | Defaut |
| --- | --- | --- |
| `VITE_API_BASE` | base API (optionnelle) | vide (proxy /api) |
| `VITE_ADMIN_API_TOKEN` | token envoye sur `/api/admin/*` | vide |

**Demarrage Local**
1. Lancer la stack:
```bash
docker compose up --build
```
2. Acces services:
```text
UI: http://localhost:3000
API: http://localhost:8000
Meilisearch: http://localhost:7700
DB (host): localhost:5433
```
3. Health checks:
```bash
curl http://localhost:8000/healthz
curl http://localhost:7700/health
```

4. Migrations (Alembic):
```bash
docker compose exec -T api alembic current
docker compose exec -T api alembic upgrade head
```

**Operations Courantes**
- Redemarrer services: `docker compose restart api crawler extractor`
- Rebuild backend: `docker compose up -d --build api crawler extractor`
- Etat migration DB: `docker compose exec -T api alembic current`
- Appliquer migrations: `docker compose exec -T api alembic upgrade head`
- Verifier DB:
```bash
docker compose exec -T db pg_isready -U scamscope
docker compose exec -T db psql -U scamscope -d scamscope -c "SELECT 1;"
```
- Bootstrap (UI): `http://localhost:3000/crawler` puis bouton "Bootstrap"
- Bootstrap (API): `curl -X POST http://localhost:8000/api/admin/crawl/bootstrap`
- Start crawl (UI): `http://localhost:3000/crawler` puis "Start crawl"

**Service GLM Local (macOS)**
- La config locale du serveur GLM est dans `tmp/glm47flash.launchd.env`.
- A l'installation, le runner et la config sont copies dans `~/Library/Application Support/Scope/glm-service/`.
- Si le modele est encore dans `Downloads`, l'installeur le deplace vers `~/Library/Application Support/Scope/models/` pour eviter les blocages macOS sur les dossiers proteges.
- Installer et demarrer le service persistant: `./scripts/install_glm47flash_launch_agent.sh`
- Installer l'agent de controle local pour l'UI GLM: `./scripts/install_glm47flash_control_agent.sh`
- Verifier l'etat du service: `launchctl print gui/$(id -u)/com.scope.glm47flash`
- Redemarrer le service apres un changement de config: `launchctl kickstart -k gui/$(id -u)/com.scope.glm47flash`
- Consulter les logs: `tail -f ~/Library/Logs/Scope/com.scope.glm47flash.log`
- Supprimer le service: `./scripts/uninstall_glm47flash_launch_agent.sh`
- Supprimer l'agent de controle: `./scripts/uninstall_glm47flash_control_agent.sh`

Les runtimes locaux geres par l'agent utilisent `llama-server` avec des services distincts:
- `GLM-4.7 Flash` sur `127.0.0.1:11435`
- `Qwen3-4B-Instruct-2507` sur `127.0.0.1:11437`
- `Phi-4-mini-instruct` sur `127.0.0.1:11438`

L'agent de controle local expose `http://127.0.0.1:11436` et permet a la page `Settings > LLM` de:
- afficher l'etat de chaque runtime local
- sauver la config locale de chaque service (`model path`, `alias`, `port`, etc.)
- activer ou desactiver chaque service individuellement
- synchroniser un preset LLM avec son runtime local

Les fichiers de config locaux sont stockes dans `~/Library/Application Support/Scope/glm-service/`:
- `glm47flash.launchd.env`
- `qwen3_4b_instruct_2507.launchd.env`
- `phi_4_mini_instruct.launchd.env`

Les GGUF locaux actuellement utilises par defaut sont stockes dans `~/Library/Application Support/Scope/models/`:
- `GLM-4.7-Flash-UD-IQ1_S.gguf`
- `Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf`
- `microsoft_Phi-4-mini-instruct-Q4_K_M.gguf`

Pour que l'API Docker puisse joindre un runtime local, configure le preset correspondant sur `http://host.docker.internal:<port>/v1`.
- Start crawl (API): `curl -X POST http://localhost:8000/api/admin/crawl/start`
- Pause: `curl -X POST http://localhost:8000/api/admin/crawl/pause`
- Stop: `curl -X POST http://localhost:8000/api/admin/crawl/stop`
- Reset (destructif): `curl -X POST http://localhost:8000/api/admin/crawl/reset`

**Ingestion De Feeds**
- URLhaus (cle requise):
```bash
docker compose run --rm api python -m app.feeds.ingest --source urlhaus --limit 50
```
- OpenPhish:
```bash
docker compose run --rm api python -m app.feeds.ingest --source openphish --limit 500
```
- CERT.si:
```bash
docker compose run --rm api python -m app.feeds.ingest --source certsi --certsi-list all --limit 1000
```
- PhishTank (cle requise):
```bash
docker compose run --rm api python -m app.feeds.ingest --source phishtank --limit 50
```
- Social seeds (public):
```bash
docker compose run --rm api python -m app.feeds.ingest --source social --limit 50
```

**Sessions Sociales**
- Generer un storage_state.json X:
```bash
python crawler/scripts/save_x_state.py --output crawler/x_state.json
```
- Generer un storage_state.json Facebook puis l'envoyer automatiquement a l'API locale:
```bash
python crawler/scripts/save_x_state.py --browser firefox --url https://www.facebook.com/accounts/login/ --output crawler/facebook_state.json
```
- Exemples pour les autres plateformes:
```bash
python crawler/scripts/save_x_state.py --browser firefox --platform linkedin --url https://www.linkedin.com/login --output crawler/linkedin_state.json
python crawler/scripts/save_x_state.py --browser firefox --platform instagram --url https://www.instagram.com/accounts/login/ --output crawler/instagram_state.json
python crawler/scripts/save_x_state.py --browser firefox --platform tiktok --url https://www.tiktok.com/login --output crawler/tiktok_state.json
python crawler/scripts/save_x_state.py --browser firefox --platform youtube --url "https://accounts.google.com/ServiceLogin?service=youtube" --output crawler/youtube_state.json
```
- Ajouter la session via UI: `http://localhost:3000/settings`
- Le crawler accepte aussi un chemin direct via `CRAWLER_<PLATFORM>_STORAGE_STATE_PATH` pour `X`, `FACEBOOK`, `LINKEDIN`, `INSTAGRAM`, `TIKTOK` et `YOUTUBE`.
- L'API chiffre les secrets avec `SETTINGS_MASTER_KEY`.

**Notes Importantes**
- La recherche utilise Postgres (tsvector + websearch_to_tsquery). Meilisearch est present mais pas encore branche.
- Le scoring risque vient surtout des feeds (URLhaus=85, OpenPhish/PhishTank/CERT.si=90). Le crawler ne calcule pas de score propre pour l'instant.
- La page `Page Detail` UI est un placeholder, mais l'API expose deja `/api/page`.
- Le doc d'architecture est un placeholder dans `docs/ARCHITECTURE.md`.

**Structure Du Repo**
- `backend/`: API FastAPI, modeles SQL, ingestion feeds.
- `crawler/`: worker de crawl, Playwright, OCR, heuristiques sociales.
- `extractor/`: extraction texte, snippets, langue, hashes.
- `ui/`: front React.
- `docs/`: runbook, notes.
- `docker-compose.yml`: stack locale.
