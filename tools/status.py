#!/usr/bin/env python3
"""Generate asciidocs/docs/status.adoc from the state of the team repositories.

Progress only, no grades and no student names: the page is published publicly.
Grades stay in Moodle.

Status per document (issue in milestone "Abgabe Projektdokumente"):
  closed issue                                   -> accepted
  open PR closing the issue, changes requested   -> revision
  open PR closing the issue                      -> submitted
  otherwise                                      -> open

Needs the GitHub CLI (`gh`) authenticated with read access to the team repos
(locally: your normal login; in CI: secret STATUS_TOKEN).
"""

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ORG = "2627-3ihif"
REPO_PREFIX = "2627-3ihif-syp-2627-3ihif-syp-group-"
MILESTONE = "Abgabe Projektdokumente"
DUE = "15.12.2026"
DOCUMENTS = ["Projektantrag", "Projektauftrag", "Pflichtenheft"]
GROUPS = {
    1: "Fire Brigade",
    2: "Brass Band",
    3: "Restaurant",
    4: "Cinema",
    5: "Driving School",
    6: "Winter Service",
}
OUT = Path(__file__).resolve().parent.parent / "asciidocs" / "docs" / "status.adoc"
TZ = ZoneInfo("Europe/Vienna")
TEACHER_LOGINS = {"htl-leonding"}  # commits by these accounts are not team activity

STATUS = {
    "open": "⬜ offen",
    "submitted": "🟡 eingereicht",
    "revision": "🔁 Überarbeitung",
    "accepted": "✅ akzeptiert",
    "missing": "❓ Issue fehlt",
}

QUERY = """
query($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    issues(first: 100, states: [OPEN, CLOSED]) {
      nodes { number title state milestone { title } }
    }
    pullRequests(first: 100, states: [OPEN]) {
      nodes {
        reviewDecision
        closingIssuesReferences(first: 10) { nodes { number } }
      }
    }
    defaultBranchRef {
      target {
        ... on Commit {
          history(first: 50) {
            nodes { committedDate author { user { login } } }
          }
        }
      }
    }
  }
}
"""


def fetch(repo: str) -> dict:
    out = subprocess.run(
        ["gh", "api", "graphql", "-f", f"query={QUERY}",
         "-F", f"owner={ORG}", "-F", f"name={repo}"],
        check=True, capture_output=True, text=True,
    ).stdout
    return json.loads(out)["data"]["repository"]


def document_status(repo: dict, document: str) -> str:
    issue = next(
        (i for i in repo["issues"]["nodes"]
         if i["milestone"] and i["milestone"]["title"] == MILESTONE
         and i["title"].startswith(document)),
        None,
    )
    if issue is None:
        return "missing"
    if issue["state"] == "CLOSED":
        return "accepted"
    prs = [p for p in repo["pullRequests"]["nodes"]
           if issue["number"] in {n["number"] for n in p["closingIssuesReferences"]["nodes"]}]
    if any(p["reviewDecision"] == "CHANGES_REQUESTED" for p in prs):
        return "revision"
    if prs:
        return "submitted"
    return "open"


def last_activity(repo: dict) -> str:
    """Date of the newest commit on the default branch not made by the teacher."""
    ref = repo["defaultBranchRef"]
    if not ref:
        return "–"
    for commit in ref["target"]["history"]["nodes"]:
        user = (commit["author"] or {}).get("user") or {}
        if user.get("login") not in TEACHER_LOGINS:
            ts = datetime.fromisoformat(commit["committedDate"].replace("Z", "+00:00"))
            return ts.astimezone(TZ).strftime("%d.%m.%Y")
    return "–"


def _without_timestamp(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not l.startswith("Stand: "))


def main() -> int:
    rows = []
    for n, project in GROUPS.items():
        repo = fetch(f"{REPO_PREFIX}{n}")
        rows.append((n, project, [document_status(repo, d) for d in DOCUMENTS], last_activity(repo)))

    now = datetime.now(timezone.utc).astimezone(TZ).strftime("%d.%m.%Y %H:%M")
    lines = [
        "= Projektstatus 3ihif",
        ":icons: font",
        ":docinfo: shared",
        "",
        "ifdef::backend-html5[]",
        "icon:home[link=index.html]",
        "endif::backend-html5[]",
        "",
        f"Stand: {now} (wird automatisch aktualisiert)",
        "",
        f"== {MILESTONE} (Abgabe {DUE})",
        "",
        "link:projektdokumente.html[Aufgabenstellung]",
        "",
        '[cols="2,1,1,1,1",options="header"]',
        "|===",
        "|Team |" + " |".join(DOCUMENTS) + " |Letzter Team-Commit auf `main`",
        "",
    ]
    for n, project, states, activity in rows:
        lines.append(f"|Gruppe {n} – {project}")
        lines.extend(f"|{STATUS[s]}" for s in states)
        lines.append(f"|{activity}")
        lines.append("")
    lines += [
        "|===",
        "",
        "Legende: "
        + " · ".join(STATUS[k] for k in ("open", "submitted", "revision", "accepted")),
        "",
        "* *eingereicht*: Pull Request mit `Closes #<Issue>` ist offen",
        "* *Überarbeitung*: im Review wurden Änderungen angefordert",
        "* *akzeptiert*: Pull Request gemergt, Issue geschlossen",
        "",
    ]
    content = "\n".join(lines)
    if OUT.exists() and _without_timestamp(OUT.read_text(encoding="utf-8")) == _without_timestamp(content):
        print("unchanged")
        return 0
    OUT.write_text(content, encoding="utf-8")
    print(f"written: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
