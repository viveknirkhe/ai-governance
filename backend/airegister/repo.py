"""Read-only access to one repository, through git.

Everything is read from the committed tree (HEAD), so nothing in the repository is checked out or
run, and links can't lead outside it. Files that usually hold secrets are never shown, and strings
that look like keys or passwords are masked before anything leaves this module.
"""

import fnmatch
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings

MAX_FILE_BYTES = 1_000_000
MAX_LINES_PER_READ = 400
MAX_LINE_LENGTH = 500
MAX_LISTED = 500
MAX_MATCHES = 200

# Words that mean a file may have to do with AI. Deliberately broad: the agent sets aside what doesn't.
AI_MARKERS = (
    r"openai|anthropic|claude|gpt-[0-9]|gemini|generativeai|vertexai|bedrock|langchain|llama|mistral|cohere"
    r"|huggingface|transformers|embedding|chat\.completions|ChatCompletion|completions\.create"
    r"|responses\.create|generate_content|invoke_model|cognitiveservices|textanalytics|formrecognizer"
    r"|documentintelligence|speechsdk|whisper|ollama|groq|deepseek|replicate|textract|rekognition|comprehend"
    r"|azure[._-]ai|text-to-speech|texttospeech|elevenlabs|vector_?store"
)

SECRET_FILES = [
    ".env", ".env.*", "*.env", "*.pem", "*.key", "*.pfx", "*.p12", "id_rsa*", "id_ed25519*", "*.keystore",
    "credentials*.json", "secrets.*", "*.tfstate", "*.tfvars", ".npmrc", ".pypirc", ".netrc",
]
SECRET_VALUES = re.compile(
    r"sk-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{30,}|gh[pousr]_[A-Za-z0-9]{30,}"
    r"|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----"
    r"|(?i:(?:password|passwd|secret|token|api[_-]?key|accountkey)[\"']?\s*[:=]\s*[\"'])[^\"'\s]{8,}"
    r"|(?<=://)[^/\s:@\"']+:[^/\s@\"']+(?=@)"
)


class RepoError(Exception):
    """The repository can't be reached or read. The message is shown to the organization."""


def redact(text):
    return SECRET_VALUES.sub("[hidden]", text)


def is_secret_file(path):
    name = path.rsplit("/", 1)[-1].lower()
    if name.endswith((".example", ".sample", ".template")):
        return False
    return any(fnmatch.fnmatch(name, pattern) for pattern in SECRET_FILES)


def local_path_problem(path, organization_id):
    """Why this organization may not use this folder as a clone, or None."""
    if settings.ALLOW_ANY_REPO_PATH:
        return None
    if not settings.REPO_CLONE_ROOT:
        return "Local clones aren't set up on this server."
    allowed = (Path(settings.REPO_CLONE_ROOT) / str(organization_id)).resolve()
    if not Path(path).resolve().is_relative_to(allowed):
        return f"The clone must be inside {allowed}."
    return None


def _git(arguments, *, timeout=60, env=None, ok=(0,)):
    command = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", *arguments]
    try:
        done = subprocess.run(
            command, capture_output=True, timeout=timeout,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8", **(env or {})},
        )
    except FileNotFoundError:
        raise RepoError("git is not installed on the server.")
    except subprocess.TimeoutExpired:
        raise RepoError("git took too long.")
    if done.returncode not in ok:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RepoError(redact(" ".join(message[-3:]))[:500] or "git failed.")
    return done.stdout


class Repo:
    def __init__(self, git_dir, source):
        self.git = [f"--git-dir={git_dir}", "-c", f"safe.directory={git_dir}"]
        self.source = source  # "remote" or "local"
        self.commit = self._run("rev-parse", "HEAD").decode().strip()
        listing = self._run("ls-tree", "-r", "--name-only", "-z", "HEAD").decode("utf-8", "replace")
        self.files = [f for f in listing.split("\0") if f and not is_secret_file(f)]

    def _run(self, *arguments, **options):
        return _git([*self.git, *arguments], **options)

    def ai_files(self):
        """Every file with an AI marker in it, those with the most first."""
        output = self._run(
            "grep", "-I", "-i", "-E", "-c", "-z", "--no-textconv", "-e", AI_MARKERS, "HEAD", "--", ok=(0, 1)
        ).decode("utf-8", "replace")
        found = []
        for row in output.split("\n"):
            name, _, count = row.partition("\0")
            name = name.removeprefix("HEAD:")
            if count.isdigit() and not is_secret_file(name):
                found.append((name, int(count)))
        return [name for name, _ in sorted(found, key=lambda f: (-f[1], f[0]))]

    def list_files(self, pattern=""):
        """Paths matching a glob such as `*.py` or containing the text."""
        wanted = pattern.lower()
        found = [
            f for f in self.files
            if not wanted or fnmatch.fnmatch(f.lower(), wanted) or wanted in f.lower()
        ]
        more = f"\n… {len(found) - MAX_LISTED} more. Narrow the pattern." if len(found) > MAX_LISTED else ""
        return "\n".join(found[:MAX_LISTED]) + more or "No files match."

    def search(self, pattern, path=""):
        """Lines matching an extended regular expression, ignoring case."""
        output = self._run(
            "grep", "-n", "-I", "-i", "-E", "--no-color", "--no-textconv", "-z", "-e", pattern, "HEAD",
            "--", *([path] if path else []), ok=(0, 1),
        ).decode("utf-8", "replace")
        matches = []
        for row in output.split("\n"):
            parts = row.split("\0", 2)
            if len(parts) != 3:
                continue
            name = parts[0].removeprefix("HEAD:")
            if not is_secret_file(name):
                matches.append(f"{name}:{parts[1]}: {redact(parts[2])[:MAX_LINE_LENGTH]}")
        if not matches:
            return "No matches."
        more = f"\n… {len(matches) - MAX_MATCHES} more. Narrow the search." if len(matches) > MAX_MATCHES else ""
        return "\n".join(matches[:MAX_MATCHES]) + more

    def read_file(self, path, start_line=1):
        if path not in self.files:
            raise RepoError("There is no such file, or it is one that may hold secrets.")
        if int(self._run("cat-file", "-s", f"HEAD:{path}")) > MAX_FILE_BYTES:
            raise RepoError("This file is too large to read. Search it instead.")
        data = self._run("cat-file", "blob", f"HEAD:{path}")
        if b"\0" in data[:8000]:
            raise RepoError("This is not a text file.")
        lines = redact(data.decode("utf-8", "replace")).splitlines()
        first = max(start_line, 1)
        shown = lines[first - 1 : first - 1 + MAX_LINES_PER_READ]
        text = "\n".join(f"{n}: {line[:MAX_LINE_LENGTH]}" for n, line in enumerate(shown, first))
        left = len(lines) - (first - 1 + len(shown))
        return text + (f"\n… {left} more lines. Read from line {first + len(shown)}." if left > 0 else "")


def _remote_options():
    """Git on the server may hold credentials that reach more than one organization's repositories."""
    if settings.SCAN_USE_GIT_CREDENTIALS:
        return [], {"GIT_ALLOW_PROTOCOL": "https:ssh"}
    env = {"GIT_ALLOW_PROTOCOL": "https", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    return ["-c", "credential.helper="], env


def _local(path):
    folder = Path(path)
    if (folder / ".git").exists():
        return Repo(folder / ".git", "local")
    if (folder / "HEAD").is_file() and (folder / "objects").is_dir():  # a bare clone
        return Repo(folder, "local")
    raise RepoError("The local clone folder is not a git repository.")


@contextmanager
def open_repo(application):
    """The application's repository: the remote if it can be reached, otherwise the local clone.

    Yields (repo, problem), where problem says why the remote wasn't used.
    """
    url, path = application.source_repo_url.strip(), application.local_repo_path.strip()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        repo, problem = None, ""
        if url:
            try:
                options, env = _remote_options()
                target = Path(folder) / "clone.git"
                _git(
                    [*options, "clone", "--quiet", "--bare", "--depth", "1", "--no-tags", "--", url, str(target)],
                    timeout=300, env=env,
                )
                repo = Repo(target, "remote")
            except RepoError as error:
                problem = f"The repository address couldn't be read: {error}"
        if repo is None and path:
            refused = local_path_problem(path, application.organization_id)
            if refused:
                raise RepoError(" ".join(filter(None, [problem, refused])))
            try:
                repo = _local(path)
            except RepoError as error:
                raise RepoError(" ".join(filter(None, [problem, str(error)])))
        if repo is None:
            raise RepoError(problem or "No repository address or local clone is given.")
        yield repo, problem
