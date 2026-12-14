# GitHub Pages deployment guide

The client-facing **LeadForge product showcase** is a static site in [`site/`](../site).
It is published automatically with GitHub Actions and does **not** require the
Python server.

**Public showcase:** <https://abelshikanda.github.io/jobsearch/>

> The showcase is a product display with real screenshots. The working
> application still runs locally with Python and SQLite. GitHub Pages cannot run
> the backend, research jobs, review actions, or pitch generation.

## How the workflow works

- Workflow: [`.github/workflows/pages.yml`](../.github/workflows/pages.yml)
- Name: **Release and deploy**
- Source directory: [`site/`](../site)
- Trigger: every push to `master` (plus manual runs)
- Manual trigger: **Actions → Release and deploy → Run workflow**
- Latest deployment URL: shown in the workflow's `deploy` job and in
  **Settings → Pages**

The workflow first runs [`semantic-release`](VERSIONING.md), which calculates the
next version from Conventional Commits, updates `config.py`, `README.md`,
`site/index.html`, and `CHANGELOG.md`, pushes the release tag, and creates a
GitHub Release. It then uploads the updated `site/` directory as a Pages artifact
and deploys it with the official GitHub Pages actions. Nothing is committed to a
`gh-pages` branch.

See [`VERSIONING.md`](VERSIONING.md) for commit rules, the initial `v2.1.0`
baseline tag, and release troubleshooting.

## First-time setup (repository owner)

1. Push the repository to GitHub, including the baseline tag:

   ```bash
   git push origin master --follow-tags
   ```

   This repository's remote is `https://github.com/AbelShikanda/jobsearch`.
2. Open the repository on GitHub.
3. Go to **Settings → Pages**.
4. Under **Build and deployment**, set **Source** to **GitHub Actions**.
   The workflow also asks GitHub to enable Pages through `configure-pages`, but
   the repository setting is the most reliable first step if your organization
   restricts Pages.
5. Open the **Actions** tab.
6. Select **Release and deploy**.
7. Click **Run workflow**, choose `master`, and click **Run workflow** again.
8. Wait for the `release` and `deploy` jobs to finish.
9. Open the URL shown on the deployment job:
   `https://abelshikanda.github.io/jobsearch/`
10. The URL is also linked near the top of the project
    [README](../README.md) and in the site footer.

The first deployment can take a minute or two while GitHub creates the Pages
environment.

## Publishing future updates

Once the first deployment works, the normal update loop is:

```bash
# 1. change the showcase, app, or refresh a screenshot
# 2. commit using a Conventional Commit message
git add .
git commit -m "feat(showcase): add the new account view"

# 3. publish
git push origin master
```

The workflow runs automatically. `semantic-release` bumps the version only when
the pushed commits warrant a release, then the updated showcase is deployed.
`fix:` creates a patch release, `feat:` creates a minor release, and a breaking
change creates a major release. `docs:` and `chore:` still redeploy Pages but do
not change the version.

Because the workflow runs on every push to `master`, an application-only update
also republishes the current showcase. You can run the workflow manually from
the **Actions** tab at any time.

### Refreshing the screenshots

The screenshots in `site/assets/screenshots/` are real captures from a fictional
showcase workspace. To refresh them:

1. Start the local app with `python web_app.py`.
2. Create or open a workspace with representative demo data.
3. Capture the views at about `1440 × 1000` (and the mobile view at `430 × 900`).
4. Replace the matching files in `site/assets/screenshots/` without renaming
   them.
5. Commit and push. The Pages workflow redeploys automatically.

Keep the same filenames because `site/index.html` and the product-tour tabs refer
to them directly.

## Preview the static site locally

From the repository root:

```bash
python -m http.server 8012 --directory site
```

Open <http://127.0.0.1:8012/>. This previews the exact directory that GitHub
Pages publishes. The backend API is not used by the showcase.

## Repository name and URL

This repository is `AbelShikanda/jobsearch`, so the project Pages URL is:

```text
https://abelshikanda.github.io/jobsearch/
```

- A repository named `<user>.github.io` publishes at `https://<user>.github.io/`.
- Any other repository publishes at `https://<user>.github.io/<repository>/`.
- If you rename the repository, update the showcase link in the README, the
  `site/index.html` links, and this guide.

## Custom domain (optional)

1. In **Settings → Pages → Custom domain**, enter the domain.
2. Add the DNS records GitHub displays.
3. Enable **Enforce HTTPS** after DNS verification.
4. Add a `site/CNAME` file containing only the domain if you want the setting
   managed from the repository.

## Troubleshooting

### The workflow says Pages is not enabled

Set **Settings → Pages → Build and deployment → Source** to **GitHub Actions**,
then run the workflow again.

### The workflow runs but the URL 404s

- Confirm the `deploy` job succeeded, not just `build`.
- Open **Settings → Pages** and check the published URL.
- Wait a minute after the first deployment; GitHub sometimes needs a moment to
  provision the site.

### The site loads but the images are broken

The showcase uses relative paths such as
`assets/screenshots/overview.jpg`. Keep the `site/assets/` directory structure
intact, and make sure the JPEG files are committed (not ignored).

### The default branch is `main`, not `master`

Update the `branches` value in `.github/workflows/pages.yml`:

```yaml
on:
  push:
    branches: [main]
```

### The repository is private

GitHub Pages availability depends on the GitHub plan. If Pages cannot be
enabled for a private repository, make the repository public or publish the
`site/` directory from a public repository.

### The full app does not work on the Pages URL

That is expected. GitHub Pages only serves static files. Run `python web_app.py`
locally for the full application.

## What is and is not published

Published:

- `site/index.html`, `site/styles.css`, `site/site.js`
- `site/assets/favicon.svg`, `site/assets/leadforge-logo.svg`
- `site/assets/screenshots/*.jpg`

Not published:

- `jobs.db`, `.env`, API keys, profile files, knowledge uploads, reports,
  backups, logs, or the Python application itself

The `data/`, `profile/`, `backups/`, `logs/`, and database paths are local-only
and are excluded by `.gitignore`.
