#!/usr/bin/env python3
"""
comfy_workflow.py — validate and run ComfyUI API-format workflows.

Why this exists: ComfyUI silently ignores unknown parameter names. Misspell one
and the node quietly uses its default, the job reports success, and you don't
find out until you're staring at a mesh that ignored half your settings. We lost
real hours to exactly that. `verify` catches it in about a second.

Commands:
    verify   Check every class_type and input name against the live /object_info.
    run      Submit a workflow, poll to completion, report outputs.
    inputs   Dump the accepted inputs for one node class (what --help wishes it was).

Examples:
    python comfy_workflow.py verify workflows/02_geometry_fast.json
    python comfy_workflow.py verify workflows/*.json --host 127.0.0.1:8188
    python comfy_workflow.py inputs Trellis2MeshRefinerMultiView
    python comfy_workflow.py run workflows/02_geometry_fast.json --set 10.seed=42

Stdlib only. No pip install needed.
"""

import argparse
import glob
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

DEFAULT_HOST = "127.0.0.1:8188"


# --------------------------------------------------------------------------- io
def api(host, path, payload=None, timeout=30):
    url = f"http://{host}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:2000]
        raise SystemExit(f"HTTP {e.code} from {url}\n{body}")
    except urllib.error.URLError as e:
        raise SystemExit(f"Cannot reach ComfyUI at {url}: {e.reason}\n"
                         f"Is it running? Try --host <ip>:<port>")


def load_object_info(host):
    return api(host, "/object_info")


# ----------------------------------------------------------------------- verify
def accepted_inputs(node_def):
    """Flatten required + optional input names for a node definition."""
    spec = node_def.get("input", {}) or {}
    names = set()
    for section in ("required", "optional", "hidden"):
        names.update((spec.get(section) or {}).keys())
    return names


def verify_workflow(path, oi):
    with open(path, encoding="utf-8") as f:
        wf = json.load(f)

    if not isinstance(wf, dict) or "nodes" in wf:
        return [f"{path}: this looks like UI format, not API format. "
                f"In ComfyUI use Workflow > Export (API) to get the right shape."]

    problems = []
    ids = set(wf.keys())

    for nid, node in wf.items():
        ct = node.get("class_type")
        if not ct:
            problems.append(f"node {nid}: missing class_type")
            continue
        if ct not in oi:
            problems.append(
                f"node {nid}: unknown class_type '{ct}' — custom node pack not installed?"
            )
            continue

        allowed = accepted_inputs(oi[ct])
        for k, v in (node.get("inputs") or {}).items():
            if k not in allowed:
                near = [a for a in allowed if a.lower().startswith(k.lower()[:4])]
                hint = f"  did you mean: {', '.join(sorted(near)[:3])}?" if near else ""
                problems.append(f"node {nid} ({ct}): '{k}' is not a valid input.{hint}")
            # Link references look like ["12", 0]
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], (str, int)):
                src = str(v[0])
                if src not in ids:
                    problems.append(
                        f"node {nid} ({ct}): input '{k}' links to node {src}, which doesn't exist"
                    )
    return problems


def cmd_verify(args):
    oi = load_object_info(args.host)
    print(f"ComfyUI at {args.host} knows {len(oi)} node classes.\n")

    paths = []
    for pat in args.workflows:
        paths.extend(sorted(glob.glob(pat)) or [pat])

    total = 0
    for path in paths:
        try:
            problems = verify_workflow(path, oi)
        except FileNotFoundError:
            print(f"  MISSING  {path}")
            total += 1
            continue
        except json.JSONDecodeError as e:
            print(f"  BAD JSON {path}: {e}")
            total += 1
            continue

        name = path.split("/")[-1]
        if problems:
            print(f"  FAIL  {name}")
            for p in problems:
                print(f"        {p}")
            total += len(problems)
        else:
            print(f"  ok    {name}")

    print()
    if total:
        print(f"{total} problem(s) found.")
        sys.exit(1)
    print("All workflows validate against this ComfyUI install.")


# ----------------------------------------------------------------------- inputs
def cmd_inputs(args):
    oi = load_object_info(args.host)
    if args.node not in oi:
        matches = [k for k in oi if args.node.lower() in k.lower()]
        print(f"'{args.node}' not found.")
        if matches:
            print("Close matches:")
            for m in sorted(matches)[:20]:
                print(f"  {m}")
        sys.exit(1)

    spec = oi[args.node].get("input", {}) or {}
    for section in ("required", "optional"):
        entries = spec.get(section) or {}
        if not entries:
            continue
        print(f"\n[{section}]")
        for k, v in entries.items():
            t = v[0] if isinstance(v, list) and v else "?"
            meta = v[1] if isinstance(v, list) and len(v) > 1 and isinstance(v[1], dict) else {}
            t_str = "|".join(map(str, t)) if isinstance(t, list) else str(t)
            if len(t_str) > 46:
                t_str = t_str[:43] + "..."
            default = f"  default={meta['default']}" if "default" in meta else ""
            print(f"  {k:42s} {t_str}{default}")
    print()


# -------------------------------------------------------------------------- run
def apply_overrides(wf, overrides):
    """--set 10.seed=42  ->  wf['10']['inputs']['seed'] = 42"""
    for ov in overrides or []:
        if "=" not in ov or "." not in ov.split("=")[0]:
            raise SystemExit(f"Bad --set '{ov}'. Expected NODE.param=value")
        target, raw = ov.split("=", 1)
        nid, key = target.split(".", 1)
        if nid not in wf:
            raise SystemExit(f"--set '{ov}': node {nid} not in workflow")
        try:
            val = json.loads(raw)          # numbers, bools, lists
        except json.JSONDecodeError:
            val = raw                      # bare string
        wf[nid].setdefault("inputs", {})[key] = val
        print(f"  set {nid}.{key} = {val!r}")


def cmd_run(args):
    with open(args.workflow, encoding="utf-8") as f:
        wf = json.load(f)

    apply_overrides(wf, args.set)

    if not args.skip_verify:
        problems = verify_workflow(args.workflow, load_object_info(args.host))
        if problems:
            print("Refusing to run — workflow has problems:")
            for p in problems:
                print(f"  {p}")
            sys.exit(1)

    client_id = str(uuid.uuid4())
    resp = api(args.host, "/prompt", {"prompt": wf, "client_id": client_id})
    pid = resp.get("prompt_id")
    if not pid:
        raise SystemExit(f"No prompt_id in response: {resp}")
    print(f"\nqueued  prompt_id={pid}")

    if args.no_wait:
        return

    started = time.time()
    last = ""
    while True:
        time.sleep(args.poll)
        hist = api(args.host, f"/history/{pid}")
        if pid in hist:
            entry = hist[pid]
            status = (entry.get("status") or {})
            elapsed = time.time() - started
            if status.get("status_str") == "error" or status.get("completed") is False:
                print(f"\nFAILED after {elapsed/60:.1f} min")
                for m in status.get("messages", []):
                    print(f"  {m}")
                sys.exit(1)
            print(f"\ndone in {elapsed/60:.1f} min")
            outs = entry.get("outputs") or {}
            if not outs:
                print("  (no output nodes reported — check the ComfyUI console)")
            for nid, out in outs.items():
                for kind, items in out.items():
                    if isinstance(items, list):
                        for it in items:
                            if isinstance(it, dict):
                                fn = it.get("filename") or it.get("path") or it
                                print(f"  node {nid} [{kind}]: {fn}")
            return

        # Not in history yet — report live progress.
        q = api(args.host, "/queue")
        running = len(q.get("queue_running", []))
        pending = len(q.get("queue_pending", []))
        msg = f"  running={running} pending={pending}  {(time.time()-started)/60:.1f} min"
        if msg != last:
            print(msg, end="\r", flush=True)
            last = msg


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default=DEFAULT_HOST, help=f"ComfyUI host:port (default {DEFAULT_HOST})")
    sub = p.add_subparsers(dest="cmd", required=True)

    v = sub.add_parser("verify", help="Validate API workflows against a live ComfyUI")
    v.add_argument("workflows", nargs="+")
    v.set_defaults(func=cmd_verify)

    i = sub.add_parser("inputs", help="Show accepted inputs for a node class")
    i.add_argument("node")
    i.set_defaults(func=cmd_inputs)

    r = sub.add_parser("run", help="Submit a workflow and poll to completion")
    r.add_argument("workflow")
    r.add_argument("--set", action="append", metavar="NODE.param=value",
                   help="Override an input; repeatable")
    r.add_argument("--poll", type=float, default=15.0, help="Seconds between polls")
    r.add_argument("--no-wait", action="store_true", help="Queue and exit")
    r.add_argument("--skip-verify", action="store_true", help="Don't validate first")
    r.set_defaults(func=cmd_run)

    args = p.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
