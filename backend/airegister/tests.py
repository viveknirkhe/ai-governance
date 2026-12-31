import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import Organization
from proposals.models import Application, Proposal
from proposals.tests import make_member

from . import agent, services
from .models import AIUse, RepoScan
from .repo import Repo, RepoError, redact

FAKE_KEY = "sk-ant-api03-abcdefghijklmnopqrstuvwx"


def make_repo(folder, files):
    for name, text in files.items():
        path = Path(folder) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for command in [["init", "-q"], ["add", "-A", "-f"], ["commit", "-q", "-m", "x"]]:
        subprocess.run(
            ["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *command], check=True
        )


def reply(data):
    return SimpleNamespace(status="completed", output=[], output_text=json.dumps(data))


def call(name, **arguments):
    item = SimpleNamespace(type="function_call", call_id=f"c_{name}", name=name, arguments=json.dumps(arguments))
    return SimpleNamespace(status="completed", output=[item], output_text="")


class FakeClient:
    """Answers with the given replies in turn, and keeps what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []
        self.responses = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.requests.append(json.dumps(request, default=lambda o: vars(o)))
        return self.replies.pop(0)


def use(name, previous_id=0):
    return {
        "previous_id": previous_id, "same_as": 0, "name": name, "purpose": f"{name}.", "vendor": "Anthropic",
        "model": "claude-sonnet-5-5", "prompt": "Summarize.", "files": ["app.py:1"],
    }


def found(*uses, complete=True, not_ai=()):
    aside = [{"file": f, "reason": "Only a mention."} for f in not_ai]
    return reply({"uses": list(uses), "not_ai": aside, "complete": complete, "notes": ""})


@override_settings(ALLOW_ANY_REPO_PATH=True, AI_SCAN_INTERVAL_HOURS=24)
class RegisterTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        make_repo(self.folder, {
            "app.py": f'client.messages.create(model="claude-sonnet-5-5")\nKEY = "{FAKE_KEY}"\n',
            ".env": "ANTHROPIC_API_KEY=sk-ant-do-not-show-this-one-000000\n",
        })
        self.org = Organization.objects.create(name="Acme")
        self.manager = make_member(self.org, "m@acme.example", "Manager", is_manager=True)
        self.member = make_member(self.org, "u@acme.example", "User")
        self.app = Application.objects.create(
            organization=self.org, name="Invoices", is_verified=True
        )
        self.repository = self.app.repositories.create(local_path=str(self.folder))
        self.proposal = Proposal.objects.create(
            organization=self.org, application=self.app, proposer=self.member, title="Summaries",
            status=Proposal.Status.APPROVED,
        )

    def as_(self, user, organization=None):
        client = APIClient()
        client.force_authenticate(user)
        client.credentials(HTTP_X_ORGANIZATION=str((organization or self.org).pk))
        return client

    def matches(self, **by_name):
        rows = [
            {"use": u.pk, "use_case": by_name.get(u.name, 0), "model": "same", "reason": "Because."}
            for u in AIUse.objects.all()
        ]
        return reply({"matches": rows})

    def scan(self, *replies, request=True):
        if request:
            self.as_(self.manager).post(f"/api/register/{self.app.pk}/scan")
        client = FakeClient(*replies)
        services.run_due(client)
        return client

    def first_scan(self):
        # The match is asked for after the uses are saved, so its ids are filled in when it is reached.
        test = self

        class Client(FakeClient):
            def create(self, **request):
                if "Approved use cases" in str(request["input"][0]["content"]):
                    return test.matches(Summaries=test.proposal.pk)
                return super().create(**request)

        client = Client(
            call("search", pattern="messages", path=""), call("read_file", path="app.py", start_line=1),
            call("read_file", path=".env", start_line=1), found(use("Summaries"), use("Chatbot")),
        )
        services.run_due(client)
        return client

    def test_a_scan_records_each_use_and_whether_it_is_approved(self):
        client = self.first_scan()
        scan = RepoScan.objects.get()
        self.assertEqual((scan.status, scan.source, scan.error), ("ok", "local", ""))
        approved = {u.name: u.proposal_id for u in AIUse.objects.all()}
        self.assertEqual(approved, {"Summaries": self.proposal.pk, "Chatbot": None})
        sent = "".join(client.requests)
        self.assertIn("claude-sonnet-5-5", sent)
        self.assertNotIn(FAKE_KEY, sent)
        self.assertNotIn("do-not-show-this-one", sent)

    def test_unchanged_code_is_not_scanned_again_but_new_approvals_are_compared(self):
        self.first_scan()
        RepoScan.objects.update(started_at=None)  # due again
        self.assertEqual(self.scan(request=False).requests, [])
        RepoScan.objects.update(started_at=None)
        chatbot = Proposal.objects.create(
            organization=self.org, application=self.app, proposer=self.member, title="Chat",
            status=Proposal.Status.APPROVED,
        )
        client = self.scan(self.matches(Summaries=self.proposal.pk, Chatbot=chatbot.pk), request=False)
        self.assertEqual(len(client.requests), 1)  # only the comparison
        self.assertEqual(AIUse.objects.get(name="Chatbot").proposal_id, chatbot.pk)

    def test_a_rescan_keeps_entries_and_marks_what_has_gone(self):
        self.first_scan()
        summaries = AIUse.objects.get(name="Summaries")
        self.scan(found(use("Summaries", summaries.pk)), self.matches(Summaries=999999))
        self.assertEqual(AIUse.objects.get(pk=summaries.pk).first_seen, summaries.first_seen)
        self.assertIsNone(AIUse.objects.get(pk=summaries.pk).proposal_id)  # not an approved use case
        self.assertIsNotNone(AIUse.objects.get(name="Chatbot").removed_at)

    def test_an_incomplete_scan_removes_nothing(self):
        self.first_scan()
        self.scan(found(complete=False, not_ai=["app.py"]), self.matches())
        self.assertEqual(AIUse.objects.filter(removed_at__isnull=True).count(), 2)

    def test_failures_are_shown_and_not_retried_at_once(self):
        stopped = SimpleNamespace(
            status="incomplete", incomplete_details=SimpleNamespace(reason="content_filter"), output=[]
        )
        self.scan(stopped, request=False)
        scan = RepoScan.objects.get()
        self.assertEqual(scan.status, "failed")
        self.assertIn("content_filter", scan.error)
        self.assertEqual(services.run_due(FakeClient()), 0)

    def test_a_scan_stopped_by_hand_is_picked_up_again(self):
        class Stopped(FakeClient):
            def create(self, **request):
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            services.run_due(Stopped())
        scan = RepoScan.objects.get()
        self.assertEqual((scan.status, scan.started_at), ("waiting", None))

    def test_each_repository_is_scanned_and_removing_one_retires_its_findings(self):
        self.first_scan()
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        make_repo(folder.name, {"other.py": "x = 1\n"})
        url = f"/api/applications/{self.app.pk}"
        repositories = [{"id": self.repository.pk, "local_path": str(self.folder)}, {"local_path": folder.name}]
        response = self.as_(self.manager).patch(url, {"repositories": repositories}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.scan(found(use("Speech")), self.matches(), request=False)  # only the new one is due
        rows = self.as_(self.manager).get("/api/register").data[0]["repositories"]
        self.assertEqual([[u["name"] for u in r["uses"]] for r in rows], [["Summaries", "Chatbot"], ["Speech"]])

        keep = [{"id": response.data["repositories"][1]["id"], "local_path": folder.name}]
        self.as_(self.manager).patch(url, {"repositories": keep}, format="json")
        self.assertEqual([u.name for u in AIUse.objects.filter(removed_at__isnull=True)], ["Speech"])
        self.assertEqual(AIUse.objects.count(), 3)  # kept on record
        self.assertEqual(RepoScan.objects.count(), 1)

    def test_only_verified_applications_are_scanned(self):
        Application.objects.update(is_verified=False)
        self.assertEqual(services.run_due(FakeClient()), 0)
        self.assertEqual(self.as_(self.manager).post(f"/api/register/{self.app.pk}/scan").status_code, 409)

    def test_the_register_is_for_oversight_and_stays_in_its_organization(self):
        self.first_scan()
        self.assertEqual(self.as_(self.member).get("/api/register").status_code, 403)
        self.assertEqual(len(self.as_(self.manager).get("/api/register").data[0]["repositories"][0]["uses"]), 2)
        other = Organization.objects.create(name="Globex")
        stranger = make_member(other, "s@globex.example", "S", is_manager=True, is_admin=True, is_cio=True)
        self.assertEqual(self.as_(stranger, other).get("/api/register").data, [])
        response = self.as_(stranger, other).post(f"/api/register/{self.app.pk}/scan")
        self.assertEqual(response.status_code, 404)

    def test_only_a_manager_sets_a_clone_folder_and_only_inside_the_organizations_own(self):
        body = {"name": "New", "repositories": [{"local_path": str(self.folder)}]}
        self.assertEqual(self.as_(self.member).post("/api/applications", body, format="json").status_code, 400)
        with override_settings(ALLOW_ANY_REPO_PATH=False, REPO_CLONE_ROOT=str(self.folder)):
            def add(name, path):
                data = {"name": name, "repositories": [{"local_path": str(path)}]}
                return self.as_(self.manager).post("/api/applications", data, format="json").status_code

            self.assertEqual(add("Outside", self.folder.parent), 400)
            self.assertEqual(add("Theirs", self.folder / str(self.org.pk + 1)), 400)
            self.assertEqual(add("Escape", self.folder / str(self.org.pk) / ".." / "other"), 400)
            self.assertEqual(add("Own", self.folder / str(self.org.pk) / "app"), 201)
            # A path saved earlier is checked again when it is used.
            self.scan(request=False)
            self.assertIn("must be inside", RepoScan.objects.get(repository=self.repository).error)


class RepositoryMigrationTests(TransactionTestCase):
    def test_single_addresses_and_findings_carry_over(self):
        def migrate(targets):
            MigrationExecutor(connection).migrate(targets)
            return MigrationExecutor(connection).loader.project_state(targets).apps

        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        try:
            old = migrate([("airegister", "0001_initial"), ("proposals", "0010_application_local_repo_path")])
            organization = Organization.objects.create(name="Older")
            app = old.get_model("proposals", "Application").objects.create(
                organization_id=organization.pk, name="App", source_repo_url="https://git.example.com/a",
                deployment_url="https://a.example.com",
            )
            old.get_model("airegister", "RepoScan").objects.create(organization_id=organization.pk, application=app)
            old.get_model("airegister", "AIUse").objects.create(
                organization_id=organization.pk, application=app, name="Kept", purpose="p",
                last_seen=timezone.now(),
            )
            migrate([("airegister", "0002_repository")])
            repository = Application.objects.get().repositories.get()
            self.assertEqual(repository.url, "https://git.example.com/a")
            self.assertEqual(repository.scan.application_id, app.pk)
            self.assertEqual(AIUse.objects.get().repository_id, repository.pk)
            self.assertEqual(repository.application.deployments.get().environment, "production")
        finally:
            migrate(latest)


class CoverageTests(TestCase):
    """Every file that mentions AI has to be accounted for."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        files = {f"f{n:02}.py": "import openai\n" for n in range(agent.BATCH_SIZE + 2)}
        make_repo(folder.name, {**files, "plain.py": "x = 1\n"})
        self.repo = Repo(Path(folder.name) / ".git", "local")

    def test_files_are_examined_in_batches_and_findings_merged(self):
        files = self.repo.ai_files()
        self.assertEqual(len(files), agent.BATCH_SIZE + 2)
        first = {**use("Quiz"), "files": [f"{files[0]}:1"]}
        again = {**use("Quiz"), "same_as": 1, "files": [f"{files[-1]}:1"]}
        client = FakeClient(found(first, not_ai=files[1:agent.BATCH_SIZE]), found(again, not_ai=files[-2:-1]))
        result = agent.discover(self.repo, [], client)
        self.assertEqual([u["files"] for u in result["uses"]], [[f"{files[0]}:1", f"{files[-1]}:1"]])
        self.assertTrue(result["complete"])

    def test_the_agent_is_sent_back_and_what_it_never_covers_is_reported(self):
        files = self.repo.ai_files()
        batch = files[: agent.BATCH_SIZE]
        client = FakeClient(
            found(not_ai=batch[:1]), found(not_ai=batch[1:-1]), found(), found(not_ai=files[agent.BATCH_SIZE :])
        )
        result = agent.discover(self.repo, [], client)
        self.assertEqual(len(client.requests), 4)
        self.assertFalse(result["complete"])
        self.assertIn(f"Not checked: {batch[-1]}", result["notes"])


class SetupTests(TestCase):
    @override_settings(AZURE_OPENAI_ENDPOINT="", AZURE_OPENAI_DEPLOYMENT="")
    def test_missing_settings_are_named(self):
        with self.assertRaisesMessage(agent.AgentError, "AZURE_OPENAI_DEPLOYMENT"):
            agent.discover(None, [])


class RepoTests(TestCase):
    def test_secrets_are_hidden(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            make_repo(folder, {
                "config.py": f'API = "{FAKE_KEY}"\npassword = "hunter2hunter2"\n',
                "keys/server.pem": "x",
                ".env.example": "MODEL=claude\n",
            })
            repo = Repo(Path(folder) / ".git", "local")
            self.assertEqual(sorted(repo.files), [".env.example", "config.py"])
            for text in [repo.read_file("config.py"), repo.search("API|password")]:
                self.assertNotIn(FAKE_KEY, text)
                self.assertNotIn("hunter2", text)
            with self.assertRaises(RepoError):
                repo.read_file("keys/server.pem")
            with self.assertRaises(RepoError):
                repo.read_file("../outside")
        self.assertEqual(redact("https://user:abc123@host/x"), "https://[hidden]@host/x")
