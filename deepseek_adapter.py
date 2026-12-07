"""Pure command and result adapter for the installed DeepSeek Harness CLI."""
from pathlib import Path
import os
import privacy


def entrypoint():
    explicit = os.getenv("NAVIS_DSH_ENTRY")
    base = Path(os.getenv("LOCALAPPDATA","."))/"npm-cache/_npx"
    home = Path(os.getenv("DSH_HOME",Path.home()/".dsh"))
    paths = [Path(explicit)] if explicit else [home/"profiles/node_modules/@deepseek-ai/dsh/lib/bin.js", *sorted(base.glob("*/node_modules/@deepseek-ai/dsh/lib/bin.js"))]
    return next((str(p.resolve()) for p in paths if p.is_file() and p.name=="bin.js"), None)


def native_env():
    env = os.environ.copy()
    keys = privacy.redaction_keys()
    for name in list(env):
        if env[name] in keys or name.upper().endswith(("_API_KEY","_AUTH_TOKEN","_ACCESS_TOKEN")):
            del env[name]
    root = Path(env.get("DSH_HOME",Path.home()/".dsh"))
    files = [root/".credentials.yaml", *list((root/"profiles/headless").glob("*.yml"))]
    if any(key.encode() in file.read_bytes() for file in files if file.is_file() for key in keys):
        raise ValueError("BLOCKED_CREDENTIAL_ROTATION")
    return env


def command(node, entry, prompt, session=None):
    """Return gateway-style (argv, stdin). The worker owns the child process."""
    if session is not None and session != "":
        raise ValueError("DSH headless requires a fresh session")
    if not isinstance(prompt, str) or not prompt.strip() or "\0" in prompt:
        raise ValueError("Expected a nonempty task")
    # Both the launcher and profile parse options before positional arguments.
    if prompt.lstrip().startswith("-"):
        raise ValueError("DSH task must begin with ordinary text")
    node, entry = Path(node), Path(entry)
    for path in (node, entry):
        if not path.is_absolute() or not path.is_file():
            raise ValueError("Configure absolute installed Node and DSH entry paths")
    if node.name.lower() not in {"node.exe", "node"} or entry.name != "bin.js":
        raise ValueError("Expected Node and the installed DSH bin.js")
    return [str(node), str(entry), "--profile", "headless", prompt], ""


def outcome(returncode, stdout):
    """Interpret a reaped child's stdout. Caller handles cancellation first."""
    if returncode is None:
        return "running", ""
    if returncode != 0:
        return "failed", ""
    if not stdout.strip():
        return "unknown", ""
    return "completed", stdout.rstrip("\r\n")
