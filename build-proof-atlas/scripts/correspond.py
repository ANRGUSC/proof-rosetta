"""Inspect and replay mathematical correspondence for a source-bound Proof Rosetta project."""
import argparse
import json
from pathlib import Path
import sys

import atlas
import author_review as review
from correspondence import workflow, project


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("project", type=Path)
    cli.add_argument("claims", nargs="*")
    action = cli.add_mutually_exclusive_group()
    action.add_argument("--install", metavar="PACKAGE", help="Compile new controlled claims into a trusted existing Lake package")
    action.add_argument("--repair", action="store_true", help="Relock a kernel-separated controlled claim and regenerate affected drafts")
    action.add_argument("--packet", choices=["paper", "alternative", "lean"], help="Emit one blinded role only")
    cli.add_argument("--agent", metavar="PROGRAM", help="Explicit local JSON reader executable, started fresh for each role")
    cli.add_argument("--check", action="store_true", help="Run the pinned Lean toolchain in this trusted project")
    cli.add_argument("--smt", action="store_true", help="Also search using optional z3-solver")
    cli.add_argument("--save", action="store_true", help="Persist reports including any reader responses")
    args = cli.parse_args()
    root = args.project.resolve()
    if args.packet:
        p = review.read(root/"project.json", {})
        out = {}
        for claim in atlas.manuscript_claims(root, p):
            cid = claim["id"]
            if args.claims and cid not in args.claims:
                continue
            w = p.get("work", {}).get(cid, {})
            audit = atlas.current_statement_audit(root, cid, w)[0] if args.packet == "lean" else {}
            sources = review.exact_sources(root, w, audit)
            out[cid] = workflow.make_packets(root, p, claim, audit or {"expected": ""}, sources)[args.packet]
    else:
        if args.install:
            project.install(root, args.install, args.claims)
        if args.repair:
            if len(args.claims) != 1:
                cli.error("repair takes one root claim")
            from auto_prove import plan, execute
            args.claims = project.repair(root, args.claims[0], smt=args.smt)
            tasks = plan(root, args.claims)
            if tasks["tasks"]:
                draft = execute(tasks)
                path = workflow.directory(root, args.claims[0])
                path.mkdir(parents=True, exist_ok=True)
                target = path/(review.digest(draft)+".draft")
                atlas.atomic(target, json.dumps(draft, ensure_ascii=False, indent=2).encode())
                print(f"Regenerated drafts require the full proof audit: {target}", file=sys.stderr)
        out = workflow.audit_project(root, ids=args.claims, smt=args.smt,
                     command=[str(Path(args.agent).resolve(strict=True))] if args.agent else None,
                     check=args.check or args.repair or bool(args.install), save=args.save)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if args.check and not args.packet:
        for finding in out.values():
            if finding["binding"]["statement"]:
                workflow.enforce(finding)


if __name__ == "__main__":
    main()
