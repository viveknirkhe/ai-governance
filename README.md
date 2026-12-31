# AI Governance

Anyone in the company can propose using AI in an existing application, system or service. An application can have many AI use cases. Each use case is its own proposal and gets its own RACI team that reviews, edits and decides on it. Every action is recorded.

One installation serves many customer organizations. Each has its own people, applications, proposals, lists and approved models, and none can see another's.

- `backend/`: Django REST Framework API, MySQL, and an email worker
- `frontend/`: React, TypeScript and Vite

## Organizations and roles

A platform operator creates each organization and invites its first administrator. A person has one sign-in and can belong to several organizations, with different roles in each.

| Role | Given | What it allows |
|---|---|---|
| Admin | Per organization | Adds people and sets their roles |
| Manager | Per organization | Confirms RACI teams, maintains departments, categories and applications |
| CIO | Per organization | Maintains the approved AI vendors and models |
| Member | Per organization, when no other role is ticked | Proposes, and takes part in teams |
| Responsible, Accountable, Consulted, Informed | Per proposal | See below |

A platform operator can create, rename and suspend organizations. With **Manage people** on the Organizations page, they can also list, add and edit the people of any organization. They see nothing else inside one they don't belong to. Since they can add themselves as an admin, treat operators as trusted with every organization. What they change is recorded in that organization's audit log.

The browser names the organization in the address (`/o/3/proposals`) and in the `X-Organization` header of each API request. The server checks membership on every request and filters every query to that organization. See `backend/accounts/permissions.py`. A new endpoint is protected by default. Its queries and the ids it accepts still have to be filtered, using `accounts/fields.py`.

### Test users

Admins can give a new person a password instead of emailing an invitation: fill in **Password** on the People page, or on the Organizations page for a new organization's first administrator. They can sign in at once. This is on when `DEBUG` is on. `ALLOW_PASSWORD_USERS=true` or `false` overrides that. A password can only be set for an email address that has no sign-in yet.

Keep it off where real customers are: whoever sets a password knows it, and the same sign-in can later be added to another organization.

## Trust bar

The set of controls an AI agent must meet to be trusted with a given level of risk. Each organization has its own.

- Controls belong to eight domains. Each has a short name, such as G1, unique in the organization. Left empty, it gets the domain's letter and the next number: G (Governance and ownership), D (Data and knowledge), Q (Quality and grounding), S (Security), C (Cost), R (Release and change), O (Operations and evidence), T (Tools and MCP).
- The CIO sets the lowest risk tier (low, medium or high) a control applies to. It applies to all higher tiers too. The CIO also records the evidence needed for a pass. Lifecycle stage, how a control is tested, framework mapping, platform notes and whether it is critical are stored but not on the form for now.
- The CIO edits a draft and publishes it as a numbered version, with a note of what changed. Published versions never change, and everyone in the organization can read them. Publishing needs every control to have its lowest tier set.
- A new organization starts with a draft of the default controls (so far G1 and D1 to D3), kept in `backend/trustbar/defaults.py`. Controls added there later appear to each CIO as "Add default controls". A default is not offered to an organization that already uses its short name.
- Controls are retired, not deleted, and a published control's short name can't change.

Recording verdicts per agent and applying the gate rule are not built yet.

## How a proposal moves

| Stage | Who acts | What happens next |
|---|---|---|
| Draft | Proposer | Fills in the proposal and suggests a RACI team. Nobody else can see it. |
| Awaiting team | Manager | Confirms or changes the team, or sends the proposal back. The team is emailed once confirmed. |
| In review | Responsible and Consulted | Each submits a review. Responsible people and the proposer can also edit. |
| In review | Accountable | Approves once every review is in. Can reject or request changes at any time. |
| Changes requested | Proposer or Responsible | Edits and resubmits. It goes straight back to the same team. |
| Approved, Rejected, Withdrawn | Nobody | Final. |

Rules worth knowing:

- Every proposal is started from an application's page and covers one use case. Use cases for the same application are reviewed and approved separately.
- An application's page and totals include only the proposals that person is allowed to see.
- Anyone can add an application. It shows as unverified until a manager checks it. Retired applications keep their proposals but can't get new ones.
- Each team has exactly one Accountable person and at least one Responsible person. Each person has one role.
- Proposers can't review or approve their own proposal, so they can't be on its team. They take part as a contributor: they can edit it, comment, and reply to reviews and decisions.
- During review, changing anything except the title, department or category creates a new version, and everyone must review again.
- Once submitted, a proposal can be seen by its proposer and by the organization's admins and managers. Its RACI team can see it from the moment the team is confirmed. Nobody else can.
- A manager may confirm the team on their own proposal.
- A comment from the proposer is emailed to the Responsible, Accountable and Consulted people. Other comments are emailed to the proposer, and replies to everyone in that thread.
- A comment (not a reply) can be about one section of the proposal, and stays open until it is answered. The proposer and Responsible members can resolve it, or reject it with a reason. Whoever wrote it can resolve it too, and can reopen it if they disagree with how it was handled. Each of these is added to the comment's thread, emailed to the people in it, and recorded in the history. Once a proposal is decided or withdrawn, its comments stay as they were left.
- After approval, the proposer or a Responsible member reports each stage in order: development complete, test deployment complete, then production deployment complete. Each is emailed to the team and recorded in the history, and compliance tools review the use case at each one. Development complete needs the commit, branch, tag or pull request to check. It also needs at least one repository on the application. Test deployment needs at least one test URL, and production deployment at least one production URL. If the application has none yet, one is asked for there and saved on the application. Approved counts on the applications include these later stages.
- Each application keeps its repositories and its development, test and production URLs, as many of each as it has, which compliance tools use. Anyone can give them when adding an application. After that, only managers can change them, except that a missing one can be filled in while reporting a stage.
- Open comments are shown in the section they are about, on the proposal and while editing it. The proposer and Responsible members see "Answer open comments" in My actions, and the Accountable person sees how many are still open when deciding. Open comments don't block a decision.

- Each proposal lists its data sources (SharePoint sites and folders, databases and outside URLs), or confirms it uses none. When approving, the Accountable person approves or excludes each data source and gives a reason for each exclusion. The approved sources are stored with the proposal, ready for the controls that will enforce them.
- Each proposal chooses an AI model from the CIO team's approved list, or "any approved model".
- For each of the four content risks, the CIO team sets the strictest level each model has passed in internal testing. A proposal can use a model only if the model's level is the same as or stricter than the proposal's for every risk. Untested models can't be used. This is checked on submission, on edits after that, and again on approval, in case the CIO team has changed a model. A later change doesn't undo an approval, but the proposal then shows a warning.
- Each proposal declares whether the AI uses personal data, PII, financial data and PHI. Answering yes to PII or PHI means personal data must also be yes.
- Each proposal sets how strictly hate, sexual, self-harm and violent content should be blocked. The levels match Microsoft Foundry guardrails: Off blocks nothing, Low blocks high-severity content only, Medium blocks medium and high, and High blocks low, medium and high. The app records these levels; it doesn't configure Foundry.

These rules are in `backend/proposals/rules.py`.

## AI register

The register lists, for each application, every use of AI found in the code of each of its repositories: what it is for, the vendor and model, the prompt where it is easy to find, and where it is. Each use is marked approved (an approved use case covers its purpose, with whether the model is the one approved) or **Shadow AI**.

- To miss nothing, every committed file that mentions AI is listed by a plain search first. The agent works through them in batches and must put each in a finding or set it aside with a reason; otherwise the scan is marked incomplete. AI that leaves no such words in the code can still be missed (`AI_MARKERS` in `backend/airegister/repo.py`).

- A background agent does this: `python manage.py scan_repos --watch`. It scans every repository of every application daily (`AI_SCAN_INTERVAL_HOURS`), and on **Scan now**, which queues all of an application's repositories. Unchanged code is not scanned again, but new approvals are compared.
- For each repository it reads the address, or the local clone if the address is missing or can't be reached. Only active applications a manager has verified are scanned.
- **Code is sent to your Azure OpenAI resource.** Set `AZURE_OPENAI_ENDPOINT` and `AZURE_OPENAI_DEPLOYMENT`, then sign in with `az login` (in Azure, use a managed identity). The identity needs the **Cognitive Services OpenAI User** role on the resource. A key in `AZURE_OPENAI_API_KEY` works too, and is the simple option under Docker, where the container can't use your `az login`. The deployment must support the Responses API, function tools and structured outputs. Requests are made with `store=False`; Azure's own abuse monitoring terms still apply. Files that usually hold secrets are never read, and strings that look like keys or passwords are masked, but no masking is certain.
- Local clones: managers set the folder. Outside testing it must be under `REPO_CLONE_ROOT/<organization id>/`.
- Private remote repositories need git credentials on the server. All organizations would share them, so this is off unless `DEBUG` or `SCAN_USE_GIT_CREDENTIALS` is on.
- Findings and matches are an AI's judgement. Check them before acting; a scan can miss uses.
- Each repository is read and listed on its own, so one purpose implemented in two repositories appears twice. Removing a repository from an application takes its entries off the register.
- The register is visible to managers, administrators and the CIO.

## For compliance tools

The compliance tools read the database directly. Give them a MySQL user that can only read, for example `GRANT SELECT ON ai_governance.* TO 'compliance'@'%';`. **That user can read every organization's data.** Every row a tool reads or reports must be kept to its `organization_id`, and a customer must never be given this database access. They should never write to it: every change has to go through the app, so that it is checked and recorded.

What the tools need:

| Table | Columns | Meaning |
| --- | --- | --- |
| `accounts_organization` | `id`, `name`, `is_active` | The customers. Skip suspended ones. |
| `proposals_application` | `id`, `organization_id`, `name`, `is_active` | The applications, systems and services. |
| `proposals_repository` | `application_id`, `url`, `local_path` | Where each application's code is kept. An application can have several. |
| `proposals_deployment` | `application_id`, `environment`, `url` | Where each application runs. `environment` is `development`, `test` or `production`, and there can be several of each. |
| `proposals_proposal` | `id`, `organization_id`, `title`, `application_id`, `status`, `ai_model_id`, `any_ai_model`, `hate_sensitivity`, `sexual_sensitivity`, `self_harm_sensitivity`, `violence_sensitivity`, `uses_personal_data`, `uses_pii`, `uses_financial_data`, `uses_phi`, `decided_at` | Each AI use case. Its reference is `AI-` and its `id` padded to four digits, for example AI-0012. |
| `proposals_aimodel`, `proposals_aivendor` | `id`, `name`, `vendor_id`, the four `*_sensitivity` levels, `is_active`, and `proposals_aivendor.organization_id` | The approved models, and the content levels each has passed. |
| `proposals_datasource` | `proposal_id`, `kind`, `name`, `location`, `data_sensitivity`, `approved` | The data each use case may read. Only rows with `approved = 1` are allowed. |
| `proposals_milestone` | `proposal_id`, `stage`, `reference`, `note`, `created_at` | Each stage reported after approval. For `development_complete`, `reference` is the commit, branch, tag or pull request to check. |

A use case may be built only if its `status` is `approved`, `development_complete`, `test_deployed` or `production_deployed`. `status` tells the tools what to check:

- `development_complete`: check the code in the application's repositories at the milestone's `reference`. It should use the approved model and nothing else. When `any_ai_model` is 1, any active model of the same organization is allowed if its four levels are at least the proposal's (off < low < medium < high). A model with an empty level hasn't been tested and is never allowed.
- `test_deployed`: check the deployments whose `environment` is `test`.
- `production_deployed`: monitor the use at the `production` deployments, including data security and prompts.

```sql
SELECT p.organization_id, p.id, p.status, p.application_id,
       v.name AS vendor, m.name AS model, p.any_ai_model, ms.reference AS code
FROM proposals_proposal p
LEFT JOIN proposals_aimodel m ON m.id = p.ai_model_id
LEFT JOIN proposals_aivendor v ON v.id = m.vendor_id
LEFT JOIN proposals_milestone ms ON ms.proposal_id = p.id AND ms.stage = 'development_complete'
JOIN accounts_organization o ON o.id = p.organization_id
WHERE o.is_active = 1 AND p.status IN ('approved', 'development_complete', 'test_deployed', 'production_deployed');
```

Then read each application's `proposals_repository` and `proposals_deployment` rows by `application_id`. Joining them into the query above would repeat every use case once for each combination.

These tables and columns can change in a later version. Changes will be listed here.

- `source_repo_url`, `test_deployment_url` and `deployment_url` moved off `proposals_application` into `proposals_repository` and `proposals_deployment`.

## Run on your computer

You need Python 3.13 or 3.14, Node 22 (`nvm use 22.14.0`) and MySQL 8 or later.

1. Create the database, as a MySQL administrator:

   ```sql
   CREATE DATABASE ai_governance CHARACTER SET utf8mb4;
   CREATE USER 'governance'@'localhost' IDENTIFIED BY 'choose-a-password';
   GRANT ALL ON ai_governance.* TO 'governance'@'localhost';
   -- Only needed to run the tests:
   GRANT ALL ON test_ai_governance.* TO 'governance'@'localhost';
   ```

2. Set up the API (PowerShell):

   ```powershell
   cd backend
   python -m venv --clear .venv
   .venv\Scripts\pip install -r requirements.txt
   copy .env.example .env      # then set DB_PASSWORD
   .venv\Scripts\python manage.py migrate
   .venv\Scripts\python manage.py createcachetable
   ```

3. Add people, with one of these:

   ```powershell
   # Demo organizations, people and proposals. The shared password is printed.
   .venv\Scripts\python manage.py seed_demo

   # Or a real platform operator, with a first organization that you administer.
   .venv\Scripts\python manage.py bootstrap --email you@company.com --name "Your Name" --organization "Your Company"
   ```

   Add further organizations on the Organizations page.

   **Upgrading an installation that predates organizations:** back up the database, then run `manage.py migrate`. Everything moves into an organization called "Default organization". System administrators become its admins and platform operators, governance administrators its managers, and the CIO team its CIOs. MySQL can't undo a half-finished schema change, so restore the backup if a migration fails.

4. Start each of these in its own terminal:

   ```powershell
   cd backend;  .venv\Scripts\python manage.py runserver
   cd backend;  .venv\Scripts\python manage.py send_emails --watch
   cd frontend; npm install; npm run dev
   ```

Open http://localhost:5173.

Email goes to the SMTP server set in `backend/.env`. To see it without a real server, run [Mailpit](https://mailpit.axllent.org) and open http://localhost:8025. Without any SMTP server, set `EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend` to print email in the worker's terminal.

## Run with Docker

Create `.env` next to `docker-compose.yml`:

```
SECRET_KEY=<a long random value>
DB_PASSWORD=<a password>
```

Then:

```
docker compose up --build -d
docker compose run --rm api python manage.py bootstrap --email you@company.com --name "Your Name" --organization "Your Company"
```

The app is at http://localhost:8080 and caught email is at http://localhost:8025.

## Tests

```powershell
cd backend
.venv\Scripts\python manage.py test
```

## Administration

- **Platform operators** create and suspend organizations. `bootstrap` creates the first one.
- **Admins** manage their organization's people. Adding someone new emails them a link to choose a password; someone who already signs in is told they have been added. People are deactivated rather than deleted, so the history stays complete. An email address and name can't be changed afterwards, because other organizations may share that sign-in.
- **Managers** confirm RACI teams and maintain departments and categories. They also verify, edit and retire applications, on each application's page.
- **CIOs** maintain the approved AI vendors and models, and set each model's tested levels. Each organization keeps its own list, which starts empty. Its first administrator has all three roles.

Admins and managers can read their organization's audit log. Entries about a draft appear there once it is submitted. Sign-ins and password changes belong to the person rather than to one organization, so they are recorded but shown in no organization's log. The application has no way to change or delete audit entries. Someone with direct database access still could, so limit that access, or give the app's database user only `SELECT` and `INSERT` on `audit_auditevent`.

Proposal references (AI-0001) are numbered across the whole installation, so an organization's numbers have gaps.

## Before going live

- Set `SECRET_KEY`, `ALLOWED_HOSTS`, `FRONTEND_URL` (the public `https://` address) and your SMTP details. Keep `DEBUG` off.
- Serve over HTTPS and set `HTTPS_ONLY=true`. Your HTTPS proxy must set `X-Forwarded-Proto`, replacing any value sent by the browser.
- Set `NUM_PROXIES` to the number of proxies in front of the API. The Docker setup's nginx counts as one.
- Don't use `seed_demo`, whose password is public.
- Back up the database.

## Adding Microsoft Entra ID or Okta

Sign-in is separate from everything else. Add an OpenID Connect login that matches the verified email address to an existing active `User`, and register it in `AUTHENTICATION_BACKENDS`. Each organization's list of people then still controls who gets in. Departments, roles and proposals don't change.
