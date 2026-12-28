"""Which models actually ran, per agent, in one Claude Code session (read-only).

Usage: python -I model_usage.py <repo-root> <session-id>
Reads ~/.claude/projects/<slug>/<session-id>.jsonl and its subagents/ transcripts.
"""
import collections
import glob
import json
import os
import re
import sys


def scan(path):
    models, out_tokens, tools, advisor = collections.Counter(), collections.Counter(), collections.Counter(), []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            m = d.get("message") or {}
            if d.get("type") != "assistant" or not isinstance(m, dict):
                continue
            if m.get("model"):
                models[m["model"]] += 1
                out_tokens[m["model"]] += (m.get("usage") or {}).get("output_tokens", 0)
            for block in m.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    tools[block.get("name")] += 1
                elif block.get("type") == "server_tool_use" or "advis" in str(block.get("type", "")):
                    advisor.append(f"{block.get('type')}:{block.get('name', '')}")
    return models, out_tokens, tools, advisor


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    root, sid = sys.argv[1], sys.argv[2]
    slug = re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(root))
    base = os.path.join(os.path.expanduser("~"), ".claude", "projects", slug)
    rows = [("main session", os.path.join(base, sid + ".jsonl"))]
    for meta in sorted(glob.glob(os.path.join(base, sid, "subagents", "*.meta.json"))):
        info = json.load(open(meta, encoding="utf-8"))
        rows.append((info.get("agentType", "?"), meta[: -len(".meta.json")] + ".jsonl"))
    for name, path in rows:
        if not os.path.exists(path):
            print(f"{name:24} (no transcript at {path})")
            continue
        models, out_tokens, tools, advisor = scan(path)
        print(f"{name:24} models={dict(models)} out_tokens={dict(out_tokens)}")
        print(f"{'':24} tools={dict(tools)} advisor_calls={advisor or 'none'}")


main()
