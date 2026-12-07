# Secrets and environment

The pipeline runs unauthenticated by default but is much faster — and discovers
more — when given API tokens.

## Pipeline (CI / local)

| Variable             | Where used                       | Required? | Notes |
|----------------------|----------------------------------|-----------|-------|
| `GITHUB_TOKEN`       | `pipeline.crawlers.github`       | no        | GitHub provides this automatically in Actions; locally use a fine-grained PAT with `public_repo: read`. |
| `HF_TOKEN`           | `pipeline.crawlers.huggingface`  | no        | Optional — increases rate limits on the public model API. |
| `GH_PAT`             | `pipeline.crawlers.github`, `pipeline.budget` | no | Personal access token used by the nightly, weekly, recipes and submission workflows. Raises the GitHub call budget (about 30k vs 12k). If GitHub rejects it with a 401, the run falls back to `GITHUB_TOKEN`; renew the secret. |
| `ONEXUS_APP_ID` (variable), `ONEXUS_APP_PRIVATE_KEY` (secret) | the four workflows above | no | A GitHub App for the crawls. When both are set, each workflow mints the app's token and passes it as `GH_PAT`, so the crawls run in the app's own 5,000/hr window instead of the owner's personal one (a nightly or weekly run makes about 5,500 calls, which used up the personal limit for up to an hour). Without them, `GH_PAT` is used as before. See "GitHub App for the crawls" below. |
| `OPENAI_API_KEY`     | `pipeline.classifier`            | no        | Enables the default fallback (`classify_openai`, model `gpt-5.4-mini`) when keyword classification can't decide a category. |
| `ANTHROPIC_API_KEY`  | `pipeline.classifier`            | no        | Opt-in only. Read by `classify_anthropic` (Claude Haiku), which is not in the default `classify()` chain. Setting this key alone does not change classification. |

## Site (Vercel)

The site is fully static — no runtime secrets are needed at deploy time.

## Where to set them

- **GitHub Actions:** repo `Settings` → `Secrets and variables` → `Actions` → `New repository secret`.
- **Local development:** `.env` (already gitignored). The pipeline reads from the
  process environment, so `direnv`, `dotenv`, or `export` all work.

## Rotation

There are no service-account credentials in this repo. Tokens are scoped to the
operator running them, so rotation is just "issue a new token, update the secret."

The nightly bot account (`onexus-agents-bot`) commits using the
default `GITHUB_TOKEN` Actions provides — its lifetime is one workflow run.

## GitHub App for the crawls

1. GitHub, Settings, Developer settings, GitHub Apps, **New GitHub App**. Name it (for example `onexus-agents-crawler`), any homepage URL, and untick **Webhook: Active**.
2. Repository permissions: **Metadata: Read-only** (the default) is all it needs, since it only reads public repos. Leave everything else at No access.
3. Create it, note the **App ID**, then **Generate a private key** (a `.pem` file downloads).
4. **Install App**, on this account, **Only select repositories**: ONEXUS-Agents.
5. In ONEXUS-Agents, Settings, Secrets and variables, Actions: add the variable `ONEXUS_APP_ID` (the App ID) and the secret `ONEXUS_APP_PRIVATE_KEY` (the whole `.pem` file).

The next nightly run uses the app. `GH_PAT` can stay as a fallback or be deleted.

