#!/usr/bin/env python3
"""agent_promote.py: publish the working branch (or one task branch) to production, and the sync of production into the
working branch (requirements/check-blocks.md sections 28-30 C36'/C42, 34 C48). Called by agent-promote.sh. Python 3.9 stdlib."""

import os
import glob
import json
import re
import shutil
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import agent_conf  # noqa: E402
import agent_nightly  # noqa: E402
import agent_state  # noqa: E402

WT_NAME = "agent_promote_wt_%d"


def run(cwd, *args, timeout=300):
    """(returncode, stdout, stderr) of git in cwd."""
    try:
        r = subprocess.run(["git", "-C", cwd] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           universal_newlines=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", str(exc)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def out(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def last_line(text):
    lines = [l for l in text.splitlines() if l.strip()]
    return lines[-1].strip() if lines else ""


def is_ancestor(root, a, b):
    return run(root, "merge-base", "--is-ancestor", a, b)[0] == 0


def current_branch(root):
    return run(root, "symbolic-ref", "-q", "--short", "HEAD")[1]


def dirty_rows(root):
    """[(XY, path)] of the tracked changes of the checkout other than agent_*.txt; see dirty()."""
    try:
        r = subprocess.run(["git", "-C", root, "status", "--porcelain", "-z", "--untracked-files=no"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return []
    entries = r.stdout.decode("utf-8", "replace").split("\0")
    rows, i = [], 0
    while i < len(entries):
        e = entries[i]
        i += 1
        if len(e) < 4:
            continue
        if e[0] in "RC" or e[1] in "RC":
            i += 1                                   # the source path of a rename or copy
        path = e[3:]
        if re.match(r"^agent_[^/]*\.txt$", path):
            continue
        rows.append((e[:2], path))
    return rows


def dirty(root):
    """The tracked changes of the checkout other than agent_*.txt (the board files); '' when none. Reads
    `status --porcelain -z` exactly: NUL-separated entries, a rename or copy carries its source as the next entry."""
    return ", ".join(path for _, path in dirty_rows(root)[:3])


def merge_in_progress(root):
    return run(root, "rev-parse", "-q", "--verify", "MERGE_HEAD")[0] == 0


def verify(root, quote, when, question=None, relayed=None, leader=None):
    """True when verify accepts; the typed minute is kept in verify.typed."""
    verify.typed = ""
    if leader:
        cmd = [os.path.join(HERE, "agent-owner-order.sh"), "verify", "--relayed-by-leader", leader, "--quote", quote]
    else:
        cmd = [os.path.join(HERE, "agent-owner-order.sh"), "verify", "--repo", relayed or root, "--quote", quote]
    if when:
        cmd += ["--time", when]
    if question:
        cmd += ["--question", question]
    cmd += ["--with-id", "1"]
    verify.prompt = ""
    verify.canon = ""
    verify.item = ""
    verify.by_ceo = False
    try:
        r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as exc:
        out("refused: the owner's words could not be verified (%s)" % exc)
        return False
    if r.returncode != 0:
        said = last_line(r.stdout) or last_line(r.stderr)
        out("refused: the owner's words were not verified%s" % (": " + said if said else ""))
        return False
    m = re.match(r"OWNER ORDER verified .+ (\d{4}-\d\d-\d\d \d\d:\d\d)\s*$", (r.stdout or "").split("\n", 1)[0])
    verify.typed = m.group(1) if m else ""
    ids = [l[8:].strip() for l in (r.stdout or "").split("\n") if l.startswith("prompt: ")]
    verify.prompt = ids[0] if ids else ""
    canon = [l[11:].strip() for l in (r.stdout or "").split("\n") if l.startswith("canonical: ")]
    verify.canon = canon[0] if canon else ""
    item = [l[6:].strip() for l in (r.stdout or "").split("\n") if l.startswith("item: ")]
    verify.item = item[0] if item else ""
    verify.by_ceo = "by: CEO order (owner words)" in (r.stdout or "").split("\n")
    return True


def words_line(label, rec):
    text = 'OWNER WORDS %s: "%s" (typed %s) read as: %s' % (label, rec["quote"], rec.get("typed") or "-", rec["means"])
    if rec.get("question"):
        text += ' | question: "%s"' % rec["question"]
    if rec.get("relayed_from"):
        text += " | relayed from %s" % rec["relayed_from"]
    if rec.get("relayed_by_leader"):
        text += " | relayed by Leader: %s" % rec["relayed_by_leader"]
    if rec.get("by_ceo"):
        text += " | by CEO order (owner words)"
    return text


def skip_line(rec):
    text = 'OWNER WORDS skip full run: "%s" (typed %s)' % (rec["quote"], rec.get("typed") or "-")
    if rec.get("question"):
        text += ' | question: "%s"' % rec["question"]
    if rec.get("relayed_from"):
        text += " | relayed from %s" % rec["relayed_from"]
    if rec.get("relayed_by_leader"):
        text += " | relayed by Leader: %s" % rec["relayed_by_leader"]
    if rec.get("by_ceo"):
        text += " | by CEO order (owner words)"
    return text


def store_record(root, label, prod, sha, rec, skip=None, kind="publish"):
    """R4: one line in the main repo's agent_state.txt for the words that moved production (after a successful push);
    SKIP (outdated-no-block): the owner's words that skipped the full run are stored with it."""
    text = words_line("%s %s -> %s %s" % (kind, label, prod, sha[:7]), rec)
    if skip:
        text += " | " + skip_line(skip)
    saved = sys.stdout
    sys.stdout = open(os.devnull, "w")
    try:
        agent_state.add(root, agent_state.now_of(None), [text], False)
    except Exception as exc:
        sys.stdout = saved
        out("warning: the publish record was not stored: %s" % exc)
    finally:
        sys.stdout = saved


def fetch(root):
    return run(root, "fetch", "-q", "origin", timeout=120)[0] == 0


def checked_out(root, prod):
    """The path of the worktree that has the local production branch checked out, else ''."""
    path = ""
    for line in run(root, "worktree", "list", "--porcelain")[1].splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line == "branch refs/heads/" + prod:
            return path
    return ""


def follow_local(root, prod, sha):
    """The local production ref follows the pushed commit: fast-forward only, never backward (P3); a ref checked out
    in a worktree is left alone."""
    if run(root, "rev-parse", "--verify", "-q", "refs/heads/" + prod)[0] != 0:
        return
    rc, text, _ = run(root, "worktree", "list", "--porcelain")
    if "branch refs/heads/%s" % prod in text.splitlines():
        return
    if not is_ancestor(root, "refs/heads/" + prod, sha):
        out("local %s not moved: not a fast-forward" % prod)
        return
    run(root, "update-ref", "refs/heads/" + prod, sha)


def release(cwd):
    """Run the release build when the repo has one. Returns 0, or the build's failing code."""
    script = os.path.join(cwd, "bin", "agent-release.sh")
    if not os.path.exists(script):
        out("release: no release build in this repo")
        return 0
    r = subprocess.run([script, "--push"], cwd=cwd, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        out("release: bin/agent-release.sh --push failed (exit %d)" % r.returncode)
        return r.returncode
    out("release: ran bin/agent-release.sh --push")
    return 0


VERSION_FILE = ".claude-plugin/plugin.json"
VERSION_KEY = re.compile(r'("version"\s*:\s*")([0-9]+(?:\.[0-9]+)*)(")')


def version_at(root, ref):
    """The plugin.json version at a ref as a tuple of ints, else None."""
    rc, text, _ = run(root, "show", "%s:%s" % (ref, VERSION_FILE))
    try:
        value = json.loads(text)["version"] if rc == 0 else None      # the top-level key, never a nested one
    except (ValueError, KeyError, TypeError):
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]+(\.[0-9]+)*", value):
        return None
    return tuple(int(x) for x in value.split("."))


def pad(v):
    """A version tuple padded to four parts, so 1.2 and 1.2.0 compare equal."""
    return tuple(v) + (0,) * (4 - len(v))


def bump_version(root, wt):
    """promote-auto-bump (approval-scope rule 8): in the plugin repo (it has bin/agent-release.sh), when the merged tree's
    plugin.json version is not above the release branch tip, commit the patch bump in the worktree. True on error."""
    if not os.path.exists(os.path.join(wt, "bin", "agent-release.sh")):
        return False
    path = os.path.join(wt, VERSION_FILE)
    cur = version_at(wt, "HEAD")
    if not os.path.exists(path):
        return False
    if cur is None:
        out("refused: no readable top-level version in %s of the merged tree; nothing pushed" % VERSION_FILE)
        return True
    tips = [v for v in (version_at(root, r) for r in ("refs/remotes/origin/release", "refs/heads/release")) if v]
    if not tips or pad(cur) > max(pad(t) for t in tips):
        return False
    top = max(tips + [cur], key=pad)
    new = top[:-1] + (top[-1] + 1,)            # X.Y, X.Y.Z, X.Y.Z.W: the last part goes up, as agent_release reads them
    want = ".".join(map(str, new))
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    text2 = VERSION_KEY.sub(lambda m: m.group(1) + want + m.group(3), text, count=1)
    try:
        got = json.loads(text2)["version"]
    except (ValueError, KeyError, TypeError):
        out("refused: the version bump is not valid JSON in %s; nothing committed or pushed" % VERSION_FILE)
        return True
    if got != want:
        out("refused: the version bump gives %s, not %s in %s; nothing committed or pushed" % (got, want, VERSION_FILE))
        return True
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text2)
    rc, _, se = run(wt, "commit", "-q", "-m", "Release %s: version bump only" % want, "--", VERSION_FILE)
    if rc != 0:
        out("refused: the version bump commit failed: %s" % last_line(se))
        return True
    out("promote: bumped version %s -> %s" % (".".join(map(str, cur)), ".".join(map(str, new))))
    return False


def remove_worktree(root, wt):
    run(root, "worktree", "remove", "--force", wt)
    if os.path.exists(wt):
        shutil.rmtree(wt, ignore_errors=True)
    run(root, "worktree", "prune")


def own_worktree(root):
    """The path of this run's short-lived worktree (P6), free to be made."""
    wt = os.path.join(agent_nightly.common_dir(root), WT_NAME % os.getpid())
    if os.path.exists(wt):
        remove_worktree(root, wt)
    return wt


def remove_stale(root):
    """F14: leftover agent_promote_wt_<pid> worktrees of runs that are dead."""
    gitdir = agent_nightly.common_dir(root)
    for path in glob.glob(os.path.join(gitdir, "agent_promote_wt_*")):
        m = re.match(r"^agent_promote_wt_(\d+)$", os.path.basename(path))
        if m and not agent_nightly.pid_alive(m.group(1)):
            remove_worktree(root, path)


def release_not_run(prod, where):
    out("release: not run: local %s is checked out in %s; switch that checkout to the working branch "
        "(section 33 of requirements/check-blocks.md), then run bin/agent-release.sh --push" % (prod, where))


def release_at(root, prod, sha):
    """The release build in a short-lived worktree at the published commit (F9), never the main checkout's HEAD.
    Local production checked out -> the G6 line, not run, 1."""
    where = checked_out(root, prod)
    if where:
        release_not_run(prod, where)
        return 1
    wt = own_worktree(root)
    rc, _, se = run(root, "worktree", "add", "-q", "--detach", wt, sha)
    if rc != 0:
        out("release: not run: could not make the short-lived worktree: %s" % last_line(se))
        return 1
    try:
        return release(wt)
    finally:
        remove_worktree(root, wt)


# ------------------------------------------------------------------ paired publish (child-repo behaviour 5)

def paired_plans(root, given):
    """({child: plan}, '') when the --paired values fit the repo's children, else ({}, the one refusal line)."""
    import agent_child
    bad = agent_child.problems(root)
    if bad:
        return {}, "refused: " + bad[0]
    kids = agent_child.children(root)
    names = [n for n, _ in kids]
    if given and not kids:
        return {}, "refused: --paired given, but %s has no child repo (nothing to pair)" % os.path.basename(root)
    plans = {}
    for item in given or []:
        name, sep, plan = item.partition(":")
        name, plan = name.strip(), plan.strip()
        if name not in names:
            return {}, "refused: --paired names %s, which is not a child repo of %s (children: %s)" % (
                name or "nothing", os.path.basename(root), ", ".join(names))
        if not plan:
            return {}, "refused: --paired \"%s\" has an empty plan" % name
        if re.match(r"none\b", plan) and not re.fullmatch(r"none\s*\(\s*\S[^)]*\)", plan):
            return {}, "refused: --paired \"%s: none\" needs a reason: none (<why>)" % name
        if name in plans:
            return {}, "refused: --paired names %s twice" % name
        plans[name] = plan
    for name in names:
        if name not in plans:
            return {}, ('refused: promote: %s has child repo %s: add --paired "%s: <plan>" (its re-vendor deploy) '
                        'or --paired "%s: none (<why>)"' % (os.path.basename(root), name, name, name))
    return plans, ""


def child_lines(root, plans):
    """The CHILD TASK lines, one per child in file order."""
    import agent_child
    lines = []
    for name, path in agent_child.children(root):
        plan = plans.get(name, "")
        if re.match(r"none\b", plan):
            lines.append("CHILD TASK %s: %s" % (name, plan))
        else:
            lines.append('CHILD TASK %s: cd %s && agent-file.sh todo add "%s-paired-%s" big "%s" <est>'
                         % (name, path, name, PUBLISHED["sha"], plan.replace('"', "'")))
    return lines


PUBLISHED = {"sha": ""}          # the short sha of what a publish or direct merge pushed; reset at the start of main()


# ------------------------------------------------------------------ sync (C48)

def union_resolve(root, wb):
    """release-sync-rerun E: a merge in conflict where every conflicted path matches the repo fact sync_union and is
    text (both sides there): each is resolved with git merge-file --union (the working branch's lines first), and the
    merge is committed with git's default message. The resolved paths, or [] (nothing changed: the caller aborts)."""
    import agent_level
    union = agent_nightly.sync_union_globs(run(root, "show", "refs/heads/%s:agent_repo.conf" % wb)[1])
    if not union:
        return []
    rc, raw, _ = run(root, "ls-files", "-u", "-z")
    stages = {}
    for item in (raw or "").split("\0"):
        if "\t" in item:
            meta, path = item.split("\t", 1)
            mode, sha, stage = meta.split()
            stages.setdefault(path, {})[stage] = (mode, sha)
    if rc != 0 or not stages:
        return []
    results = {}
    for path, st in stages.items():
        if agent_level.first_glob(union, path) is None or "2" not in st or "3" not in st:
            return []
        if not (st["2"][0] == st["3"][0] and st["2"][0] in agent_nightly.REGULAR_MODES) or \
                ("1" in st and st["1"][0] not in agent_nightly.REGULAR_MODES):
            return []
        body = agent_nightly.merged_bytes(root, st["2"][1], st["1"][1] if "1" in st else "", st["3"][1], True)
        if body is None:
            return []
        results[path] = body
    for path, body in results.items():
        with open(os.path.join(root, path), "wb") as fh:
            fh.write(body)
        if run(root, "add", "--", path)[0] != 0:
            return []
    if run(root, "commit", "--no-edit", "--no-verify")[0] != 0:
        return []
    return sorted(results)


def merge_production_in(root, wb, prod):
    """Merge origin/<prod> into the working branch in the main checkout and push it. ('merged', short) | ('in', '')
    | ('waits', why) | ('conflict', why). Nothing is pushed on anything but 'merged'."""
    ref = "origin/" + prod
    if run(root, "rev-parse", "--verify", "-q", "refs/remotes/%s^{commit}" % ref)[0] != 0:
        return "waits", "no %s to merge" % ref
    if run(root, "rev-parse", "--verify", "-q", "refs/heads/%s^{commit}" % wb)[0] != 0:
        return "waits", "no branch %s" % wb
    if is_ancestor(root, ref, "refs/heads/" + wb):
        return "in", ""
    cur = current_branch(root)
    if cur != wb:
        return "waits", "the main checkout is on %s, not on %s" % (cur or "no branch", wb)
    if merge_in_progress(root):
        return "waits", "a merge is in progress in %s (not started by this run)" % root
    rows = dirty_rows(root)
    if rows:                    # an edit the merge does not touch stays (git keeps it); a staged one or an overlap waits
        _, so, _ = run(root, "diff", "--name-only", "refs/heads/%s...%s" % (wb, ref))
        changed = set(so.splitlines())
        hit = [path for xy, path in rows if xy[0] != " " or path in changed]
        if hit:
            return "waits", "the main checkout has changes the merge of %s would touch (%s)" % (ref, ", ".join(hit[:3]))
    rc, so, se = run(root, "merge", "--no-edit", ref)
    union = []
    if rc != 0:
        union = union_resolve(root, wb)
        if not union:
            run(root, "merge", "--abort")
            return "conflict", "merging %s into %s conflicts; merge aborted, nothing pushed" % (ref, wb)
    short = run(root, "rev-parse", "--short=7", "HEAD")[1]
    if union:
        short += "; union of " + ", ".join(union)
    rc, _, se = run(root, "push", "-q", "origin", wb, timeout=300)
    if rc != 0:
        return "waits", "merged locally (%s) but the push of %s failed: %s" % (short, wb, last_line(se))
    return "merged", short


def sync(root, wb, prod):
    """The C48 sync; returns (exit code, result kind)."""
    fetch(root)
    kind, info = merge_production_in(root, wb, prod)
    sync.why = info
    if kind == "merged":
        out("sync: %s merged into %s (%s)" % (prod, wb, info))
        return 0, kind
    if kind == "in":
        out("sync: %s already has %s" % (wb, prod))
        return 0, kind
    out("sync waits: %s" % info)
    return (1 if kind == "conflict" else 0), kind


# ------------------------------------------------------------------ publish (C36')

SKIP_COMMAND = "promote-skip-full-run"
SKIP_MEANS = "skip the full run for this one publish"


def skip_claim(root, skipped, dry, tip):
    """approval-verify A1-A3 for the skip words: their own prompt, tied to this one action."""
    import agent_checks
    agent_checks.verify_owner.prompt, agent_checks.verify_owner.canon, agent_checks.verify_owner.item = skipped["ids"]
    agent_checks.claim_approval({"root": root, "now": agent_state.now_of(None)}, "", SKIP_COMMAND, tip,   # the task is the tip: one commit
                                skipped["quote"], skipped["typed"], SKIP_MEANS, None, dry=dry)   # the key is the prompt alone; when the verify found an item (numbered answer), the key is that item


def bump_working(root, wb, tip):
    """promote-full-bump: in the plugin repo, when the working branch tip's version is not above the release branch, commit
    the patch bump on top of the tip in a short-lived worktree, push it to the working branch, move the local branch.
    Returns the sha to publish (the tip itself when no bump is due), or '' when refused (nothing pushed)."""
    if not os.path.exists(os.path.join(root, "bin", "agent-release.sh")):
        return tip
    wt = own_worktree(root)
    rc, _, se = run(root, "worktree", "add", "-q", "--detach", wt, tip)
    if rc != 0:
        out("refused: could not make the short-lived worktree: %s" % last_line(se))
        return ""
    try:
        if bump_version(root, wt):
            return ""
        sha = run(wt, "rev-parse", "HEAD")[1]
        if sha == tip:
            return tip
        rc, _, se = run(wt, "push", "origin", "%s:refs/heads/%s" % (sha, wb), timeout=300)
        if rc != 0:
            out("refused: the push of the version bump to origin/%s failed: %s" % (wb, last_line(se)))
            return ""
    finally:
        remove_worktree(root, wt)
    if current_branch(root) == wb:
        rc, _, se = run(root, "merge", "--ff-only", "-q", sha)
        if rc != 0:
            out("warning: local %s not moved to the bump commit: %s" % (wb, last_line(se)))
    else:
        run(root, "update-ref", "refs/heads/" + wb, sha, tip)
    return sha


def publish(root, wb, prod, quote, when, means, question=None, relayed=None, leader=None, skip=None,
            skip_when=None, skip_question=None, skip_relayed=None):
    if not verify(root, quote, when, question, relayed, leader):
        return 1
    import agent_checks
    question = question or verify.canon or None     # owner-order-multi: the item text the verify found
    agent_checks.verify_owner.prompt = verify.prompt
    agent_checks.verify_owner.canon = verify.canon
    agent_checks.verify_owner.item = verify.item
    claim = lambda dry: agent_checks.claim_approval({"root": root, "now": agent_state.now_of(None)}, "", "promote", "-",
                                                    quote, verify.typed, means, question, dry=dry)
    try:                       # approval-verify A1-A3: one verified quote, one action; written after the push
        claim(True)
    except agent_checks.Refuse as exc:
        out("refused: %s" % exc)
        return 1
    rec = {"quote": quote, "means": means, "typed": verify.typed, "question": question, "relayed_from": relayed,
           "relayed_by_leader": leader}
    if verify.by_ceo:
        rec["by_ceo"] = True
    out(words_line("publish " + wb, rec))
    rc, kind = sync(root, wb, prod)
    ref = "refs/remotes/origin/" + prod
    if kind not in ("in", "merged"):                # release-sync-rerun E: after a sync the publish asks --release-ok below
        if run(root, "rev-parse", "--verify", "-q", ref + "^{commit}")[0] == 0 \
                and not is_ancestor(root, ref, "refs/heads/" + wb):
            short = ref[len("refs/remotes/"):]
            out("refused: %s is not in %s: run agent-promote.sh --sync (it merges %s into %s)%s"
                % (short, wb, short, wb, ("; the sync said: " + sync.why) if sync.why else ""))
        else:
            out("refused: the sync did not finish; run agent-promote.sh --sync, then publish again%s"
                % (" (" + sync.why + ")" if sync.why else ""))
        return 1
    tip = run(root, "rev-parse", "refs/heads/" + wb)[1]          # the sha release_ok checks, and the one pushed (F8)
    skipped = None
    if agent_nightly.release_ok(root) != 0:
        if skip:                  # outdated-no-block: his own separate verified words skip the full run, once
            mine = (verify.typed, verify.prompt, verify.canon, verify.item)
            if skip_relayed:      # skip-quote-time: his skip words may come from another repo than the publish words
                ok = verify(root, skip, skip_when, skip_question, skip_relayed, None)
            else:                 # without the own flags: as before (time only for a Leader relay, the publish source)
                ok = verify(root, skip, skip_when or (when if leader else None), skip_question, relayed, leader)
            if not ok:
                return 1
            skipped = {"quote": skip, "typed": verify.typed, "ids": (verify.prompt, verify.canon, verify.item),
                       "question": skip_question or verify.canon or None,
                       "relayed_from": skip_relayed or relayed, "relayed_by_leader": None if skip_relayed else leader,
                       "by_ceo": verify.by_ceo}
            import agent_owner_order as oo
            same = (mine[1] and mine[1] == verify.prompt) or oo.normalise(skip) == oo.normalise(quote)
            verify.typed, verify.prompt, verify.canon, verify.item = mine
            if same:                # one prompt, one action: the skip words are a prompt of their own
                out("refused: the skip words are the same owner prompt as the publish words; he must say them separately")
                return 1
            try:
                skip_claim(root, skipped, True, tip)
            except agent_checks.Refuse as exc:
                out("refused: %s" % exc)
                return 1
            out(skip_line(skipped))
        else:
            import agent_release_bar
            what = ("the related tests of what changed since the last release are not all green" if
                    not agent_release_bar.full_run_on(root) else "the last nightly is not green")
            out("refused: %s%s on the tip of %s" % (
                "production moved on (merged in by the sync above) and " if kind == "merged" else "", what, wb))
            return 1
    checked = tip                                  # the commit the nightly and the skip words were about
    tip = bump_working(root, wb, tip)              # promote-full-bump: the plugin repo's patch bump, on both branches
    if not tip:
        return 1
    rc, _, se = run(root, "push", "origin", "%s:refs/heads/%s" % (tip, prod), timeout=300)
    if rc != 0:
        out("refused: the push to origin/%s failed: %s" % (prod, last_line(se)))
        return 1
    try:
        agent_checks.verify_owner.prompt = verify.prompt
        agent_checks.verify_owner.canon = verify.canon
        agent_checks.verify_owner.item = verify.item
        claim(False)
    except agent_checks.Refuse as exc:
        out("warning: the approval claim was not stored: %s" % exc)
    if skipped:
        try:
            skip_claim(root, skipped, False, checked)
        except agent_checks.Refuse as exc:
            out("warning: the approval claim of the skip words was not stored: %s" % exc)
    store_record(root, wb, prod, tip, rec, skipped)
    follow_local(root, prod, tip)
    subject = run(root, "log", "-1", "--format=%s", tip)[1]
    out("promote: %s -> %s (%s)" % (prod, tip[:7], subject))
    out(agent_conf.deploy_line(prod, agent_conf.deploy_branch(root)))
    PUBLISHED["sha"] = tip[:7]
    return release_at(root, prod, tip)


# ------------------------------------------------------------------ the direct path (C42)

def todo_fields(root, task):
    """The fields of the task's line in the main repo's agent_todo.txt, else None."""
    try:
        with open(os.path.join(root, "agent_todo.txt"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                f = [x.strip() for x in line.rstrip("\n").split(" | ")]
                if f and f[0] == task:
                    return f
    except OSError:
        pass
    return None


def stored_words(root, task):
    """The task's publish record (quote and means), else None; an old flat record does not count (section 53 A6)."""
    try:
        with open(os.path.join(agent_nightly.common_dir(root), "agent_owner_words.json")) as fh:
            e = json.load(fh).get(task)
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    rec = e.get("publish") if isinstance(e, dict) else None
    ok = isinstance(rec, dict) and rec.get("quote") and rec.get("means") and rec.get("verified") is not False
    return rec if ok else None


def task_worktrees(root, task):
    """The paths in the main repo's agent_worktree.txt for the task (line: path | task | ...)."""
    paths = []
    try:
        with open(os.path.join(root, "agent_worktree.txt"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                f = [x.strip() for x in line.rstrip("\n").split(" | ")]
                if len(f) >= 2 and f[1] == task and f[0] and f[0] not in paths:
                    paths.append(f[0])
    except OSError:
        pass
    return paths


def this_host():
    return os.environ.get("AGENT_FAKE_HOST") or socket.gethostname().split(".")[0]


def task_machine(root, task):
    """(machine, path) of the todo line's field ` | on <machine> <path>`, else ('', '')."""
    for x in todo_fields(root, task) or []:
        m = re.match(r"on (\S+)(?: (.*))?$", x)
        if m:
            return m.group(1), (m.group(2) or "").strip()
    return "", ""


def gather(root, task):
    """W-1: the task's CHECK lines from its worktree(s) into the main repo, before the gate. A path that is gone or
    on another machine is skipped."""
    machine, there = task_machine(root, task)
    if machine and machine != this_host():
        paths = [there] if there else task_worktrees(root, task)
        for path in paths:
            out("gather: skipped %s: on another machine" % path)
        return
    for path in task_worktrees(root, task):
        if not os.path.isdir(path):
            out("gather: skipped %s: missing" % path)
            continue
        try:
            subprocess.run([os.path.join(HERE, "agent-file.sh"), "checks", "gather", task, "--dir", path], cwd=root,
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
        except (OSError, subprocess.SubprocessError):
            pass


def gate(root, task, branch, prod, results=None):
    """F1: the gate on a detached scratch worktree of origin/<branch>. True when it passes."""
    wt = own_worktree(root)
    rc, _, se = run(root, "worktree", "add", "-q", "--detach", wt, "origin/" + branch)
    if rc != 0:
        out("refused: could not make the scratch worktree for the gate: %s" % last_line(se))
        return False
    cmd = [os.path.join(HERE, "agent-file.sh"), "checks", "gate", task, "--dir", wt,
           "--base", "origin/" + prod, "--branch", branch]
    if results:
        cmd += ["--results", results]
    try:
        try:
            r = subprocess.run(cmd, cwd=root, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=1800)
        except (OSError, subprocess.SubprocessError) as exc:
            out("refused: the gate could not run: %s" % exc)
            return False
        text = (r.stdout.strip() + "\n" + r.stderr.strip()).strip()
        if r.returncode != 0 or "GATE REFUSED" in r.stdout:
            out(text if text else "GATE REFUSED %s: the gate failed (exit %d)" % (task, r.returncode))
            return False
        return True
    finally:
        remove_worktree(root, wt)


def direct(root, wb, prod, task, branch, results=None):
    fields = todo_fields(root, task)
    if fields is None or "target production" not in fields:
        out("refused: %s is not a production task (todo add --target production)" % task)
        return 1
    words = stored_words(root, task)
    if not words:
        out("refused: no owner words stored for %s" % task)
        return 1
    out(words_line("publish", words))
    fetch(root)
    for ref in ("origin/" + prod, "origin/" + branch):
        if run(root, "rev-parse", "--verify", "-q", "refs/remotes/%s^{commit}" % ref)[0] != 0:
            out("refused: %s does not exist (is the branch pushed?)" % ref)
            return 1
    own = set(run(root, "rev-list", "origin/" + branch, "^origin/" + prod)[1].split())
    if not own:
        out("refused: nothing to publish: %s has no commit on top of %s" % (branch, prod))
        return 1
    shared = own & set(run(root, "rev-list", "refs/heads/" + wb, "^origin/" + prod)[1].split())
    if shared:
        out("%s carries commits of %s that are not in %s: branch it from %s" % (branch, wb, prod, prod))
        return 1
    gather(root, task)
    if not gate(root, task, branch, prod, results):
        return 1
    wt = own_worktree(root)
    rc, _, se = run(root, "worktree", "add", "-q", "--detach", wt, "origin/" + prod)
    if rc != 0:
        out("refused: could not make the short-lived worktree: %s" % last_line(se))
        return 1
    try:
        rc, _, _ = run(wt, "merge", "--no-ff", "origin/" + branch, "-m", "Merge %s (W8)" % task)
        if rc != 0:
            run(wt, "merge", "--abort")
            out("refused: origin/%s does not merge into origin/%s without a conflict; merge aborted, nothing pushed"
                % (branch, prod))
            return 1
        if bump_version(root, wt):
            return 1
        sha = run(wt, "rev-parse", "HEAD")[1]
        rc, _, se = run(wt, "push", "origin", "HEAD:refs/heads/" + prod, timeout=300)
        if rc != 0:
            out("refused: the push to origin/%s failed: %s" % (prod, last_line(se)))
            return 1
        store_record(root, task, prod, sha, words)
        out("promote: %s -> %s (%s)" % (task, prod, sha[:7]))
        out(agent_conf.deploy_line(prod, agent_conf.deploy_branch(root)))
        PUBLISHED["sha"] = sha[:7]
        follow_local(root, prod, sha)
        where = checked_out(root, prod)
        if where:
            release_not_run(prod, where)
            code = 1
        else:
            code = release(wt)
    finally:
        remove_worktree(root, wt)
    # production merged back into the working branch, in the main checkout
    kind, info = merge_production_in(root, wb, prod)
    if kind in ("merged", "in"):
        out("merged back: %s -> %s" % (prod, wb))
    else:
        out("merge back waits: %s" % info)
    return code


# ------------------------------------------------------------------ the deploy branch (deploy-branch)

def target_refusal(prod, dep, target):
    """The refusal line when a task's --target is not the prerelease branch, else ''. No task ever merges straight
    into the deploy branch (deploy-branch rule 4)."""
    if target is None or target == prod:
        return ""
    if target == dep:
        return "refused: tasks never merge into the deploy branch (%s); target the prerelease branch (%s)" % (dep, prod)
    return "refused: the target is the prerelease branch (%s), not %s" % (prod, target)


def deploy(root, pre, dep, quote, when, means, question=None, relayed=None, leader=None):
    """Merge origin/<prerelease> into origin/<deploy> on the owner's verified yes: a fast-forward when it is one, else a
    merge commit made in a short-lived worktree; pushed without force. Nothing is changed on any refusal."""
    if pre == dep:
        out("nothing to deploy: %s is both the prerelease and the deploy branch" % pre)
        return 0
    if not verify(root, quote, when, question, relayed, leader):
        return 1
    import agent_checks
    question = question or verify.canon or None
    agent_checks.verify_owner.prompt = verify.prompt
    agent_checks.verify_owner.canon = verify.canon
    agent_checks.verify_owner.item = verify.item
    claim = lambda dry: agent_checks.claim_approval({"root": root, "now": agent_state.now_of(None)}, "", "deploy", "-",
                                                    quote, verify.typed, means, question, dry=dry)
    try:
        claim(True)
    except agent_checks.Refuse as exc:
        out("refused: %s" % exc)
        return 1
    rec = {"quote": quote, "means": means, "typed": verify.typed, "question": question, "relayed_from": relayed,
           "relayed_by_leader": leader}
    if verify.by_ceo:
        rec["by_ceo"] = True
    out(words_line("deploy %s -> %s" % (pre, dep), rec))
    fetch(root)
    have = lambda b: run(root, "rev-parse", "--verify", "-q", "refs/remotes/origin/%s^{commit}" % b)[0] == 0
    if not have(pre):
        out("refused: origin/%s does not exist" % pre)
        return 1
    src, dst = "origin/" + pre, "origin/" + dep
    sha = run(root, "rev-parse", "refs/remotes/origin/" + pre)[1]
    if have(dep) and is_ancestor(root, src, dst):
        out("nothing to deploy: %s already has %s" % (dep, pre))
        return 0
    wt = None
    if have(dep) and not is_ancestor(root, dst, src):
        wt = own_worktree(root)
        rc, _, se = run(root, "worktree", "add", "-q", "--detach", wt, dst)
        if rc != 0:
            out("refused: could not make the short-lived worktree: %s" % last_line(se))
            return 1
    try:
        if wt:
            rc, _, _ = run(wt, "merge", "--no-ff", src, "-m", "Deploy %s into %s" % (pre, dep))
            if rc != 0:
                run(wt, "merge", "--abort")
                out("refused: %s does not merge into %s without a conflict; merge aborted, nothing pushed" % (src, dst))
                return 1
            sha = run(wt, "rev-parse", "HEAD")[1]
        rc, _, se = run(wt or root, "push", "origin", "%s:refs/heads/%s" % (sha, dep), timeout=300)
        if rc != 0:
            out("refused: the push to origin/%s failed: %s" % (dep, last_line(se)))
            return 1
    finally:
        if wt:
            remove_worktree(root, wt)
    try:
        claim(False)
    except agent_checks.Refuse as exc:
        out("warning: the approval claim was not stored: %s" % exc)
    store_record(root, pre, dep, sha, rec, kind="deploy")
    follow_local(root, dep, sha)
    out("deployed: %s -> %s (%s)" % (pre, dep, sha[:7]))
    return 0


# ------------------------------------------------------------------ main

USAGE = ("usage: agent-promote.sh --owner-quote \"<words>\" --means \"<action>\" [--question \"<q>\"] [--time <t>] [--relayed-from <folder>] [--relayed-by-leader <transcript file> --time \"YYYY-MM-DD HH:MM\"] [--skip-full-run-quote \"<words>\" [--skip-time <t>] [--skip-question \"<q>\"] [--skip-relayed-from <folder>]] [--paired \"<child>: <plan>|none (<why>)\"]... | --task \"<task>\" --branch <branch> "
         "[--target <prerelease branch>] [--results <file>] [--paired \"<child>: <plan>|none (<why>)\"]... | --sync | --deploy --owner-quote \"<words>\" --means \"<action>\" [--question \"<q>\"] [--time <t>] [--relayed-from <folder>] [--relayed-by-leader <transcript file>]\n")


def parse(argv):
    opts, i = {}, 0
    names = {"--owner-quote": "quote", "--means": "means", "--question": "question", "--time": "time", "--relayed-from": "relayed", "--relayed-by-leader": "leader", "--skip-full-run-quote": "skip", "--skip-time": "skip_time", "--skip-question": "skip_question",
             "--skip-relayed-from": "skip_relayed", "--task": "task", "--branch": "branch",
             "--results": "results", "--target": "target"}
    while i < len(argv):
        a = argv[i]
        if a == "--sync":
            opts["sync"] = True
        elif a == "--deploy":
            opts["deploy"] = True
        elif a == "--paired" and i + 1 < len(argv):
            opts.setdefault("paired", []).append(argv[i + 1])
            i += 1
        elif a in names and i + 1 < len(argv):
            opts[names[a]] = argv[i + 1]
            i += 1
        else:
            return None
        i += 1
    return opts


def main(argv):
    PUBLISHED["sha"] = ""
    opts = parse(argv)
    if opts and opts.get("deploy"):
        if set(opts) - {"deploy", "quote", "means", "question", "time", "relayed", "leader"}:
            sys.stderr.write(USAGE)
            return 2
    elif not opts or not (opts.get("sync") or opts.get("quote") or "task" in opts) \
            or ("task" in opts) != ("branch" in opts) or (opts.get("sync") and len(opts) > 1) \
            or ("target" in opts and "task" not in opts):
        sys.stderr.write(USAGE)
        return 2
    if "task" in opts and ("quote" in opts or "time" in opts or "means" in opts or "question" in opts or "relayed" in opts
                              or "leader" in opts or "skip" in opts or "skip_time" in opts or "skip_question" in opts
                              or "skip_relayed" in opts):
        out("refused: the owner's words come from the task (todo add --target production --owner-quote), "
            "not from promote")
        return 1
    quote = means = question = relayed = leader = skip = None
    skip_when = skip_question = skip_relayed = None
    no_yes = bool(opts.get("deploy")) and not (opts.get("quote", "").strip() and opts.get("means", "").strip())
    if "task" not in opts and not opts.get("sync") and not no_yes:
        quote, means = opts["quote"].strip(), (opts.get("means") or "").strip()
        question = opts["question"].strip() if "question" in opts else None
        why = None
        if not means:
            why = "--means \"<the action his words approve>\" is needed with --owner-quote"
        else:
            for name, v in (("--owner-quote", quote), ("--means", means), ("--question", question)):
                if v is not None and ("\n" in v or "\r" in v or " | " in v):
                    why = "%s must not hold a line break or \" | \"" % name
            if question is not None and not question:
                why = "--question must not be empty"
        if why:
            out("refused: " + why)
            return 1
        if "skip" in opts:
            skip = opts["skip"].strip()
            if not skip or "\n" in skip or "\r" in skip or " | " in skip:
                out("refused: --skip-full-run-quote needs the owner's words, with no line break or \" | \"")
                return 1
        elif any(k in opts for k in ("skip_time", "skip_question", "skip_relayed")):
            out("refused: --skip-time, --skip-question and --skip-relayed-from go with --skip-full-run-quote")
            return 1
        for k, name in (("skip_time", "--skip-time"), ("skip_question", "--skip-question"), ("skip_relayed", "--skip-relayed-from")):
            if k in opts:
                v = opts[k].strip()
                if not v or "\n" in v or "\r" in v or " | " in v:
                    out("refused: %s must not be empty or hold a line break or \" | \"" % name)
                    return 1
        skip_when = opts["skip_time"].strip() if "skip_time" in opts else None
        skip_question = opts["skip_question"].strip() if "skip_question" in opts else None
        if "skip_relayed" in opts:
            skip_relayed = opts["skip_relayed"].strip()
            if not os.path.isabs(skip_relayed):
                out("refused: --skip-relayed-from wants an absolute folder (got: %s)" % skip_relayed)
                return 1
            import agent_checks
            why = agent_checks.relay_repo_refusal(skip_relayed)
            if why:
                out("refused: " + why.replace("--relayed-from", "--skip-relayed-from", 1))
                return 1
        if "leader" in opts and "relayed" in opts:
            out("refused: --relayed-from and --relayed-by-leader are two sources; give one")
            return 1
        if "leader" in opts:
            leader = opts["leader"].strip()
            if not (opts.get("time") or "").strip():
                out("refused: --relayed-by-leader needs --time \"YYYY-MM-DD HH:MM\" (the minute he typed, "
                    "this machine's local time)")
                return 1
            if not os.path.isabs(leader) or "\n" in leader or "\r" in leader or " | " in leader:
                out("refused: --relayed-by-leader wants an absolute file path (got: %s)" % (leader or "nothing"))
                return 1
        if "relayed" in opts:
            relayed = opts["relayed"].strip()
            if not os.path.isabs(relayed) or "\n" in relayed or "\r" in relayed or " | " in relayed:
                out("refused: --relayed-from wants an absolute folder (got: %s)" % (relayed or "nothing"))
                return 1
            import agent_checks
            why = agent_checks.relay_repo_refusal(relayed)
            if why:
                out("refused: " + why)
                return 1
    if opts.get("sync") and ("relayed" in opts or "leader" in opts or "skip" in opts
                             or "skip_time" in opts or "skip_question" in opts or "skip_relayed" in opts):
        sys.stderr.write(USAGE)
        return 2
    cwd = os.getcwd()
    root = agent_nightly.main_root(cwd)
    remove_stale(root)
    wb = agent_nightly.need_stored(root)
    if not wb:
        return 1
    prod = agent_conf.production_branch(root)
    dep = agent_conf.deploy_branch(root)
    if opts.get("deploy"):
        if prod == dep:
            return deploy(root, prod, dep, "", None, "", None, None, None)     # nothing to deploy: no yes needed
        if no_yes:
            out("refused: deploy needs the owner's verified yes: --owner-quote \"<words>\" --means \"<action>\"")
            return 1
        return deploy(root, prod, dep, quote, opts.get("time"), means, question, relayed, leader)
    plans = {}
    if not opts.get("sync"):
        plans, why = paired_plans(root, opts.get("paired"))
        if why:
            out(why)
            return 1
    if "task" in opts:
        why = target_refusal(prod, dep, opts.get("target"))
        if why:
            out(why)
            return 1
    if opts.get("sync"):
        return sync(root, wb, prod)[0]
    if "task" in opts:
        code = direct(root, wb, prod, opts["task"], opts["branch"],
                      os.path.abspath(opts["results"]) if opts.get("results") else None)
    else:
        code = publish(root, wb, prod, quote, opts.get("time"), means, question, relayed, leader, skip,
                       skip_when, skip_question, skip_relayed)
    if PUBLISHED["sha"]:
        for line in child_lines(root, plans):
            out(line)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
