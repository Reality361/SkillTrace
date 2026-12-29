# Batched GitHub publication plan

The local repository is `C:\GitHub\SkillTrace`. It starts on the unborn `main` branch with an empty index and no remote. Run each batch in the same PowerShell session. The first three commits are review slices. Run package checks on the fourth commit, which contains the complete release candidate.

## Set up staged review

Install [Gitleaks](https://github.com/gitleaks/gitleaks) and make it available on PATH. For example, run `winget install --id Gitleaks.Gitleaks --exact` and reopen PowerShell.

```powershell
Set-Location -LiteralPath 'C:\GitHub\SkillTrace'
git status --short --branch
git remote -v
Get-Command gitleaks -ErrorAction Stop

function Confirm-SkillTraceBatch {
    git diff --cached --check
    if ($LASTEXITCODE -ne 0) { throw 'Fix staged whitespace errors before committing.' }
    git --no-pager diff --cached --stat
    git --no-pager diff --cached --name-status
    git --no-pager diff --cached
    gitleaks git --staged --redact .
    if ($LASTEXITCODE -ne 0) { throw 'Resolve flagged secrets before committing.' }
    $answer = Read-Host 'Type yes after reviewing the staged files and diff'
    if ($answer -cne 'yes') { throw 'Staged review stopped.' }
}
```

Keep the exact allowlist in each `git add`. Review the source files as well as the generated `docs/demo-report.html` and its screenshot. Keep local traces, wheel builds, virtual environments, credentials, and development artifacts out of the index.

## 1. Package foundation and trace schemas

```powershell
git add -- .gitignore pyproject.toml LICENSE src/skilltrace/schemas/event-1.0.json src/skilltrace/schemas/run-result-1.0.json
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
Confirm-SkillTraceBatch
git commit -m "Add SkillTrace package metadata and interchange schemas"
if ($LASTEXITCODE -ne 0) { throw 'Commit failed.' }
```

## 2. Instrumentation and storage

```powershell
git add -- src/skilltrace/__init__.py src/skilltrace/privacy.py src/skilltrace/sdk.py src/skilltrace/storage.py
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
Confirm-SkillTraceBatch
git commit -m "Implement local trace instrumentation and JSONL storage"
if ($LASTEXITCODE -ne 0) { throw 'Commit failed.' }
```

## 3. Analysis, visualization, adapters, and tests

```powershell
git add -- src/skilltrace/__main__.py src/skilltrace/analysis.py src/skilltrace/adapters.py src/skilltrace/cli.py src/skilltrace/demo.py src/skilltrace/otel.py src/skilltrace/report.py examples/skillcontract_demo.py tests/test_skilltrace.py
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
Confirm-SkillTraceBatch
git commit -m "Add trace analysis, offline reports, CLI, and integrations"
if ($LASTEXITCODE -ne 0) { throw 'Commit failed.' }
```

## 4. Documentation, CI, and release preparation

```powershell
git add -- README.md CHANGELOG.md CONTRIBUTING.md HANDOFF.md PUBLICATION.md .github/workflows/ci.yml docs/api.md docs/architecture.md docs/compatibility.md docs/privacy.md docs/research.md docs/schema.md docs/demo-report.html docs/report-preview.png skills/skilltrace-observability/SKILL.md
if ($LASTEXITCODE -ne 0) { throw 'Staging failed.' }
Confirm-SkillTraceBatch
git commit -m "Document and prepare SkillTrace 0.1.0"
if ($LASTEXITCODE -ne 0) { throw 'Commit failed.' }

python -m venv .venv
& '.\.venv\Scripts\python.exe' -m pip install .
if ($LASTEXITCODE -ne 0) { throw 'Install failed.' }
& '.\.venv\Scripts\python.exe' -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw 'Tests failed.' }
& '.\.venv\Scripts\skilltrace.exe' demo
if ($LASTEXITCODE -ne 0) { throw 'Demo failed.' }
git status --short --branch
git log --oneline -4
gitleaks git --redact .
if ($LASTEXITCODE -ne 0) { throw 'Resolve flagged history before publishing.' }
```

## Connect the owner repository

Sign in as `Reality361` and open [GitHub's new repository page](https://github.com/new) if `Reality361/SkillTrace` does not exist. Choose the desired visibility and leave initialization files unchecked. For an existing repository, review the destination first. If it has an existing branch with commits, fetch and inspect the history before deciding how to integrate it.

```powershell
git remote -v
git remote add origin https://github.com/Reality361/SkillTrace.git
git remote get-url origin
git ls-remote --heads origin
```

If the correct `origin` is already configured, skip `git remote add`. If it points elsewhere, confirm that changing it is intended before using `git remote set-url origin https://github.com/Reality361/SkillTrace.git`. After verifying a clean status, clean secret scan, and the intended empty destination, publish the branch manually.

```powershell
git push -u origin main
```
