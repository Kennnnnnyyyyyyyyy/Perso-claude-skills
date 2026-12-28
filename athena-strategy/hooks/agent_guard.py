"""Global PreToolUse guard for the athena-strategy agents (wired in ~/.claude/settings.json).

Enforces each agent's restrictions independently of its prompt and of the permission mode:
- read-only agents (repo-search, callsite-tracer, spec-reader, Explore): no Bash, PowerShell or file writes;
- architecture-reviewer: Bash limited to read-only shell and git commands, no file writes;
- qa-audit: the reviewer's commands plus standard test/build/lint runners and `git checkout --detach <ref>`,
  no file writes;
- module-builder: file writes allowed except on lead-owned paths.
For the main session and any other agent the guard returns no decision, so the normal permission flow applies.
It only ever denies; an allowed command still goes through the session's permission mode.

Per-project configuration (optional): <project>/.claude/agent-guard.json
  {"globalGuard": "on" | "project",   # "project": the repo ships its own guard; this one stands down
   "leadOwned": ["db/migrations/**", ...],   # extra lead-owned globs for module-builder
   "qaCommands": ["python -I tools/lint.py", ...]}   # extra exact command prefixes for qa-audit
Decisions for guarded agents are appended to ~/.claude/logs/agent-guard/<project>.jsonl.
"""
import datetime
import fnmatch
import json
import os
import re
import shlex
import sys

READ_ONLY = {"repo-search", "callsite-tracer", "spec-reader", "Explore"}
REVIEWER = {"architecture-reviewer"}
QA = {"qa-audit"}
BUILDER = {"module-builder"}
NO_WRITE = READ_ONLY | REVIEWER | QA
WRITE_TOOLS = {"Edit", "Write", "NotebookEdit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}

READ_COMMANDS = {
    "cat", "head", "tail", "ls", "wc", "grep", "egrep", "fgrep", "rg", "sort", "uniq", "cut", "tr",
    "echo", "printf", "pwd", "which", "type", "date", "true", "false", "test", "[", "basename",
    "dirname", "realpath", "stat", "file", "diff", "cmp", "jq", "du", "df", "nproc", "uname",
    "whoami", "export", "cd", "printenv", "find",
}
FIND_WRITERS = {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
GIT_READ = {
    "status", "log", "show", "diff", "rev-parse", "ls-files", "ls-tree", "cat-file", "merge-base",
    "describe", "blame", "shortlog", "grep", "rev-list", "name-rev", "for-each-ref", "show-ref",
}
GIT_BRANCH_VALUE_FLAGS = {"--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--list", "-l"}
GIT_BRANCH_WRITE_FLAGS = {"-d", "-D", "-m", "-M", "-c", "-C", "-f", "-u", "--delete", "--move", "--copy",
                          "--force", "--set-upstream-to", "--unset-upstream", "--edit-description", "--track"}
DANGEROUS_ENV = re.compile(r"^(GIT_[A-Z_]+|PAGER|LESSOPEN|LD_PRELOAD|LD_LIBRARY_PATH|BASH_ENV|ENV|PROMPT_COMMAND|"
                           r"NODE_OPTIONS|PYTHONSTARTUP|PYTHONPATH|MAVEN_OPTS|GRADLE_OPTS|JAVA_TOOL_OPTIONS)=")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SAFE_REDIRECT = re.compile(r"\d?>&\d(?![\w./-])|(?:\d|&)?>\s*/dev/null(?![\w./-])")
SEPARATORS = {"&&", "||", ";", "|"}
NO_FIX = re.compile(r"fix|format|write|update|snapshot|-u$", re.I)

GRADLE_TASK = re.compile(
    r"^(?::?[A-Za-z0-9_-]+)*:?(test|check|compileJava|compileTestJava|compileKotlin|compileTestKotlin|classes|"
    r"testClasses|dependencies|dependencyInsight|tasks|help|projects|properties|build|assemble|jar|bootJar|"
    r"integrationTest|verify)$")
GRADLE_VALUE_FLAGS = {"--tests", "-p", "--project-dir", "--max-workers"}
GRADLE_DENIED_FLAGS = {"-x", "--exclude-task", "-I", "--init-script", "-c", "--settings-file", "-b", "--build-file",
                       "--write-verification-metadata", "--write-locks", "--update-locks"}
MAVEN_GOALS = {"clean", "validate", "compile", "test-compile", "test", "package", "verify", "integration-test",
               "dependency:tree", "dependency:list", "help:effective-pom"}
MAVEN_VALUE_FLAGS = {"-pl", "--projects", "-f", "--file", "-T", "--threads", "-P", "--activate-profiles"}
MAVEN_DENIED_D = re.compile(r"^-D(skipTests|maven\.test\.skip|skip\.tests|test\.skip|maven\.test\.failure\.ignore)", re.I)
SCRIPT_NAME = re.compile(r"^(test|lint|typecheck|type-check|check|build|verify)([:-][\w:.-]+)?$")
DEFAULT_LEAD_OWNED = [".claude/**", "CLAUDE.md", "*/CLAUDE.md", "AGENTS.md", "*/AGENTS.md", ".github/workflows/**", ".gitlab-ci.yml",
                      "Jenkinsfile", ".circleci/**", "azure-pipelines.yml"]


class Denied(Exception):
    pass


def deny(reason):
    raise Denied(reason)


def project_root():
    return (os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).replace("\\", "/").rstrip("/")


def load_config():
    try:
        with open(os.path.join(project_root(), ".claude", "agent-guard.json"), encoding="utf-8") as f:
            cfg = json.load(f)
        return cfg if isinstance(cfg, dict) else {}
    except (OSError, ValueError):
        return {}


def log(entry):
    try:
        slug = re.sub(r"[^A-Za-z0-9._-]+", "-", project_root()).strip("-")[-120:] or "unknown"
        path = os.environ.get("AGENT_GUARD_LOG") or os.path.join(
            os.path.expanduser("~"), ".claude", "logs", "agent-guard", slug + ".jsonl")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        entry["ts"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
        entry["project"] = project_root()
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass


def check_git(args, qa):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C":
            i += 2
        elif args[i] in ("--no-pager", "--no-optional-locks"):
            i += 1
        else:
            deny(f"git option {args[i]} is not allowed")
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1:]
    for a in rest:
        if a.startswith("--output") or a in ("-O", "--open-files-in-pager", "--ext-diff"):
            deny(f"git argument {a} is not allowed")
    if sub in GIT_READ:
        return
    if sub == "branch":
        list_mode = "--list" in rest or "-l" in rest
        expect_value = False
        for a in rest:
            if expect_value:
                expect_value = False
                continue
            if a in GIT_BRANCH_WRITE_FLAGS:
                deny(f"git branch {a} changes branches")
            if a in GIT_BRANCH_VALUE_FLAGS:
                expect_value = a not in ("--list", "-l")
                continue
            if not a.startswith("-") and not list_mode:
                deny("git branch with a name creates a branch")
        return
    if sub == "worktree" and rest[:1] == ["list"]:
        return
    if sub == "stash" and rest[:1] == ["list"]:
        return
    if sub == "remote" and rest in ([], ["-v"]):
        return
    if sub == "config" and rest[:1] and rest[0] in ("--get", "--get-all", "--list", "-l"):
        return
    if qa and sub in ("checkout", "switch"):
        flags = [a for a in rest if a not in ("-q", "--quiet")]
        if len(flags) == 2 and flags[0] == "--detach" and not flags[1].startswith("-"):
            return
        deny(f"only 'git {sub} --detach <ref>' is allowed")
    deny(f"git {sub} is not allowed for this agent")


def check_gradle(args):
    i = 0
    while i < len(args):
        a = args[i]
        flag = a.split("=", 1)[0]
        if flag in GRADLE_DENIED_FLAGS:
            deny(f"Gradle option {flag} is not allowed (never exclude tests or change the build)")
        if a in GRADLE_VALUE_FLAGS:
            i += 2
            continue
        if not a.startswith("-") and not GRADLE_TASK.match(a):
            deny(f"Gradle task {a} is not allowed (test, check, compile and build tasks only)")
        i += 1


def check_maven(args):
    i = 0
    while i < len(args):
        a = args[i]
        if MAVEN_DENIED_D.match(a):
            deny(f"Maven property {a.split('=', 1)[0]} skips tests and is not allowed")
        if a in MAVEN_VALUE_FLAGS:
            i += 2
            continue
        if not a.startswith("-") and a not in MAVEN_GOALS:
            deny(f"Maven goal {a} is not allowed")
        i += 1


def check_js(tool, args):
    if not args:
        deny(f"bare '{tool}' is not allowed")
    sub, rest = args[0], args[1:]
    if sub in ("test", "t"):
        return
    if sub == "ci" and tool == "npm":
        return
    if sub == "install" and any(a in ("--frozen-lockfile", "--immutable", "--ci") for a in rest):
        return
    if sub in ("run", "run-script"):
        if rest and SCRIPT_NAME.match(rest[0]) and not NO_FIX.search(rest[0]):
            return
        deny(f"{tool} script {rest[0] if rest else ''} is not allowed")
    if tool in ("pnpm", "yarn", "bun") and SCRIPT_NAME.match(sub) and not NO_FIX.search(sub):
        return
    deny(f"'{tool} {sub}' is not allowed (test, ci/frozen install, run test|lint|typecheck|build)")


def check_python(args):
    if len(args) >= 2 and args[0] == "-m" and args[1] in ("pytest", "unittest", "mypy"):
        return
    if len(args) >= 3 and args[0] == "-I" and args[1] == "-m" and args[2] in ("pytest", "unittest", "mypy"):
        return
    deny("python is allowed only as 'python -m pytest|unittest|mypy' (add other commands to qaCommands)")


def check_segment(tokens, qa, cfg):
    while tokens and ASSIGNMENT.match(tokens[0]):
        if DANGEROUS_ENV.match(tokens[0]):
            deny(f"setting {tokens[0].split('=', 1)[0]} is not allowed")
        tokens = tokens[1:]
    if not tokens:
        return
    cmd, args = tokens[0], tokens[1:]
    base = os.path.basename(cmd.replace("\\", "/")).lower()
    if base.endswith(".exe") or base.endswith(".cmd") or base.endswith(".bat"):
        base = base.rsplit(".", 1)[0]
    if base == "export":
        for a in args:
            if DANGEROUS_ENV.match(a):
                deny(f"setting {a.split('=', 1)[0]} is not allowed")
        return
    if base == "find":
        for a in args:
            if a in FIND_WRITERS:
                deny(f"find {a} is not allowed")
        return
    if base in READ_COMMANDS:
        return
    if base == "git":
        return check_git(args, qa)
    if qa:
        if args in (["-version"], ["--version"], ["version"]) and base in (
                "java", "node", "python", "python3", "py", "go", "dotnet", "mvn", "mvnw", "gradle", "gradlew",
                "npm", "pnpm", "yarn", "bun", "cargo", "docker"):
            return
        for prefix in cfg.get("qaCommands") or []:
            try:
                p = shlex.split(prefix)
            except ValueError:
                continue
            if p and tokens[:len(p)] == p:
                return
        if base in ("gradlew", "gradle"):
            return check_gradle(args)
        if base in ("mvn", "mvnw"):
            return check_maven(args)
        if base in ("npm", "pnpm", "yarn", "bun"):
            return check_js(base, args)
        if base in ("python", "python3", "py"):
            return check_python(args)
        if base == "pytest":
            return
        if base == "go" and args[:1] and args[0] in ("test", "vet"):
            return
        if base == "cargo" and args[:1] and args[0] in ("test", "check", "build", "clippy") and "--fix" not in args:
            return
        if base == "dotnet" and args[:1] and args[0] in ("test", "build", "restore"):
            return
        if base == "make" and args and all(SCRIPT_NAME.match(a) and not NO_FIX.search(a) for a in args):
            return
        if base == "docker" and args[:1] and args[0] in ("ps", "info", "version", "images"):
            return
        if base == "unzip" and args[:1] == ["-l"]:
            return
    deny(f"command '{base}' is not on this agent's allowlist")


def check_bash(command, qa, cfg):
    if "`" in command or "$(" in command or "<(" in command or ">(" in command or "<<" in command:
        deny("command substitution, process substitution and heredocs are not allowed; use plain commands")
    for line in command.splitlines():
        line = SAFE_REDIRECT.sub(" ", line.rstrip("\\"))
        try:
            lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            tokens = list(lexer)
        except ValueError as e:
            deny(f"command could not be parsed ({e}); use plain commands")
        segment = []
        for t in tokens + [";"]:
            if t in SEPARATORS:
                check_segment(segment, qa, cfg)
                segment = []
            elif t and all(c in "();<>|&" for c in t):
                deny(f"'{t}' (redirection, subshell or background job) is not allowed; agents may not write files")
            else:
                segment.append(t)


def relative_path(path):
    p = path.replace("\\", "/")
    m = re.search(r"/\.claude/worktrees/[^/]+/(.*)$", p)
    if m:
        return m.group(1)
    root = project_root()
    if root and p.lower().startswith(root.lower() + "/"):
        return p[len(root) + 1:]
    return p


def lead_owned(rel, cfg):
    for pattern in DEFAULT_LEAD_OWNED + list(cfg.get("leadOwned") or []):
        pattern = pattern.replace("\\", "/")
        if fnmatch.fnmatchcase(rel, pattern) or (pattern.endswith("/**") and rel.startswith(pattern[:-2])):
            return pattern
    return None


def decide(agent, tool, tool_input, cfg):
    if agent in NO_WRITE and tool in WRITE_TOOLS:
        deny(f"{tool} is not allowed; this agent is read-only")
    if agent in READ_ONLY and tool in SHELL_TOOLS:
        deny(f"{tool} is not allowed; this agent is read-only")
    if agent in (REVIEWER | QA) and tool == "PowerShell":
        deny("PowerShell is not allowed; use Bash with allowlisted commands")
    if agent in (REVIEWER | QA) and tool == "Bash":
        check_bash(tool_input.get("command", ""), agent in QA, cfg)
    if agent in BUILDER and tool in WRITE_TOOLS:
        rel = relative_path(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        hit = lead_owned(rel, cfg)
        if hit:
            deny(f"{rel} is lead-owned ({hit}); report the change you need instead of making it")


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        log({"decision": "error", "reason": "unparseable hook input"})
        return
    agent = data.get("agent_type") or ""
    if agent not in NO_WRITE | BUILDER:
        return
    cfg = load_config()
    if cfg.get("globalGuard") == "project":
        return
    tool = data.get("tool_name", "")
    tool_input = data.get("tool_input") or {}
    detail = tool_input.get("command") or tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    try:
        decide(agent, tool, tool_input, cfg)
    except Denied as d:
        log({"agent": agent, "agent_id": data.get("agent_id"), "tool": tool, "decision": "deny",
             "reason": str(d), "input": detail[:300]})
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": f"[agent-guard] {agent}: {d}"}}))
        return
    except Exception as e:  # fail closed for a guarded agent
        log({"agent": agent, "tool": tool, "decision": "deny", "reason": f"guard error {e!r}", "input": detail[:300]})
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny",
            "permissionDecisionReason": f"[agent-guard] {agent}: guard error, denied"}}))
        return
    log({"agent": agent, "agent_id": data.get("agent_id"), "tool": tool, "decision": "pass", "input": detail[:300]})


if __name__ == "__main__":
    main()
