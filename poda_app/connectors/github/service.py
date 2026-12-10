"""Repository-scoped GitHub access for browser and desktop PODA."""
from __future__ import annotations

import base64
import hashlib
import re
from contextlib import closing
from pathlib import PurePosixPath
from urllib.parse import quote, urlencode

from ...runtime.db import get_setting
from ...security import egress, keychain

KEYCHAIN_SERVICE = "PODA.Public.GitHub"
KEYCHAIN_ACCOUNT = "repository"
REPO = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
SHA = re.compile(r"[0-9a-f]{40}")
BRANCH = re.compile(r"poda/[A-Za-z0-9][A-Za-z0-9_-]{0,70}")
BASE = "https://api.github.com/repos/"
DRAFT_BODY = "Prepared in PODA. Review the diff and run the required checks before merging."


def valid_repo(repo: str) -> str:
    if not REPO.fullmatch(repo) or any(part in {".", ".."} for part in repo.split("/")):
        raise ValueError("Enter a GitHub repository as owner/name.")
    return repo


def status() -> dict:
    return {"repo": get_setting("github_repo"), "write": get_setting("github_write") == "true"}


def _request(repo, path="", method="GET", payload=None, *, token=None):
    repo = valid_repo(repo)
    if token is None:
        if status()["repo"].casefold() != repo.casefold():
            raise PermissionError("Select this repository in Files & access before using it.")
        token = keychain.keychain_get(KEYCHAIN_SERVICE, KEYCHAIN_ACCOUNT)
        if not token:
            raise PermissionError("The saved GitHub token needs to be reconnected.")
        if method != "GET" and not status()["write"]:
            raise PermissionError("GitHub write access is disabled for this repository.")
    if method != "GET":
        if method != "POST" or not status()["write"] or status()["repo"].casefold() != repo.casefold():
            raise PermissionError("GitHub mutation is outside the repository grant.")
        from ...brain.provider_dispatch import consume_wire
        consume_wire("github", method, repo + path, payload)
    response = egress.guarded_request("github", method, BASE + repo + path, headers={
        "Accept": "application/vnd.github+json", "Authorization": "Bearer " + token,
        "X-GitHub-Api-Version": "2022-11-28",
    }, json_body=payload, timeout=18, purpose="PODA repository access")
    if not response.ok:
        raise RuntimeError(f"GitHub returned HTTP {response.status_code}. Check repository access and token permissions.")
    return response.json()


def _ok(data, verification):
    return {"ok": True, "result": data, "verification": verification}


def _path(value):
    path = PurePosixPath(value)
    if not value or path.is_absolute() or "\\" in value or any(
        part in {"", ".", ".."} or part.lower() == ".git" for part in value.split("/")
    ):
        raise ValueError("Use a normalized path inside the repository.")
    return quote(value, safe="/")


def map_tree(repo, query="", ref=""):
    project = _request(repo)
    ref = ref or project["default_branch"]
    commit = _request(repo, "/commits/" + quote(ref, safe=""))["sha"]
    tree = _request(repo, "/git/trees/" + commit + "?recursive=1")
    words = set(re.findall(r"[a-z0-9]{3,}", query.lower()))
    paths = [e["path"] for e in tree["tree"] if e["type"] == "blob" and e.get("size", 0) < 500_000]
    files = sorted(paths, key=lambda p: (-len(words.intersection(re.findall(r"[a-z0-9]{3,}", p.lower()))),
                                         p.count("/"), p.lower()))
    return _ok({"repo": project["full_name"], "ref": ref, "commit": commit, "files": files[:60],
                "candidates": len(paths), "truncated": len(files) > 60 or tree.get("truncated", False)},
               "Read the GitHub tree at the reported commit.")


def read_file(repo, path, ref):
    if not SHA.fullmatch(ref):
        raise ValueError("Use a pinned GitHub commit SHA from github_repo_map.")
    result = _request(repo, "/contents/" + _path(path) + "?" + urlencode({"ref": ref}))
    if not isinstance(result, dict) or result.get("type") != "file" or result.get("encoding") != "base64":
        raise ValueError("The selected repository object is not a readable text file.")
    if result.get("size", 0) > 160_000:
        raise ValueError("Choose a source file under 160 kB.")
    content = base64.b64decode(result["content"]).decode("utf-8")
    return _ok({"repo":repo,"path": path, "ref": ref, "blob": result["sha"], "content": content,
                "url": result["html_url"]}, "Read a GitHub source file at the pinned revision.")


def pull_context(repo, number):
    path = "/pulls/" + str(number)
    data = _request(repo, path)
    files = _request(repo, path + "/files?per_page=25")
    return _ok({"title": data["title"], "url": data["html_url"], "state": data["state"],
                "body": (data.get("body") or "")[:1800], "head": data["head"]["sha"],
                "changed_files": data["changed_files"],
                "files": [e["filename"] for e in files]}, "Read the GitHub pull request and up to 25 changed paths.")


def _publish_stage(args, stage, path, payload, verify):
    from ...agent import receipts
    from ...brain import provider_dispatch as dispatch
    repo = args["repo"]
    request = {"args": args, "stage": stage}
    effect = {"path": repo + path, "payload": payload}
    with dispatch.dispatch("github.publish", repo, request, effect) as rid:
        with dispatch.wire_effect("github", "POST", repo + path, payload, rid):
            result = _request(repo, path, "POST", payload)
        if not verify(result):
            raise RuntimeError("GitHub " + stage + " readback did not match; inspect before retrying.")
        import json
        identity=result.get("sha") if stage in {"tree","commit"} else payload.get("sha") if stage=="ref" else result.get("number")
        receipts.close_receipt(rid, "succeeded", "Verified GitHub " + stage + " by independent readback.",detail=json.dumps({"stage":stage,"identity":identity}))
        dispatch.HANDLER.get()["github_chain"][stage]=identity
        return result


def _blob_sha(content):
    data = content.encode("utf-8")
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\x00" + data).hexdigest()


def publish(repo, base, expected_base, branch, title, changes):
    from ...brain import provider_dispatch as dispatch
    from ...runtime.db import connect
    args = {"repo": repo, "base": base, "expected_base": expected_base, "branch": branch, "title": title, "changes": changes}
    with closing(connect()) as db:
        dispatch.require_parent(db, "github.publish", {"args": args, "stage": "tree"}, True)
    if not SHA.fullmatch(expected_base) or not BRANCH.fullmatch(branch) or branch == base:
        raise ValueError("Use a pinned base commit and a new branch named poda/<short-name>.")
    if not 1 <= len(changes) <= 12:
        raise ValueError("Include 1–12 changed files in one reviewable commit.")
    entries = []
    seen = set()
    size = 0
    # Revalidate every nested entry, including proposals replayed after a restart.
    for change in changes:
        if not isinstance(change, dict) or set(change) != {"path", "content"}:
            raise ValueError("Every change needs a path and complete replacement text.")
        path, body = change["path"], change["content"]
        if not isinstance(path, str) or not isinstance(body, str):
            raise ValueError("The file path and contents must be text.")
        _path(path)
        if path in seen or len(path) > 500 or "\x00" in body:
            raise ValueError("Use distinct, bounded text file paths.")
        seen.add(path)
        size += len(body.encode())
        entries.append({"path": path, "type": "blob", "mode": "100644", "content": body})
    if size > 450_000:
        raise ValueError("A patch can contain up to 450 kB of replacement text.")
    commit = _request(repo, "/commits/" + quote(base, safe=""))
    if commit["sha"] != expected_base:
        raise RuntimeError("The GitHub base branch changed. Refresh the repo map and review a new patch.")
    base_tree = commit["commit"]["tree"]["sha"]
    dispatch.HANDLER.get()["github_chain"]={"base_tree":base_tree}
    previous = _request(repo, "/git/trees/" + base_tree + "?recursive=1")
    if previous.get("truncated"):
        raise RuntimeError("GitHub truncated the base tree. Use a local checkout for this change.")
    modes = {item["path"]: item for item in previous["tree"]}
    for entry in entries:
        original = modes.get(entry["path"])
        if original:
            if original["mode"] not in {"100644", "100755"}:
                raise ValueError("This tool edits regular source files only.")
            entry["mode"] = original["mode"]
    def verify_tree(result):
        if not SHA.fullmatch(result.get("sha","")):return False
        observed = _request(repo, "/git/trees/" + result["sha"] + "?recursive=1")
        if observed.get("truncated") or observed.get("sha") != result["sha"]:return False
        files = {e["path"]:e for e in observed["tree"]}
        if not all(files.get(e["path"],{}).get("sha")==_blob_sha(e["content"]) and files[e["path"]].get("mode")==e["mode"] for e in entries):return False
        # Tree directory identities legitimately change; every unrelated leaf must not.
        old_leaves={k:(v.get("sha"),v.get("mode"),v.get("type")) for k,v in modes.items() if k not in seen and v.get("mode")!="040000"}
        new_leaves={k:(v.get("sha"),v.get("mode"),v.get("type")) for k,v in files.items() if k not in seen and v.get("mode")!="040000"}
        return old_leaves==new_leaves
    tree = _publish_stage(args, "tree", "/git/trees", {"base_tree": base_tree, "tree": entries}, verify_tree)
    if tree["sha"] == base_tree:
        raise ValueError("The proposed files match the GitHub base.")
    def verify_commit(result):
        if not SHA.fullmatch(result.get("sha","")):return False
        observed = _request(repo, "/git/commits/" + result["sha"])
        return (observed.get("sha")==result["sha"] and observed["tree"]["sha"]==tree["sha"]
                and [p["sha"] for p in observed["parents"]]==[expected_base] and observed.get("message")==title)
    head = _publish_stage(args, "commit", "/git/commits", {"message": title, "tree": tree["sha"], "parents": [expected_base]}, verify_commit)
    def verify_ref(result):
        observed = _request(repo, "/git/ref/heads/" + quote(branch, safe="/"))
        return observed.get("ref")=="refs/heads/"+branch and observed["object"]["sha"]==head["sha"]
    if _request(repo,"/commits/"+quote(base,safe=""))["sha"]!=expected_base:
        raise RuntimeError("The reviewed base branch changed during publication.")
    # Never replay a ref creation after an uncertain provider response.
    _publish_stage(args, "ref", "/git/refs", {"ref": "refs/heads/" + branch, "sha": head["sha"]}, verify_ref)
    owner = repo.split("/")[0]
    prior_pulls = _request(repo, "/pulls?" + urlencode({"state": "open", "head": owner + ":" + branch, "base": base}))
    def matches_pr(verified):
        return (verified.get("draft") is True and verified.get("state")=="open" and verified.get("title")==title
                and verified["head"]["sha"]==head["sha"] and verified["head"]["ref"]==branch
                and verified["base"]["ref"]==base and verified["base"]["sha"]==expected_base
                and verified["head"]["repo"]["full_name"].casefold()==repo.casefold()
                and verified["base"]["repo"]["full_name"].casefold()==repo.casefold())
    def verify_pull(result):
        return matches_pr(_request(repo, "/pulls/" + str(result["number"])))
    pull = prior_pulls[0] if prior_pulls else _publish_stage(args, "pull", "/pulls", {
        "title": title, "head": branch, "base": base, "draft": True, "body": DRAFT_BODY,
    }, verify_pull)
    verified = _request(repo, "/pulls/" + str(pull["number"]))
    if not matches_pr(verified):
        raise RuntimeError("GitHub returned a different PR identity or revision than the published branch.")
    return _ok({"commit": head["sha"], "pr": verified["html_url"], "draft": verified["draft"]},
               "Read back the GitHub pull request and checked its head and base.")
