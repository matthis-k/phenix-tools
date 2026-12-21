"""Read the manual verification queue from Phenix pull requests."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import subprocess
import sys

if __package__:
    from .preview import order_checks, repository, sha
else:
    from preview import order_checks, repository, sha


def pull_requests(repo):
    if not re.fullmatch(r"matthis-k/phenix(?:-[\w.-]+)?", repo):
        raise ValueError(f"unexpected repository {repo!r}")
    # JSON lines keep paginated responses separate even with multiline PR bodies.
    query = ('.[] | {repo: .base.repo.full_name, number, body, draft, '
             'head: .head.sha, source: .head.repo.full_name} | @json')
    result = subprocess.run(
        ["gh", "api", "--paginate", f"repos/{repo}/pulls?state=open&base=dev&per_page=100",
         "--jq", query], check=True, stdout=subprocess.PIPE, text=True)
    return [json.loads(line) for line in result.stdout.splitlines()]


def read_entry(pr):
    body = (pr["body"] or "").replace("\r\n", "\n")
    marker = "```phenix-check"
    if marker not in body:
        return None
    blocks = re.findall(r"^```phenix-check\n(.*?)\n```[ \t]*$", body, re.M | re.S)
    if body.count(marker) != 1 or len(blocks) != 1:
        raise ValueError("expected one phenix-check block")
    entry = json.loads(blocks[0])
    state = entry["state"]
    if state not in ("implementing", "ready", "awaiting", "confirmed", "failed", "blocked"):
        raise ValueError("unknown verification state")
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", entry["app"]):
        raise ValueError("invalid app name")
    if pr["source"] != pr["repo"] or pr["draft"]:
        raise ValueError("draft or external head, review separately")
    if sha(entry["head"]) != pr["head"]:
        raise ValueError("head changed, review before requeueing")
    if state in ("awaiting", "confirmed", "failed"):
        sha(entry["preview"])
    if state in ("blocked", "failed"):
        if not entry["reason"].strip() or not entry["reason"].isprintable():
            raise ValueError("expected a short reason")
    return entry


def batches(pulls, report):
    groups = defaultdict(dict)
    for pr in pulls:
        label = f"{pr['repo']}#{pr['number']}"
        try:
            entry = read_entry(pr)
            if entry is None:
                report(f"{label} untracked")
                continue
            group = f"{pr['repo']}#{entry['app']}"
            number = pr["number"]
            if entry["state"] in ("ready", "confirmed"):
                groups[group][number] = {
                    "pr": number, "head": entry["head"], "requires": entry["requires"],
                    "check": entry["check"], "state": entry["state"],
                    **({"preview": entry["preview"]} if entry["state"] == "confirmed" else {}),
                }
            if entry["state"] != "ready":
                detail = entry["reason"] if entry["state"] in ("failed", "blocked") else ""
                report(f"{label} {entry['state']} {detail}".rstrip())
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            report(f"{label} held: {error}")

    for group, items in groups.items():
        repo, app = group.split("#")
        selected = {}
        for number, item in items.items():
            if item["state"] != "ready":
                continue
            # Validate each closure independently so one broken stack cannot
            # hide unrelated checks. Never add just half a failed stack.
            try:
                closure = dependencies(number, items)
                order = order_checks(closure)
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                report(f"{repo}#{number} held: {error}")
                continue
            report(f"{repo}#{number} ready for {app}")
            for key in order:
                selected[key] = closure[key]
        if selected:
            yield group, {"repo": repo, "app": app, "prs": list(selected.values())}


def dependencies(number, items):
    pending = [number]
    closure = {}
    while pending:
        key = pending.pop()
        if key in closure:
            continue
        if key not in items:
            raise ValueError(f"needs #{key} ready or confirmed in the same app")
        item = items[key]
        closure[key] = item
        pending.extend(dep for dep in item["requires"] if type(dep) is int)
    return closure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", nargs="*", help="owner/repo names, default to the current checkout")
    parser.add_argument("--snapshot", type=Path, help="read a normalized array of open dev PRs")
    parser.add_argument("--plan", help="emit one JSON plan for owner/repo#app")
    args = parser.parse_args()
    try:
        if args.snapshot:
            if args.repos:
                parser.error("select either a snapshot or live repositories")
            pulls = json.loads(args.snapshot.read_text())
        else:
            repos = args.repos or ([args.plan.split("#")[0]] if args.plan else [repository()])
            pulls = [pr for repo in repos for pr in pull_requests(repo)]
        plans = dict(batches(pulls, lambda line: print(line, file=sys.stderr)))
        if args.plan:
            if args.plan not in plans:
                sys.exit(f"No ready batch for {args.plan}")
            print(json.dumps(plans[args.plan], indent=2))
        elif not plans:
            print("No ready checks.")
        else:
            for group, plan in plans.items():
                print(group, " ".join(f"#{item['pr']}" for item in plan["prs"]))
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError) as error:
        sys.exit(f"Cannot read verification queue: {error}")


if __name__ == "__main__":
    main()
