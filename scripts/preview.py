"""Compose reviewed PRs over current dev without touching any checkout."""

import argparse
import graphlib
import json
from pathlib import Path
import re
import subprocess
import sys


def git(*args):
    result = subprocess.run(["git", *args], text=True, stdout=subprocess.PIPE)
    if result.returncode:
        raise ValueError(f"git {args[0]} failed\n{result.stdout.strip()}")
    return result.stdout.strip()


def sha(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{40}", value):
        raise ValueError(f"expected a full commit SHA, got {value!r}")
    return value


def order_checks(items):
    if not items:
        raise ValueError("select at least one PR")
    graph = graphlib.TopologicalSorter()
    for number, item in items.items():
        sha(item["head"])
        if not item["check"].strip() or not item["check"].isprintable():
            raise ValueError(f"missing manual check for #{number}")
        if item.get("state") == "confirmed":
            sha(item["preview"])
        elif item.get("state", "ready") != "ready":
            raise ValueError(f"#{number} is not ready")
        if not isinstance(item["requires"], list):
            raise ValueError(f"expected a dependency list for #{number}")
        parents = []
        for dependency in item["requires"]:
            if type(dependency) is int:
                if dependency not in items:
                    raise ValueError(f"#{number} needs missing PR #{dependency}")
                parents.append(dependency)
            else:
                sha(dependency)
        graph.add(number, *parents)
    return list(graph.static_order())


def remote_refs(refs):
    lines = git("ls-remote", "origin", *refs).splitlines()
    current = {name: rev for rev, name in (line.split() for line in lines)}
    for ref, expected in refs.items():
        if ref not in current or (expected and current[ref] != expected):
            raise ValueError(f"{ref} missing or changed. Review and refresh the batch.")
    return {ref: current[ref] for ref in refs}


def compose(base, items, order):
    tip = base
    for number in order:
        item = items[number]
        for dependency in item["requires"]:
            if isinstance(dependency, str):
                if git("merge-base", base, dependency) != dependency:
                    raise ValueError(f"#{number} needs {dependency} on dev")
        head = item["head"]
        common = git("merge-base", tip, head)
        if common == head:
            continue
        if common == tip:
            tip = head
            continue
        try:
            tree = git("merge-tree", "--write-tree", tip, head)
        except ValueError as error:
            raise ValueError(f"cannot integrate #{number}: {error}") from error
        tip = git("commit-tree", tree, "-p", tip, "-p", head,
                  "-m", f"Preview #{number} on {base} for manual testing only")
    git("diff", "--check", base, tip)
    return tip


def repository():
    origin = git("remote", "get-url", "origin")
    match = re.fullmatch(r"(?:https://github.com/|git@github.com:|ssh://git@github.com/)"
                         r"(matthis-k/phenix(?:-[\w.-]+)?)", origin.removesuffix(".git"))
    if not match or git("remote", "get-url", "--push", "--all", "origin") != origin:
        raise ValueError("expected one matching Phenix GitHub origin for fetch and push")
    return match[1]


def preview(plan, publish):
    app = plan["app"]
    if not re.fullmatch("[a-zA-Z0-9_-]+", app):
        raise ValueError("expected a simple flake app name")
    repo = repository()
    if repo != plan["repo"]:
        raise ValueError(f"plan is for a different repository than {repo}")
    items = {}
    for item in plan["prs"]:
        number = item["pr"]
        if type(number) is not int or number < 1 or number in items:
            raise ValueError(f"invalid or repeated PR {number}")
        items[number] = item
    order = order_checks(items)
    refs = {"refs/heads/dev": None}
    refs.update({f"refs/pull/{n}/head": item["head"] for n, item in items.items()})
    pinned = remote_refs(refs)
    git("fetch", "--no-tags", "--no-write-fetch-head", "--refmap=", "origin", *pinned.values())
    base = pinned["refs/heads/dev"]
    tip = compose(base, items, order)
    tree = git("rev-parse", f"{tip}^{{tree}}")
    print(f"{repo} dev {base}\npreview {tip}\ntree {tree}", flush=True)
    remote_refs(pinned)
    if publish and tree != sha(publish):
        raise ValueError("the combined tree changed since review")
    if tip not in pinned.values():
        ref = f"refs/heads/preview/{tip}"
        if not publish:
            print(f"Local only. Review the diff and rerun with --publish {tree} when authorized.")
            return
        git("push", f"--force-with-lease={ref}:", "origin", f"{tip}:{ref}")
        remote_refs({**pinned, ref: tip})
    print(f"\nenv PHENIX_DEV=0 nix run github:{repo}/{tip}#{app}\n")
    checks = [n for n in order if items[n].get("state") != "confirmed"]
    for index, number in enumerate(checks, 1):
        print(f"{index}. [ ] #{number} {items[number]['check']}")
    print("\nInputs")
    for number in order:
        print(f"#{number} {items[number]['head']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--publish", metavar="TREE", help="publish only this reviewed tree")
    args = parser.parse_args()
    try:
        preview(json.loads(args.plan.read_text()), args.publish)
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        sys.exit(f"Preview blocked: {error}")


if __name__ == "__main__":
    main()
