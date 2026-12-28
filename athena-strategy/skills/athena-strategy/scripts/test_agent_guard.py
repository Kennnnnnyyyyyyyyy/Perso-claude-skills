"""Decision matrix for the global agent guard (athena-strategy).

Usage: python -I test_agent_guard.py [path/to/agent_guard.py]
Defaults to ~/.claude/hooks/agent_guard.py. Uses throw-away project directories and log files;
never touches a real repository.
"""
import json
import os
import subprocess
import sys
import tempfile

GUARD = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.expanduser("~"), ".claude", "hooks", "agent_guard.py")

# (config, agent, tool, input, expected); config None = no .claude/agent-guard.json
CASES = [
    (None, "", "Bash", {"command": "rm -rf src"}, "none"),
    (None, "general-purpose", "Write", {"file_path": "{root}/x.txt"}, "none"),
    (None, "ts-independent-verifier", "Bash", {"command": "rm x"}, "none"),
    (None, "repo-search", "Bash", {"command": "ls"}, "deny"),
    (None, "repo-search", "Read", {"file_path": "{root}/README.md"}, "none"),
    (None, "spec-reader", "Write", {"file_path": "{root}/x.md"}, "deny"),
    (None, "callsite-tracer", "PowerShell", {"command": "dir"}, "deny"),
    (None, "Explore", "Edit", {"file_path": "{root}/a.py"}, "deny"),
    (None, "architecture-reviewer", "Bash", {"command": "git diff --stat main..HEAD && git log --oneline -5"}, "none"),
    (None, "architecture-reviewer", "Bash", {"command": "git commit -m x"}, "deny"),
    (None, "architecture-reviewer", "Bash", {"command": "echo x > f"}, "deny"),
    (None, "architecture-reviewer", "Bash", {"command": "echo x >/dev/null_foo"}, "deny"),
    (None, "architecture-reviewer", "Bash", {"command": "ls >/dev/null 2>&1"}, "none"),
    (None, "architecture-reviewer", "Bash", {"command": "npm test"}, "deny"),
    (None, "architecture-reviewer", "Bash", {"command": "git ls-files | xargs wc -l"}, "deny"),
    (None, "architecture-reviewer", "Bash", {"command": "echo $(id)"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "git rev-parse HEAD && git status --porcelain"}, "none"),
    (None, "qa-audit", "Bash", {"command": "git checkout --detach abc123"}, "none"),
    (None, "qa-audit", "Bash", {"command": "git checkout -- src/a.py"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "git reset --hard"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "npm ci && npm test -- --run"}, "none"),
    (None, "qa-audit", "Bash", {"command": "npm run test:unit"}, "none"),
    (None, "qa-audit", "Bash", {"command": "npm run lint:fix"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "npm install"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "pnpm install --frozen-lockfile && pnpm test"}, "none"),
    (None, "qa-audit", "Bash", {"command": "yarn install --immutable && yarn typecheck"}, "none"),
    (None, "qa-audit", "Bash", {"command": "npx vitest run"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "python -m pytest -q tests/unit"}, "none"),
    (None, "qa-audit", "Bash", {"command": "pytest -k smoke"}, "none"),
    (None, "qa-audit", "Bash", {"command": "python --version"}, "none"),
    (None, "qa-audit", "Bash", {"command": "python -c 'import os; os.remove(\"x\")'"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "python scripts/migrate.py"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "./gradlew test --tests '*Foo*' --console=plain"}, "none"),
    (None, "qa-audit", "Bash", {"command": "./gradlew test -x integrationTest"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "./gradlew spotlessApply"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "./mvnw -q -pl core verify"}, "none"),
    (None, "qa-audit", "Bash", {"command": "mvn test -DskipTests"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "mvn deploy"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "go test ./... && go vet ./..."}, "none"),
    (None, "qa-audit", "Bash", {"command": "go generate ./..."}, "deny"),
    (None, "qa-audit", "Bash", {"command": "cargo test --workspace"}, "none"),
    (None, "qa-audit", "Bash", {"command": "cargo clippy --fix"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "dotnet test MySln.sln"}, "none"),
    (None, "qa-audit", "Bash", {"command": "make test"}, "none"),
    (None, "qa-audit", "Bash", {"command": "make install"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "export JAVA_HOME=\"C:/jdk\" && export PATH=\"C:/jdk/bin:$PATH\" && ./gradlew check"}, "none"),
    (None, "qa-audit", "Bash", {"command": "NODE_OPTIONS=--require=evil.js npm test"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "sed -i s/a/b/ src/a.ts"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "rm -rf node_modules"}, "deny"),
    (None, "qa-audit", "Bash", {"command": "docker ps"}, "none"),
    (None, "qa-audit", "Write", {"file_path": "{wt}/src/a.ts"}, "deny"),
    (None, "module-builder", "Edit", {"file_path": "{wt}/src/orders/service.ts"}, "none"),
    (None, "module-builder", "Write", {"file_path": "{wt}/.claude/settings.json"}, "deny"),
    (None, "module-builder", "Write", {"file_path": "{wt}/CLAUDE.md"}, "deny"),
    (None, "module-builder", "Write", {"file_path": "{wt}/packages/api/CLAUDE.md"}, "deny"),
    (None, "module-builder", "Edit", {"file_path": "{wt}/.github/workflows/ci.yml"}, "deny"),
    (None, "module-builder", "Write", {"file_path": "{wt}/db/migrations/V2__x.sql"}, "none"),
    (None, "module-builder", "Bash", {"command": "npm test"}, "none"),
    # project configuration
    ({"leadOwned": ["db/migrations/**", "src/shared/**"]}, "module-builder", "Write", {"file_path": "{wt}/db/migrations/V2__x.sql"}, "deny"),
    ({"leadOwned": ["db/migrations/**", "src/shared/**"]}, "module-builder", "Edit", {"file_path": "{wt}\\src\\shared\\util.ts"}, "deny"),
    ({"leadOwned": ["db/migrations/**"]}, "module-builder", "Edit", {"file_path": "{wt}/src/orders/x.ts"}, "none"),
    ({"qaCommands": ["python -I tools/spec_lint.py"]}, "qa-audit", "Bash", {"command": "python -I tools/spec_lint.py"}, "none"),
    ({"qaCommands": ["python -I tools/spec_lint.py"]}, "qa-audit", "Bash", {"command": "python -I tools/gen.py"}, "deny"),
    ({"qaCommands": ["python -I tools/spec_lint.py"]}, "architecture-reviewer", "Bash", {"command": "python -I tools/spec_lint.py"}, "deny"),
    ({"globalGuard": "project"}, "qa-audit", "Bash", {"command": "rm -rf src"}, "none"),
    ({"globalGuard": "project"}, "repo-search", "Write", {"file_path": "{root}/x"}, "none"),
]


def run(root, wt, agent, tool, tool_input, log):
    ti = {k: (v.replace("{root}", root).replace("{wt}", wt) if isinstance(v, str) else v) for k, v in tool_input.items()}
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "cwd": wt}
    if agent:
        payload.update(agent_type=agent, agent_id="test")
    env = dict(os.environ, CLAUDE_PROJECT_DIR=root, AGENT_GUARD_LOG=log)
    p = subprocess.run([sys.executable, "-I", GUARD], input=json.dumps(payload), capture_output=True, text=True, env=env)
    if p.returncode != 0:
        return "error"
    out = p.stdout.strip()
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else "none"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fails = 0
    for cfg, agent, tool, tool_input, expected in CASES:
        root = tempfile.mkdtemp(prefix="guardtest-").replace("\\", "/")
        wt = root + "/.claude/worktrees/agent-x1"
        if cfg is not None:
            os.makedirs(root + "/.claude", exist_ok=True)
            with open(root + "/.claude/agent-guard.json", "w", encoding="utf-8") as f:
                json.dump(cfg, f)
        got = run(root, wt, agent, tool, tool_input, root + "/guard.jsonl")
        ok = got == expected
        fails += not ok
        what = (tool_input.get("command") or tool_input.get("file_path") or "").replace("{wt}", "<wt>").replace("{root}", "<root>")
        print(("PASS" if ok else "FAIL"), f"{agent or '<main>':22} {tool:10} exp={expected:4} got={got:5} {'cfg ' if cfg else ''}{what[:80]}")
    print(f"\n{len(CASES) - fails}/{len(CASES)} passed")
    sys.exit(1 if fails else 0)


main()
