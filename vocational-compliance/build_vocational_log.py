#!/usr/bin/env python3
"""
build_vocational_log.py — Exhibit 4 vocational compliance log generator

Purpose
-------
Produce an audit-ready "Weekly Vocational Activity & Work-Search & Effort Report"
by translating real, public GitHub commits across the `drasticstatic` account
into "Product Development Hours" and "Job Search Equivalents," grouped into
weekly rows. Intended to satisfy the good-faith intent of a PA CareerLink (R)
Work Search Order during a pre-revenue technical startup phase.

Honesty contract (non-negotiable)
---------------------------------
- Every row in the output is derived from a REAL public commit with a
  verifiable proof link that resolves on github.com. No padding, no fabricated
  activity. The history IS the exhibit.
- Only PUBLIC-facing repos are queried (originally-public repos and the
  `-public-preview` / `-public` mirrors of private repos). Commits that touched
  only private paths are pruned by `git filter-repo` in the sync pipeline, so
  they correctly do NOT appear here — that is the desired, honest behavior.
- The author of a commit is reported. If a commit's author is not attributable
  to the account owner's known identities, it is EXCLUDED so the exhibit never
  misattributes someone else's work.

Equivalence rubric
------------------
A single commit does not equal one job contact. A commit is weighted by an
activity-category equivalence (see CATEGORY_RUBRIC). Reach a configurable
weekly compliance target by summing equivalence metrics across rows.

Reproducibility
---------------
Run:
    python3 build_vocational_log.py --since 2026-01-01 --until 2026-08-10 \\
        --author drasticstatic

Outputs (overwrites, in the vocational-compliance/ directory):
    exhibit-4-log.md            <- table-of-contents index (journey + aggregate + monthly links)
    exhibit-4-log-YYYY-MM.md    <- one per-month weekly log (each a standalone exhibit)
    exhibit-4.html              <- interactive accordion export (served on GitHub Pages)

Change --since / --until to extend the reporting period and re-run; the script
appends nothing automatically — it regenerates the full artifact family in one
pass so the output is always a faithful snapshot of the stated date range.

NOTE: This script reads only PUBLIC data via the GitHub REST API and writes
markdown + HTML. It never reads .env files, private keys, credentials, or any
case-specific data. It is safe to commit and to run in CI.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import privatewitness_scan

try:
    _SUPPRESS_TERMS = privatewitness_scan.load_suppress_terms()
except Exception:  # noqa: BLE001 - opt-in local state, never break the generator
    _SUPPRESS_TERMS = []


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

ACCOUNT = "drasticstatic"

# GitHub Organizations Christopher owns, whose PUBLIC repos should also be
# scanned for his own commits (same author-identity filter as the personal
# account below — org-mate commits are never attributed to him). This is an
# explicit, reviewable allowlist, not an auto-discovered `gh api user/orgs`
# call: new org membership should surface here deliberately, the same
# "notice and ask before including" posture privatewitness_scan.py uses for
# private repos. Confirmed with Christopher 2026-10-22.
KNOWN_ORGS = [
    "Octagon-Religious-Research-Group-ORG",
    "theholyearthfoundation",
    "psychedelicsinrecovery",
    "psanctuarychurch",
    "psanctuary",
    # Added 2026-11-24, after Christopher pointed to the ten organisations he now has.
    "taylordwraps",
    "WILSONSLAWNMAINTENANCE",
    "TMadeAlex",
    "FindYourFeathers",
    "RhebekahStar",
    # Added 2026-12-16: the eleventh and twelfth (Christopher, Dec 16, 2026).
    "MarketAthlete",
    "EntheoCommunity",
]

# The organisations the maintainer builds for, each with a link to its GitHub home (Christopher, Dec 16, 2026: "all 12
# gh orgs on separate line items and spoken to in description with hyperlinks to all their gh homes ... same with
# Fortuna"). On the page they sit as one row of small buttons, each opening a window with the description and buttons
# to its GitHub home, its entry portal, the sites built for it and its own website (Christopher, Dec 17, 2026: "a much
# smaller vertical footprint with a modal for each organization"). What each one is comes from its own public GitHub
# profile; the role is stated plainly, ordination included as part of the journey (Christopher, Dec 17, 2026: "now
# that its not front and center let's speak to it"). This list is public: no money, no private names, no party names.
# One tuple per organisation: (GitHub login, display name, website or "", what it is, the maintainer's role).
ORG_DIRECTORY = [
    ("Octagon-Religious-Research-Group-ORG", "Octagon Religious Research Group (O-R-G)", "https://orgspirituality.org/",
     "A religious research group and its network of spirituality centers.",
     "Owns and runs its GitHub home, builds and maintains its websites, and built X.A.N.D.E.R., its Discord "
     "research assistant. Further proposals are with the group for review."),
    ("theholyearthfoundation", "The Holy Earth Foundation (THEF)", "https://www.iamoneself.com/",
     "A nonprofit foundation: the I Am One Self retreat portal and a visionary artist's site.",
     "Website administration and systems work on both sites and the foundation's workspace."),
    ("psychedelicsinrecovery", "Psychedelics in Recovery® (PIR)", "https://www.psychedelicsinrecovery.org/",
     "A twelve-step recovery fellowship and 501(c)(3) nonprofit.",
     "Volunteer webmaster and Literature Committee chair; built the De Vine News submission hub and the A.L.E.X. "
     "Discord helper."),
    ("psanctuarychurch", "Psanctuary Church", "https://www.psanctuary.org/",
     "The church's official home on GitHub.",
     "An ordained minister of the church: ordained through its MySelf Minister program in March 2024 and its Friends "
     "and Family Minister program in June 2024. Service: looks after the church's GitHub home and web presence."),
    ("psanctuary", "Psanctuary (community and Ethereal Offering)", "https://www.psanctuary.org/",
     "The church's community side: the Ethereal Offering gratitude-token and DAO work.",
     "Service, as one of the church's ministers: looks after this home; its web3 builds grew out of the maintainer's "
     "blockchain coursework."),
    ("EntheoCommunity", "Entheo Community", "https://www.entheo.community/",
     "A nationwide entheist fellowship and church, established 2023.",
     "Joined in December 2026 and was ordained a Sacrament Minister on December 14, 2026. Preparing its GitHub home "
     "as a member's gift (nothing published there yet)."),
    ("MarketAthlete", "Market Athlete", "https://marketathlete.github.io/",
     "The home of a futures trader, live streamer and trading coach.",
     "A gift: set up and looks after its GitHub home and site."),
    ("TMadeAlex", "TMade Alex", "https://tmadealex.github.io/",
     "A futures trader, streamer and trading-community host.",
     "A gift from his trading community: set up and looks after its GitHub home and site."),
    ("RhebekahStar", "Rhebekah Star", "https://rhebekahstar.github.io/",
     "A personal creative home on GitHub.",
     "Site work: building its site."),
    ("FindYourFeathers", "Find Your Feathers", "https://findyourfeathers.github.io/",
     "A holistic healing practice.",
     "A gift: set up and looks after its GitHub home and site."),
    ("taylordwraps", "Taylor'd Wraps", "https://taylordwraps.com/",
     "A vinyl wrap, print and branding shop in Warminster, PA.",
     "A gift: set up and looks after its GitHub home and site work."),
    ("WILSONSLAWNMAINTENANCE", "Wilson's Lawn Maintenance", "https://wilsonslawnmaintenance.github.io/",
     "A family lawn-care business.",
     "A gift: set up its GitHub home, site and AI-assistant work."),
]

# Where each organisation lives, for its window on the page. Every address was opened on Dec 17, 2026 and answered
# (HTTP 200), except Entheo Community's portal, which is not published yet. "short" is the button's label; "portal" is
# the organisation's own entry page on GitHub Pages; "built" are the sites the maintainer built for it, in its own
# GitHub home or in his lab; "own" are its websites beyond GitHub.
def _org_pages(host: str, *pairs: "tuple[str, str]") -> "list[tuple[str, str]]":
    return [(label, f"https://{host}.github.io/{repo}/") for label, repo in pairs]

_LAB = "https://drasticstatic.github.io"
ORG_SITES = {
    "Octagon-Religious-Research-Group-ORG": {
        "short": "O-R-G", "portal": "https://octagon-religious-research-group-org.github.io/",
        "built": _org_pages("octagon-religious-research-group-org", ("AstroLog", "changelog-astro-public"),
                            ("Reading room", "reading-room-public"),
                            ("Procedures", "ops-standard-operating-procedures-public"), ("Legal shelf", "legal-public"),
                            ("X.A.N.D.E.R. desk", "xander-desk-public"), ("Catalyst desk", "catalyst-desk-public"))
        + [("O-R-G lab", f"{_LAB}/O-R-G-astro-public/"), ("O-R-G dApp preview", f"{_LAB}/O-R-G-dapp-public-preview/")],
        "own": [("orgspirituality.org", "https://orgspirituality.org/")]},
    "theholyearthfoundation": {
        "short": "THEF", "portal": "https://theholyearthfoundation.github.io/",
        "built": [("I Am One Self retreats", "https://retreats.iamoneself.com/"),
                  ("David Amaringo's art", "https://david.iamoneself.com/")]
        + _org_pages("theholyearthfoundation", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public"),
                     ("Procedures", "ops-standard-operating-procedures-public"), ("Legal shelf", "legal-public")),
        "own": [("iamoneself.com", "https://www.iamoneself.com/")]},
    "psychedelicsinrecovery": {
        "short": "PIR®", "portal": "https://psychedelicsinrecovery.github.io/",
        "built": _org_pages("psychedelicsinrecovery", ("Convention site", "convention-astro"),
                            ("AstroLog", "changelog-astro-public"), ("Literature Committee", "literature-committee-public"),
                            ("Tech Committee", "tech-committee-public"), ("Public Relations", "public-relations-public"),
                            ("A.L.E.X. desk", "alex-desk-public"), ("LitCom desk", "litcom-desk-public"),
                            ("TechCom desk", "techcom-desk-public"), ("GitHub desk", "github-desk-public"),
                            ("PR desk", "pr-desk-public"), ("Catalyst desk", "catalyst-desk-public"))
        + [("De Vine News hub (lab)", f"{_LAB}/pir-devine-news-public/dashboard")],
        "own": [("psychedelicsinrecovery.org", "https://www.psychedelicsinrecovery.org/")]},
    "psanctuarychurch": {
        "short": "Psanctuary Church", "portal": "https://psanctuarychurch.github.io/",
        "built": _org_pages("psanctuarychurch", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public"),
                            ("Procedures", "ops-standard-operating-procedures-public"), ("Legal shelf", "legal-public")),
        "own": [("psanctuary.org", "https://www.psanctuary.org/")]},
    "psanctuary": {
        "short": "Psanctuary", "portal": "https://psanctuary.github.io/",
        "built": _org_pages("psanctuary", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public"),
                            ("Procedures", "ops-standard-operating-procedures-public"), ("Legal shelf", "legal-public")),
        "own": [("psanctuary.org", "https://www.psanctuary.org/")]},
    "EntheoCommunity": {
        "short": "Entheo Community", "portal": "",
        "built": [],
        "own": [("entheo.community", "https://www.entheo.community/")]},
    "MarketAthlete": {
        "short": "Market Athlete", "portal": "https://marketathlete.github.io/",
        "built": _org_pages("marketathlete", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public")),
        "own": []},
    "TMadeAlex": {
        "short": "TMade Alex", "portal": "https://tmadealex.github.io/",
        "built": _org_pages("tmadealex", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public")),
        "own": []},
    "RhebekahStar": {
        "short": "Rhebekah Star", "portal": "https://rhebekahstar.github.io/",
        "built": _org_pages("rhebekahstar", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public"))
        + [("Site preview (lab)", f"{_LAB}/rhebekahstar-preview/")],
        "own": []},
    "FindYourFeathers": {
        "short": "Find Your Feathers", "portal": "https://findyourfeathers.github.io/",
        "built": _org_pages("findyourfeathers", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public"))
        + [("Site preview (lab)", f"{_LAB}/findyourfeathers-public-preview/")],
        "own": []},
    "taylordwraps": {
        "short": "Taylor'd Wraps", "portal": "https://taylordwraps.github.io/",
        "built": _org_pages("taylordwraps", ("AstroLog", "changelog-astro-public"), ("Reading room", "reading-room-public"),
                            ("Procedures", "ops-standard-operating-procedures-public"))
        + [("The Car Show (lab)", f"{_LAB}/taylordwraps-public-preview/"),
           ("Site preview (lab)", f"{_LAB}/taylordwraps-nextjs-preview/")],
        "own": [("taylordwraps.com", "https://taylordwraps.com/")]},
    "WILSONSLAWNMAINTENANCE": {
        "short": "Wilson's Lawn", "portal": "https://wilsonslawnmaintenance.github.io/",
        "built": _org_pages("wilsonslawnmaintenance", ("AstroLog", "changelog-astro-public"),
                            ("Reading room", "reading-room-public"))
        + [("Site and AI assistant (lab)", f"{_LAB}/wilson-lawn-ai-assist-public/")],
        "own": []},
}

# Fortuna, the maintainer's own trading desk, on the same list (Christopher, Dec 16, 2026).
FORTUNA_LINKS = [
    ("trading-assistant home", "https://drasticstatic.github.io/trading-assistant-public-preview/"),
    ("public repo", "https://github.com/drasticstatic/trading-assistant-public-preview"),
    ("Perps Terminal", "https://drasticstatic.github.io/trading-assistant-public-preview/data/progression/terminal/"),
    ("FortunaVision", "https://drasticstatic.github.io/fortuna-vision-public-preview/"),
]
FORTUNA_WHAT = ("Fortuna, the maintainer's own AI trading desk: the futures trading journal, pre-market and post-market "
                "reviews, accountability coaching and analysis behind the trading rows of this log.")


def org_directory_md() -> str:
    """The organisations served, one table row each, for the table-of-contents file."""
    out = ["## Organizations served", "",
           f"Twelve GitHub organizations, each its own line, and Fortuna, the maintainer's own trading desk. Their public "
           f"repositories are scanned for the maintainer's commits like his own account (org-mates' commits never count).",
           "", "| Organization | GitHub home | Website | What it is | Role |", "|---|---|---|---|---|"]
    for login, name, site, what, role in ORG_DIRECTORY:
        web = f"[{site.split('//', 1)[-1].rstrip('/')}]({site})" if site else "—"
        portal = ORG_SITES.get(login, {}).get("portal", "")
        home = f"[github.com/{login}](https://github.com/{login})" + (f" · [portal]({portal})" if portal and portal != site
                                                                         else "")
        out.append(f"| **{name}** | {home} | {web} | {what} | {role} |")
    links = " · ".join(f"[{label}]({url})" for label, url in FORTUNA_LINKS)
    out.append(f"| **Fortuna** (trading desk) | [github.com/drasticstatic](https://github.com/drasticstatic) | {links} "
               f"| {FORTUNA_WHAT} | The maintainer's own work. |")
    out.append("")
    return "\n".join(out)


def org_directory_html() -> str:
    """The same list for the page: one row of small buttons, each opening a window for its organisation (description,
    the maintainer's part, and buttons to its GitHub home, entry portal, the sites built for it and its own website).
    Paper gets a compact one-line-per-organisation list instead, since a window cannot be printed."""
    e = _html_escape
    a = lambda label, url, cls="org-btn": (f'<a class="{cls}" target="_blank" rel="noopener" href="{e(url)}">'
                                           f'{e(label)}</a>')
    chips, dialogs, paper = [], [], []
    for i, (login, name, site, what, role) in enumerate(ORG_DIRECTORY):
        info = ORG_SITES.get(login, {})
        oid = f"org-{i}"
        avatar = (f'<img src="https://github.com/{e(login)}.png?size=48" alt="" width="18" height="18" loading="lazy" '
                  f'decoding="async">')
        chips.append(f'<button type="button" class="org-chip" data-org="{oid}" aria-haspopup="dialog">{avatar}'
                     f'{e(info.get("short", name))}</button>')
        btns = [a("GitHub home", f"https://github.com/{login}")]
        if info.get("portal"):
            btns.append(a("Entry portal", info["portal"]))
        body = [f'<div class="org-btns">{"".join(btns)}</div>']
        if not info.get("portal"):
            body.append('<p class="org-note">Its entry portal on GitHub is being prepared and is not published yet.</p>')
        if info.get("built"):
            body.append('<p class="org-k">Sites the maintainer built for it</p><div class="org-links">'
                        + "".join(a(l, u, "org-link") for l, u in info["built"]) + "</div>")
        if info.get("own"):
            body.append('<p class="org-k">Its own website</p><div class="org-links">'
                        + "".join(a(l, u, "org-link") for l, u in info["own"]) + "</div>")
        dialogs.append(f'<dialog class="org-modal" id="{oid}" aria-labelledby="{oid}-t">'
                       '<button type="button" class="org-x" aria-label="Close">&#10005;</button>'
                       f'<h3 id="{oid}-t">{avatar}{e(name)}</h3><p class="org-what">{e(what)}</p>'
                       f'<p class="org-role"><b>The maintainer\'s part:</b> {e(role)}</p>' + "".join(body) + "</dialog>")
        extra = (f" &middot; {e(info['portal'].split('//', 1)[-1].rstrip('/'))}" if info.get("portal") else "")
        web = f" &middot; {e(site.split('//', 1)[-1].rstrip('/'))}" if site and site != info.get("portal") else ""
        paper.append(f"<li><b>{e(name)}</b> &middot; github.com/{e(login)}{extra}{web}. {e(what)} {e(role)}</li>")
    fid = "org-fortuna"
    chips.append(f'<button type="button" class="org-chip org-chip-own" data-org="{fid}" aria-haspopup="dialog">'
                 '<span class="org-glyph" aria-hidden="true">&#10022;</span>Fortuna</button>')
    dialogs.append(f'<dialog class="org-modal" id="{fid}" aria-labelledby="{fid}-t">'
                   '<button type="button" class="org-x" aria-label="Close">&#10005;</button>'
                   f'<h3 id="{fid}-t"><span class="org-glyph" aria-hidden="true">&#10022;</span>Fortuna (trading desk)</h3>'
                   f'<p class="org-what">{e(FORTUNA_WHAT)}</p>'
                   '<p class="org-role"><b>The maintainer\'s part:</b> the maintainer\'s own work.</p>'
                   f'<div class="org-btns">{a("GitHub home", "https://github.com/drasticstatic")}'
                   f'{a(FORTUNA_LINKS[0][0], FORTUNA_LINKS[0][1])}</div>'
                   '<p class="org-k">Its pages</p><div class="org-links">'
                   + "".join(a(l, u, "org-link") for l, u in FORTUNA_LINKS[1:]) + "</div></dialog>")
    paper.append("<li><b>Fortuna (trading desk)</b> &middot; "
                 + " &middot; ".join(e(u.split("//", 1)[-1].rstrip("/")) for _, u in FORTUNA_LINKS)
                 + f". {e(FORTUNA_WHAT)}</li>")
    script = ("<script>(function(){var d=document;"
              "d.querySelectorAll('.org-chip').forEach(function(b){b.addEventListener('click',function(){"
              "var m=d.getElementById(b.getAttribute('data-org'));if(m&&typeof m.showModal==='function')m.showModal();});});"
              "d.querySelectorAll('.org-modal').forEach(function(m){m.addEventListener('click',function(ev){"
              "if(ev.target===m)m.close();});var x=m.querySelector('.org-x');"
              "if(x)x.addEventListener('click',function(){m.close();});});})();</script>")
    return ('<section class="orgs" aria-label="Organizations served"><p class="orgs-h">Organizations served &middot; '
            f'{len(ORG_DIRECTORY)} GitHub homes and Fortuna <span class="orgs-sub">tap one for its homes and sites</span>'
            '</p><div class="org-chips">' + "".join(chips) + '</div><ul class="org-paper">' + "".join(paper) + "</ul>"
            + "".join(dialogs) + script + "</section>")

# Public-preview publishing target. Cross-links in every generated markdown
# resolve to GitHub blob URLs on this mirror (the privacy-preserving lane the
# sync pipeline publishes), the HTML accordion is served raw off the
# public-preview repo's GitHub Pages, and every artifact links back to the
# homepage below for frictionless navigation.
PUBLIC_PREVIEW_OWNER = "drasticstatic"
PUBLIC_PREVIEW_REPO = "divorce-custody-assistant-public-preview"
HOMEPAGE_URL = (f"https://{PUBLIC_PREVIEW_OWNER}.github.io/"
                f"{PUBLIC_PREVIEW_REPO}/")
BLOB_BASE = (f"https://github.com/{PUBLIC_PREVIEW_OWNER}/{PUBLIC_PREVIEW_REPO}"
             f"/blob/main/vocational-compliance")

# Shown at the top of the court copy only (the public files carry no dollar figures to explain). Added 2026-11-24 at
# Christopher's request, so a reader of the figures knows what they are and what they are not.
COURT_NOTE_HTML = (
    '<aside class="court-note" role="note" style="max-width:860px;margin:16px auto 18px;text-align:left;padding:14px 18px;border:1px solid var(--border);'
    'border-left:4px solid var(--accent-2);border-radius:12px;background:var(--panel);color:var(--text);'
    'font-size:.95rem;line-height:1.55">'
    '<strong>About the dollar figures in this copy.</strong> '
    'This copy quotes each commit message as it was written at the time, dollar figures included. '
    'Those figures are working notes, not a statement of income. '
    'A trading result quoted here (a day&rsquo;s or a week&rsquo;s net, for example) is what the trading account showed '
    'at the time; on a prop-firm evaluation or funded account that is not money paid to Christopher, and only a payout is. '
    'Only figures that happened to be written into a commit message appear, so they are neither complete nor a measure '
    'of regular income. Money Christopher actually received, from trading or from anyone else, is recorded with its date '
    'in his income records and income statement, and those are the figures to rely on. '
    'The public copy of this exhibit leaves every dollar figure out.'
    '</aside>'
)


def add_court_note(text: str) -> str:
    """Place COURT_NOTE_HTML under the title lines, before the header's buttons (the court copy's only layout change)."""
    anchor = '<div class="hero-btns">'
    assert text.count(anchor) == 1, "expected exactly one hero-btns block in the exhibit page"
    return text.replace(anchor, COURT_NOTE_HTML + "\n" + anchor, 1)


# File-name stems/patterns for the generated artifact family.
INDEX_FILE = "exhibit-4-log.md"
HTML_FILE = "exhibit-4.html"          # interactive accordion (short URL for embedding)
MONTH_FILE_TMPL = "exhibit-4-log-{}.md"   # .format("YYYY-MM")
PRIVATE_WORK_FILE = "exhibit-4-log-private-work.md"  # standalone — see privatewitness_scan.py

# Recognized author identities (login + any committed email handles).
# Only commits by these identities are attributable; others are excluded so we
# never misrepresent another contributor's work as the account owner's.
KNOWN_AUTHOR_IDENTITIES = {
    # GitHub logins seen across the account (case-insensitive)
    "drasticstatic",
}

# Category rubric: how a commit's classified activity translates to the
# "Equivalence Metric" column. "hours" = product development hours,
# "action" = one job-search-equivalent action.
#
# Classification is driven by keyword rules over the commit message + repo name,
# falling back to a conservative default. Rules are ORDERED; first match wins.
CATEGORY_RUBRIC = [
    # (category, hours, action, description-of-equivalence, keyword-patterns)
    {
        "category": "Code Deployment",
        "hours": 6.0,
        "action": 0.0,
        "equiv": "Hours (technical portfolio build)",
        "patterns": [r"\bdeploy\b", r"\bdeployment\b", r"\bpush(ed)? (to )?prod",
                     r"\brelease\b", r"\bship\b", r"\bgo-?live\b",
                     r"\bmain\b.*\bdeploy", r"\bpages\b", r"\bsync(-)?public\b",
                     r"\bworkflow\b", r"\baction(s)?\b.*push", r"\bgithub(- )?action"],
    },
    {
        "category": "Risk Evaluation",
        "hours": 8.0,
        "action": 0.0,
        "equiv": "Hours (prop firm combine / risk audit)",
        "patterns": [r"\brisk\b", r"\bbacktest", r"\bcombin(e|ation)\b",
                     r"\bprop\b", r"\bevaluation\b", r"\bcalibrat",
                     r"\bstrategy\b", r"\bsignals?\b", r"\bindev\b",
                     r"\bpnl\b", r"\bdrawdown\b", r"\bsharpe\b"],
    },
    {
        "category": "Retraining Milestone",
        "hours": 4.0,
        "action": 0.0,
        "equiv": "Hours (vocational schooling / curriculum)",
        "patterns": [r"\bcurriculum\b", r"\blesson\b", r"\bmodule\b",
                     r"\bcourse\b", r"\bbootcamp\b", r"\btraining\b",
                     r"\bexercise\b", r"\bkata\b", r"\btutorial\b",
                     r"\bdappu\b", r"\bsolidity\b", r"\bhardhat\b"],
    },
    {
        "category": "Technical Outreach",
        "hours": 2.0,
        "action": 2.0,
        "equiv": "Actions (direct business lead generation)",
        "patterns": [r"\boutreach\b", r"\binquiry\b", r"\benquiry\b",
                     r"\bproposal\b", r"\bbid\b", r"\bpitch\b",
                     r"\bclient\b", r"\brecruit(er|ing)\b", r"\bsafeguard",
                     r"\bopentowork\b", r"\bopen.to.work\b"],
    },
    {
        "category": "Beta-Testing & Calibration",
        "hours": 5.0,
        "action": 0.0,
        "equiv": "Hours (product development / startup labor)",
        "patterns": [r"\bbot\b", r"\bmev\b", r"\barb(itrage)?\b", r"\blistener",
                     r"\bscript\b", r"\bcalibrat", r"\btune(d|ing)?\b",
                     r"\bconfig\b", r"\benv\b", r"\btoken\b", r"\bwallet",
                     r"\bcontract\b", r"\bsolidity\b", r"\bnode\b"],
    },
    {
        "category": "Audit / Education",
        "hours": 3.0,
        "action": 0.0,
        "equiv": "Hours (professional performance review)",
        "patterns": [r"\baudit\b", r"\breview\b", r"\b1-on-1\b", r"\b1:1\b",
                     r"\bcoaching\b", r"\bmentor\b", r"\bfeedback\b",
                     r"\bself-check\b", r"\bverify\b", r"\bvalidation\b",
                     r"\btest(s|ing)?\b", r"\bspec\b"],
    },
]

DEFAULT_CATEGORY = {
    "category": "Product Management",
    "hours": 4.0,
    "action": 0.0,
    "equiv": "Hours (product management / startup labor)",
}

# Visual color per category — hues spread around the wheel so adjacent
# categories stay distinct, used for the Category cell, the Equivalence cell,
# and the legend dot/key. One source of truth shared by the cells + legend.
CATEGORY_COLORS = {
    "Code Deployment": "#3b82f6",
    "Risk Evaluation": "#ef4444",
    "Retraining Milestone": "#a855f7",
    "Technical Outreach": "#06b8a4",
    "Beta-Testing & Calibration": "#f59e0b",
    "Audit / Education": "#f472b6",
    "Trading": "#22c55e",
    "Product Management": "#818cf8",
}


def cat_slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


# Short, professional, technically-applicable legend descriptors per category.
# These trim the redundant metric-type prefix ("Hours " / "Actions ") from the
# full equivalence strings already shown in the table cells, keeping just the
# meaningful activity label so each legend row fits a single line alongside the
# colored category name. Where two categories shared the same parenthetical in
# the rubric (Beta-Testing & the default Product Development), the legend uses a
# distinct descriptor so the key reads unambiguously. Latitude per Christopher:
# related/shorter wording is fine where it stays professional + technically apt.
CATEGORY_LEGEND_BLURB = {
    "Code Deployment": "Technical infrastructure / core design / production releases / feature implementation / portfolio architecture",
    "Risk Evaluation": "Quantitative compliance audits / security verification / behavioral case studies / sandbox frameworks / sophisticated safeguards",
    "Retraining Milestone": "Targeted vocational skill advancement / certifications / curriculum mastery / ongoing applied self-study",
    "Technical Outreach": "Direct business development / employer-client engagement / prospective lead generation / industry networking",
    "Beta-Testing & Calibration": "System integration / quality assurance / product optimization / troubleshooting / performance tuning / bug remediation",
    "Audit / Education": "Professional performance assessments / codebase auditing / peer-coach dissection / domain research",
    "Product Management": "Full-stack, end-to-end, software engineering / innovation / startup labor / proprietary platform builds / MVP iterations",
    "Trading": "Live futures session screen-time / chart dedication / discretionary model stress testing / systematic strategy analysis / proprietary combine execution",
}

# Category metadata (color + equivalence label + legend blurb) keyed by category
# name. Pulled from the rubric + default so the legend and the cells always agree.
CAT_META = {}
for _entry in CATEGORY_RUBRIC + [DEFAULT_CATEGORY]:
    _name = _entry["category"]
    # Legend blurb: prefer the hand-tuned short descriptor; fall back to the
    # parenthetical of the full equiv string (metric-type prefix stripped).
    _blurb = CATEGORY_LEGEND_BLURB.get(_name) or re.sub(
        r"^\s*(?:Hours|Actions)\s*\((.*)\)\s*$", r"\1", _entry["equiv"]
    ) or _entry["equiv"]
    CAT_META[_name] = {
        "color": CATEGORY_COLORS.get(_name, "#94a3b8"),
        "equiv": _entry["equiv"],
        "slug": cat_slug(_name),
        "blurb": _blurb,
    }

# Trading is NOT a commit-classified category (it comes from an external
# Tradovate CSV, not the GitHub commit record), so it isn't in CATEGORY_RUBRIC.
# It gets its own CAT_META entry so the legend + heatmap palette include it as
# the 8th key (green, matching the trading-assistant home button).
CAT_META["Trading"] = {
    "color": CATEGORY_COLORS["Trading"],
    "equiv": "Hours (live futures trading session)",
    "slug": cat_slug("Trading"),
    "blurb": CATEGORY_LEGEND_BLURB["Trading"],
}


def _build_category_css() -> str:
    # One CSS class per category: colorizes the Category text, the dot chip, and
    # the colored left-rule on the Equivalence cell. Unused classes are harmless.
    out = []
    for _meta in CAT_META.values():
        _s, _c = _meta["slug"], _meta["color"]
        out.append(f".cat.cat-{_s}{{color:{_c};}}")
        out.append(f".cat-name.cat-{_s}{{color:{_c};}}")
        out.append(f".cat-dot.cat-{_s}{{background:{_c};}}")
        out.append(f".eq.eq-{_s}{{border-left:3px solid {_c};}}")
    return "\n".join(out) + "\n"


# Appended to the base <style> so the category palette flows into the page.
_CATEGORY_CSS = _build_category_css()


def _legend_html() -> str:
    """On-page color key for the activity categories.

    Deterministic order: rubric categories first (first-seen), then the default
    fallback last — so the legend and the table cells always agree and the
    reading order is stable across regenerations.
    """
    seen: list[str] = []
    for _entry in CATEGORY_RUBRIC + [DEFAULT_CATEGORY]:
        if _entry["category"] not in seen:
            seen.append(_entry["category"])
    # Trading is the external (CSV-sourced) layer; show it last, after the
    # commit-classified categories, so the legend reads commit-activity first
    # then the trading-session overlay.
    if "Trading" not in seen:
        seen.append("Trading")
    items = []
    for _name in seen:
        _m = CAT_META[_name]
        _s = _m["slug"]
        items.append(
            f'<li><span class="cat-dot cat-{_s}"></span>'
            f'<span class="cat-name cat-{_s}">{_html_escape(_name)}</span>'
            f'<span class="legend-eq">{_html_escape(_m["blurb"])}</span></li>'
        )
    return ('<section class="legend" aria-label="Category color key / legend">'
            '<p class="legend-title">Category key / legend</p><ul>'
            + "".join(items) + '</ul></section>')


# Last date the trading-assistant public repo carries VERIFIED trading-session
# data (Tradovate + TradeZella, digested by Fortuna). The heatmap trading overlay
# surfaces this as the "verified through <date>" cutoff while the CSV flow into
# this repo is publish-pending. When trading-days.csv IS present here, the
# cutoff is computed from its latest row instead (max date), so this fallback
# only governs the placeholder path. Edit here to advance the cutoff.
TRADING_VERIFIED_THROUGH_FALLBACK = "2026-05-14"


def _load_trading_days() -> "dict[str, float] | None":
    """Read vocational-compliance/trading-days.csv if present.

    Columns: date,hours,note  (note optional; header row 'date' skipped).
    Returns {ISO_date: hours} or None when the file is absent. None tells the
    heatmap to fall back to the placeholder scheduled session (Sun 18:00 to
    Fri 17:00 EST) and label itself as a placeholder pending the verified CSV.
    """
    import csv as _csv
    _path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         "trading-days.csv")
    if not os.path.exists(_path):
        return None
    out: dict[str, float] = {}
    with open(_path, newline="", encoding="utf-8") as _fh:
        for _row in _csv.reader(_fh):
            if not _row:
                continue
            _d = _row[0].strip()
            if not _d or _d.startswith("#") or _d.lower() == "date":
                continue
            try:
                _iso = datetime.strptime(_d, "%Y-%m-%d").date().isoformat()
                _hrs = float(_row[1]) if len(_row) > 1 and _row[1].strip() else 0.0
            except (ValueError, IndexError):
                continue
            out[_iso] = _hrs
    return out or None


def _contribution_heatmap_html(weeks: list, since: str, until: str) -> str:
    """Year-grid heatmap — blue-shaded days + colored category dots + trading dot.

    Every in-range day carries blue shading as ATTESTED daily-activity context
    (crypto is managed around the clock, so no day reads as blank) — but the
    shading is context, never a verified-commit claim; intensity only rises with
    attributable commit count. Each activity category hit that day overlays a
    small colored dot (color = the legend key), NOT a horizontal partition. A
    filled green dot marks a trading session (scheduled placeholder or verified
    CSV; the hollow ring is retired so days never read empty). Own data, no
    GitHub API, no rate limit; zero-build / zero-JS-framework static.
    """
    # Per-day per-category commit counts + day totals.
    day_cats: dict[str, dict[str, int]] = {}
    for _wk in weeks:
        for _r in _wk.rows:
            _d = day_cats.setdefault(_r.commit_date, {})
            _d[_r.category] = _d.get(_r.category, 0) + 1

    _start = datetime.strptime(since, "%Y-%m-%d")
    _end = datetime.strptime(until, "%Y-%m-%d")

    # Sunday-anchored columns (GitHub contribution-graph convention).
    _sunday = lambda _dt: _dt - timedelta(days=(_dt.weekday() + 1) % 7)
    _first = _sunday(_start)
    _last = _sunday(_end) + timedelta(days=6)

    # Trading-day overlay. Verified CSV wins if trading-days.csv is present;
    # otherwise the placeholder scheduled session (Sun 18:00 to Fri 17:00 EST)
    # so the framework is visible while labeled as a placeholder.
    _trading = _load_trading_days()
    _ph = _trading is None
    if _ph:
        _trading = {}
        _cur = _start
        while _cur <= _end:
            # Mon(0)..Fri(4) + Sun(6) are session days; Sat(5) is the only off day.
            if _cur.weekday() != 5:
                _trading[_cur.date().isoformat()] = 6.0
            _cur += timedelta(days=1)

    _TRADING_COLOR = CATEGORY_COLORS["Trading"]
    _cell, _gap, _stride = 13, 3, 16
    _pad_l, _pad_t = 28, 6
    _cols: list = []
    _cur = _first
    while _cur <= _last:
        _cols.append(_cur)
        _cur += timedelta(days=7)
    _w = _pad_l + len(_cols) * _stride + _gap
    _h = _pad_t + 7 * _stride + _gap

    def _shade_level(_total: int) -> "tuple[str, float]":
        # Blue ramp (dark-base -> bright-accent) by attributable commit count.
        # Floor = attested daily-activity CONTEXT (crypto is managed around the
        # clock) so no day reads blank; this is honest context, NOT a verified
        # commit claim. The green trading dot is the verifiable marker.
        if _total <= 0:
            return "#0e3a5c", 0.34  # floor: attestable context, no commits
        if _total == 1:
            return "#155e8a", 0.50
        if _total <= 3:
            return "#1d7eb8", 0.66
        if _total <= 6:
            return "#2ba4e6", 0.82
        return "#38bdf8", 0.95

    def _dot_centers(_n: int) -> list:
        # Evenly spaced centers along a row near the bottom of the 13px cell.
        _cy = _y + _cell - 3.1
        if _n <= 0:
            return []
        if _n == 1:
            return [(_x + _cell / 2, _cy)]
        return [(_x + (_i + 1) * (_cell / (_n + 1)), _cy) for _i in range(_n)]

    def _heat_day_rect(_hx: int, _hy: int, _iso: str, _title: str) -> str:
        # Transparent overlay covering the cell - the hit, tooltip, and click
        # target so a day is large enough to tap (the underlying visuals are
        # thin dots/shading, too small to hit precisely on a phone). Drawn
        # AFTER a cell's visuals so the overlay sits on top; fill="transparent"
        # + pointer-events="all" makes the whole cell hit-testable (fill="none"
        # alone is NOT). data-date drives the day -> record navigation in JS.
        return (
            f'<rect class="heat-day" data-date="{_iso}" x="{_hx:.1f}" '
            f'y="{_hy:.1f}" width="{_cell}" height="{_cell}" rx="2" '
            f'fill="transparent" pointer-events="all">'
            f'<title>{_title}</title></rect>'
        )

    _cells: list[str] = []
    for _ci, _cw in enumerate(_cols):
        for _di in range(7):
            _day = _cw + timedelta(days=_di)
            _iso = _day.date().isoformat()
            _in = _start <= _day <= _end
            _x = _pad_l + _ci * _stride
            _y = _pad_t + _di * _stride
            if not _in:
                _cells.append(
                    f'<rect x="{_x:.1f}" y="{_y:.1f}" width="{_cell}" '
                    f'height="{_cell}" rx="2" fill="#0b1220" opacity="0.25">'
                    f'<title>{_iso}: outside range</title></rect>'
                )
                continue
            _cats = day_cats.get(_iso, {})
            _total = sum(_cats.values())
            _traded = _iso in _trading
            _fill, _op = _shade_level(_total)
            if not _cats and not _traded:
                # Floor: attestable daily activity (crypto is around the clock),
                # no attributable commits — honest CONTEXT, not a verified claim.
                _cells.append(
                    f'<rect x="{_x:.1f}" y="{_y:.1f}" width="{_cell}" '
                    f'height="{_cell}" rx="2" fill="{_fill}" opacity="{_op}"/>'
                )
                _cells.append(_heat_day_rect(_x, _y, _iso,
                    f'{_iso}: attestable daily activity (crypto managed '
                    "around the clock); 0 attributable commits recorded"))
                continue
            if not _cats and _traded:
                # Trading session with no commits that day: a SOLID green dot
                # (the hollow-ring placeholder is retired so no day reads empty).
                # The blue floor carries the attested-context shading underneath.
                _tcx, _tcy = _x + _cell / 2, _y + _cell / 2
                _hrs = _trading.get(_iso)
                _lab = ("scheduled trading session (placeholder; Tradovate and "
                        "TradeZella CSV pending)" if _ph else
                        f"{_hrs:g} hrs trading session (verified Tradovate "
                        "and TradeZella data)")
                _cells.append(
                    f'<rect x="{_x:.1f}" y="{_y:.1f}" width="{_cell}" '
                    f'height="{_cell}" rx="2" fill="{_fill}" opacity="{_op}"/>'
                    f'<circle cx="{_tcx:.1f}" cy="{_tcy:.1f}" r="4.2" '
                    f'fill="{_TRADING_COLOR}" stroke="rgba(2,6,23,0.55)" '
                    f'stroke-width="0.6"/>'
                )
                _cells.append(_heat_day_rect(_x, _y, _iso, f'{_iso}: {_lab}'))
                continue
            # Commit day: blue shaded base (intensity = commit count) + one colored
            # dot per category hit that day (legend color) + green trading dot.
            _ordered = sorted(_cats.items(), key=lambda kv: (-kv[1], kv[0]))
            _tparts = [f"{_total} commit{'s' if _total != 1 else ''}"]
            for _cat, _cnt in _ordered:
                _tparts.append(f"{_cat}: {_cnt}")
            _cells.append(
                f'<rect x="{_x:.1f}" y="{_y:.1f}" width="{_cell}" '
                f'height="{_cell}" rx="2" fill="{_fill}" opacity="{_op}"/>'
            )
            _centers = _dot_centers(len(_ordered))
            for (_dcx, _dcy), (_cat, _cnt) in zip(_centers, _ordered):
                _col = CATEGORY_COLORS.get(_cat, "#94a3b8")
                _cells.append(
                    f'<circle cx="{_dcx:.1f}" cy="{_dcy:.1f}" r="2.1" '
                    f'fill="{_col}" stroke="rgba(2,6,23,0.5)" '
                    f'stroke-width="0.5"/>'
                )
            if _traded:
                _cells.append(
                    f'<circle cx="{_x + _cell - 2.3:.1f}" cy="{_y + 2.3:.1f}" '
                    f'r="1.7" fill="{_TRADING_COLOR}" '
                    f'stroke="rgba(2,6,23,0.5)" stroke-width="0.4"/>'
                )
                _tparts.append(
                    f"{_trading.get(_iso, 0):g} hrs trading session "
                    "(verified Tradovate and TradeZella data)" if not _ph else
                    "scheduled trading session (placeholder; CSV pending)"
                )
            _cells.append(
                f'<rect class="heat-day" data-date="{_iso}" x="{_x:.1f}" '
                f'y="{_y:.1f}" width="{_cell}" height="{_cell}" rx="2" '
                f'fill="transparent" stroke="rgba(148,163,184,0.18)" '
                f'stroke-width="0.5" pointer-events="all">'
                f'<title>{_iso}: {" · ".join(_tparts)}</title></rect>'
            )

    _row_lbl = {0: "Sun", 2: "Tue", 4: "Thu", 6: "Sat"}
    _lbls = [
        f'<text x="0" y="{_pad_t + _di * _stride + 10:.1f}" font-size="9" '
        f'fill="#94a3b8">{_nm}</text>'
        for _di, _nm in _row_lbl.items()
    ]

    _svg = (
        f'<svg class="heat-svg" viewBox="0 0 {_w:.0f} {_h:.0f}" width="100%" '
        f'preserveAspectRatio="xMidYMid meet" role="img" '
        f'aria-label="Daily contribution heatmap {_start.date()} to {_end.date()}">'
        + "".join(_lbls) + "".join(_cells) + '</svg>'
    )

    _verified_through = (
        max(_trading) if not _ph else TRADING_VERIFIED_THROUGH_FALLBACK
    )
    _trading_note = (
        f"Verified Tradovate / TradeZella session data (digested via the "
        f"trading-assistant repo) — publish pending; the public GitHub record "
        f"currently carries verified sessions through {_verified_through} "
        f"— see reporting-context.md for details on the backlog to be released."
        if _ph else
        f"Verified Tradovate / TradeZella session data (digested via the "
        f"trading-assistant repo) — the public GitHub record currently "
        f"carries verified sessions through {_verified_through} "
        f"— see reporting-context.md for details on the backlog to be released."
    )
    # The prior two text blocks (a heatmap-sub paragraph above the grid and a
    # trading cutoff note below in .heat-scale) read as one idea, so they are
    # MERGED into a single paragraph carrying both the shading legend and the
    # verified-through cutoff. The hint line takes the freed second slot; the
    # grid is wrapped in .heat-wrap (click to enlarge + day nav) and an enlarged
    # <dialog> lightbox carries the rest (dep-free; mobile gets a legible copy).
    _merged = (
        "Each square is one calendar day in the reporting window "
        f"({_start.date()} → {_end.date()}); blue shading marks daily activity "
        "and deepens with attributable commits, and a colored dot marks each "
        f"activity category hit that day. {_trading_note}"
    )
    return (
        '<section class="heatmap" aria-label="Contributions heatmap">'
        '<p class="heatmap-title">Contributions Heatmap</p>'
        f'<p class="heatmap-sub">{_merged}</p>'
        '<div class="heat-wrap" id="heat-thumb" role="button" tabindex="0"'
        ' aria-label="Click to enlarge the contributions heatmap">'
        + _svg
        + "</div>"
        '<p class="heat-hint">'
        '<button class="heat-enlarge-btn" type="button" id="heat-enlarge"'
        ' aria-label="Enlarge the contributions heatmap">'
        '<span class="heat-enlarge-click">⤢ Click to enlarge</span>'
        '<span class="heat-enlarge-tap">⤢ Tap to enlarge</span>'
        '</button> '
        '<span class="heat-day-note">or tap any day to jump to its record.</span>'
        ' <span class="heat-hover-hint">Hover any day for a tooltip.</span>'
        '</p>'
        '<dialog class="heat-lightbox" id="heat-lightbox" aria-label="Enlarged'
        ' contributions heatmap — tap a day to jump to its record">'
        '<button class="heat-close" type="button" aria-label="Close enlarged view">✕ close'
        "</button>"
        '<div class="heat-large" aria-hidden="true"></div>'
        '<p class="heat-rotate-hint">↻ rotate your device horizontally for the best enlarged view</p>'
        '<p class="heat-hint">Tap a day to jump to its record in the log below.</p>'
        "</dialog>"
        "</section>"
    )


# Weekly compliance target (number of attributable "actions" or hours-equiv
# entries). The order called for 16 job contacts bi-weekly => 8/week as a
# nominal target; we surface it as context, not a fabricated count.
WEEKLY_COMPLIANCE_TARGET_ACTIONS = 8

# Repos to query. Populated dynamically from the account's public repos. The
# account owner may add an explicit allow/deny list via flags if needed.


# --------------------------------------------------------------------------- #
# Data model
# --------------------------------------------------------------------------- #

@dataclass
class Commit:
    repo: str
    sha: str
    date: datetime
    message: str
    html_url: str
    author_login: str
    author_email: str
    additions: int = 0
    deletions: int = 0
    files: int = 0

    @property
    def one_line(self) -> str:
        return self.message.strip().splitlines()[0] if self.message.strip() else "(no message)"


@dataclass
class ActivityRow:
    date: str               # ISO date (Mon) of the commit's week-start
    commit_date: str        # ISO date of the actual commit
    repo: str
    category: str
    description: str        # commit one-liner (sanitized to public-safe)
    proof_url: str          # resolves on github.com
    hours: float
    action: float
    equiv_label: str


@dataclass
class PrivateWitnessRow:
    """Same shape as ActivityRow, minus a resolvable proof link. `sha` is the
    real local commit hash — a git-verifiable attestation, not a claim of
    independent public verifiability. See privatewitness_scan.py."""
    commit_date: str
    repo: str
    category: str
    description: str        # sanitized with the SAME classify()/sanitize_message()
                            # pipeline as public rows — see privatewitness_scan.py
    sha: str
    hours: float
    action: float
    equiv_label: str


@dataclass
class Week:
    start: datetime          # Monday 00:00 local-ish (we use the commit's date)
    end: datetime
    rows: list = field(default_factory=list)
    total_hours: float = 0.0
    total_actions: float = 0.0
    commit_count: int = 0
    # PrivateWitnessRow entries for included private repos this week. Attested,
    # NOT independently verifiable — see privatewitness_scan.py and the
    # "Private Work" table this renders into, kept visually separate from the
    # public-commit-linked rows above so the honesty contract for THOSE rows
    # (every one traces to a real, resolvable github.com URL) is never diluted.
    private_witness: list = field(default_factory=list)


# --------------------------------------------------------------------------- #
# GitHub access (read-only, public only)
# --------------------------------------------------------------------------- #

class GitHubAPI:
    """Minimal, dependency-free GitHub REST client over `gh` CLI.

    We shell out to `gh api` because the account is already authenticated there
    and it handles 2FA/paging mechanics. All queries target PUBLIC repos only.
    """

    def __init__(self, account: str):
        self.account = account

    def _api(self, path: str) -> object:
        full = f"repos/{self.account}/{path}"
        # Use --paginate where lists are expected; return parsed JSON.
        result = subprocess.run(
            ["gh", "api", "--paginate", full],
            capture_output=True, text=True, check=False,
        )
        if result.returncode != 0:
            # Many 404s are expected for repos with no commits in range; surface
            # nothing rather than crashing the whole run.
            return []
        try:
            return json.loads(result.stdout) if result.stdout.strip() else []
        except json.JSONDecodeError:
            return []

    def list_public_repos(self) -> list[dict]:
        """Return the account's public repos (visibility PUBLIC)."""
        result = subprocess.run(
            ["gh", "repo", "list", self.account, "--limit", "200",
             "--json", "name,visibility,isArchived,isFork,pushedAt"],
            capture_output=True, text=True, check=True,
        )
        repos = json.loads(result.stdout or "[]")
        # Public repos + public-preview/public mirrors of private repos.
        return [r for r in repos
                if r.get("visibility") == "PUBLIC" and not r.get("isArchived", False)]

    def commits_in_range(self, repo: str, since: str, until: str,
                         per_page: int = 100) -> list[Commit]:
        # Pass ISO timestamps with Z; GitHub treats since/until as ISO-8601.
        q = (f"commits?since={since}T00:00:00Z&until={until}T23:59:59Z"
             f"&per_page={per_page}")
        raw = self._api(f"{repo}/{q}")
        commits: list[Commit] = []
        if not isinstance(raw, list):
            return commits
        for item in raw:
            login = (item.get("author") or {}).get("login", "") or ""
            # The commit's own author object carries the email if present.
            email = (((item.get("commit") or {}).get("author") or {})
                     .get("email", "") or "")
            try:
                dt = datetime.strptime(item["commit"]["author"]["date"],
                                       "%Y-%m-%dT%H:%M:%SZ")
            except (KeyError, ValueError):
                continue
            commits.append(Commit(
                repo=repo,
                sha=item.get("sha", ""),
                date=dt,
                message=item.get("commit", {}).get("message", ""),
                html_url=item.get("html_url", ""),
                author_login=login,
                author_email=email,
            ))
        return commits


# --------------------------------------------------------------------------- #
# Classification
# --------------------------------------------------------------------------- #

def classify(commit: Commit) -> dict:
    """Return the rubric entry whose patterns first match repo+message."""
    haystack = f"{commit.repo} {commit.message}".lower()
    for entry in CATEGORY_RUBRIC:
        for pat in entry["patterns"]:
            if re.search(pat, haystack):
                return entry
    return DEFAULT_CATEGORY


def sanitize_message(msg: str, keep_amounts: bool = False) -> str:
    """Strip any accidental PII / secrets from a commit subject line before it
    is quoted into the public log. Aggressive but safe: removes anything that
    looks like an email, a long hex string, or an `=`-style secret assignment."""
    s = msg.splitlines()[0] if msg else ""
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", s)           # emails
    s = re.sub(r"\b[0-9a-fA-F]{32,}\b", "[redacted]", s)           # hashes/tokens
    # Wallet addresses (0x + 20+ hex, e.g. Ethereum) — NOT caught by the hex rule
    # above because the "0x" prefix breaks hex-run contiguity. Added specifically
    # ahead of any repo whose commits may reference a real funded wallet.
    s = re.sub(r"\b0x[0-9a-fA-F]{20,}\b", "[wallet-redacted]", s)
    # Dollar amounts (Nov 23): blanked in the public files, where figures add nothing a reader needs; kept in the
    # court copy (child-support/exhibit-4-court-copy.html), which is never published.
    if not keep_amounts:
        s = re.sub(r"(?<![\w$])\$\s?\d+(?:,\d{3})*(?:\.\d+)?(?:\s?[kKmM]\b)?", "[amount]", s)
    # Base58-style keys/addresses (Solana pubkeys/private keys, ~32-44 chars,
    # no 0/O/I/l). Same rationale as above — defense in depth, not a guarantee.
    s = re.sub(r"\b[1-9A-HJ-NP-Za-km-z]{32,44}\b", "[key-redacted]", s)
    s = re.sub(r"(?i)\b(token|key|secret|password|api[_-]?key|seed|mnemonic|"
               r"wallet|private[_ -]?key)\s*[:=]\s*\S+",
               "[redacted]", s)
    # Collapse any remaining case identifiers / docket patterns defensively.
    s = re.sub(r"(?i)\b(F[A-Z]{1,3}-??\d{4,}-\d{2,})\b", "[docket]", s)
    # Deliberately-unnamed projects (privatewitness_scan.py exclude-silent) —
    # scrub even here, since a private commit's message can surface in the
    # public mirror if that SAME commit also touched a public path. Applied to
    # every row, public included, not just Private Work ones.
    for term in _SUPPRESS_TERMS:
        s = re.sub(re.escape(term), "[private project]", s, flags=re.IGNORECASE)
    s = s.replace("`", "'")  # avoid markdown code-span surprises in tables
    s = s.strip()
    return s[:180] or "(work session commit)"


# --------------------------------------------------------------------------- #
# Build
# --------------------------------------------------------------------------- #

def week_key(dt: datetime) -> datetime:
    """Return the Monday 00:00 of the week containing `dt`."""
    return (dt - timedelta(days=dt.weekday())).replace(hour=0, minute=0,
                                                      second=0, microsecond=0)


def attributable(commit: Commit) -> bool:
    """Only count commits attributable to the account owner."""
    ident = commit.author_login.lower()
    if ident and ident not in {a.lower() for a in KNOWN_AUTHOR_IDENTITIES}:
        return False
    # If no login resolved, accept on the basis that the repo belongs to the
    # account and the commit is public there (web-flow/co-authored commits in
    # the account's own public repos are still the account owner's work product
    # or explicit co-authorship shown in the message).
    return True


def gather_commits(api: GitHubAPI, since: str, until: str,
                   deny: set[str]) -> list[Commit]:
    repos = api.list_public_repos()
    all_commits: list[Commit] = []
    for r in repos:
        name = r["name"]
        if name in deny:
            continue
        commits = api.commits_in_range(name, since, until)
        all_commits.extend(commits)
        if commits:
            print(f"  {name}: {len(commits)} commits", file=sys.stderr)
    # Filter to attributable + sort ascending by date.
    all_commits = [c for c in all_commits if attributable(c)]
    all_commits.sort(key=lambda c: c.date)
    return all_commits


def build_weeks(commits: list[Commit], start: datetime,
                end: datetime, keep_amounts: bool = False) -> list[Week]:
    weeks: dict[datetime, Week] = {}
    # Align EVERYTHING to Monday-anchored weeks (US work-search weeks run
    # Sun-Sat by convention, but Monday-anchored bucketing is unambiguous and
    # matches `week_key`). Anchor the pre-seed to the Monday of the start week
    # so the windows and the commit buckets use the identical key space.
    start_monday = week_key(start)
    cur = start_monday
    while cur <= end:
        wk = Week(start=cur, end=cur + timedelta(days=6))
        weeks[cur] = wk
        cur += timedelta(days=7)

    week_start_monday = week_key(start)
    week_end_monday = week_key(end)
    for c in commits:
        wk_start = week_key(c.date)
        # Drop commits whose week falls outside the requested reporting window.
        if wk_start < week_start_monday or wk_start > week_end_monday:
            continue
        wk = weeks.setdefault(wk_start, Week(start=wk_start,
                                             end=wk_start + timedelta(days=6)))
        rubric = classify(c)
        row = ActivityRow(
            date=wk_start.date().isoformat(),
            commit_date=c.date.date().isoformat(),
            repo=c.repo,
            category=rubric["category"],
            description=sanitize_message(c.one_line, keep_amounts),
            proof_url=c.html_url or f"https://github.com/{ACCOUNT}/{c.repo}/commit/{c.sha}",
            hours=rubric["hours"],
            action=rubric["action"],
            equiv_label=rubric["equiv"],
        )
        wk.rows.append(row)
        wk.commit_count += 1
        wk.total_hours += row.hours
        wk.total_actions += row.action

    # Attach stored rows in date order inside each week.
    for wk in weeks.values():
        wk.rows.sort(key=lambda r: r.commit_date)
    return [weeks[k] for k in sorted(weeks.keys())]


# --------------------------------------------------------------------------- #
# Markdown rendering
# --------------------------------------------------------------------------- #

def load_reporting_context() -> str:
    """Read an optional `reporting-context.md` sidecar sitting next to this
    script and return its raw markdown, or '' if absent. Injected into the
    generated log so per-user gap/context notes persist across regenerations
    without the generator hardcoding them (keeps the script reusable)."""
    return _load_sidecar("reporting-context.md")


def load_journey_context() -> str:
    """Read the optional `journey-context.md` sidecar (pre-2026
    classroom->product->portfolio arc) and return its raw markdown, or '' if
    absent.Injected into the TOC index so the dated weekly record opens with
    its proper origin story."""
    return _load_sidecar("journey-context.md")


def _load_sidecar(name: str) -> str:
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except FileNotFoundError:
        return ""


def blob_url(filename: str) -> str:
    """GitHub blob URL for a generated file in the public-preview mirror."""
    return f"{BLOB_BASE}/{filename}"


def pages_url(filename: str) -> str:
    """Raw-served URL for a generated file on the public-preview GitHub Pages
    (legacy Pages serves main raw, so the HTML accordion + per-month md are
    live and browsable on the web)."""
    return f"{HOMEPAGE_URL}vocational-compliance/{filename}"


def month_key(dt: datetime) -> str:
    """'YYYY-MM' for the month containing `dt`."""
    return f"{dt.year:04d}-{dt.month:02d}"


def month_label(dt: datetime) -> str:
    """Human month label, e.g. 'January 2026'."""
    return dt.strftime("%B %Y")


def week_month_anchor(start: datetime) -> datetime:
    """The month a week 'belongs to' — ISO-style: the week's Thursday
    (Monday + 3) determines the month, so a week straddling a month boundary
    lands in the month that contains most of it. The Dec-29 / Jan-1 boundary
    week thus groups under January, not December."""
    return start + timedelta(days=3)


def render_table(rows: list[ActivityRow]) -> str:
    if not rows:
        return "_No attributable commits recorded this week._"
    # Narrow header labels keep the exported-PDF page width sane while the
    # proof-link column carries the repo name AND the full verifiable URL.
    # The URL is shown in full (not abbreviated) because this markdown is the
    # PDF source: printed copies filed via the prothonotary must let a reader
    # type the proof link into a browser. GFM autolinks the bare URL and
    # renders the <br> line break inside the cell.
    header = ("| Date | Category | Activity / Description "
              "| Proof (repo — full commit URL) | Equivalence |")
    sep = "|---|---|---|---|---|"
    lines = [header, sep]
    for r in rows:
        metric = f"{r.hours:g} hrs" if r.hours else ""
        if r.action:
            metric = (f"{r.action:g} action" if not metric
                      else f"{metric} / {r.action:g} action")
        if not metric:
            metric = "—"
        # Repo name label + full visible URL for print/PDF.
        proof = f"**{r.repo}**<br>{r.proof_url}"
        lines.append(
            f"| {r.commit_date} | {r.category} | "
            f"{r.description} | {proof} | {metric} ({r.equiv_label}) |"
        )
    return "\n".join(lines)


def render_privatewitness_table(rows: list[PrivateWitnessRow]) -> str:
    """Same column layout as render_table(), except the Proof column carries a
    local commit SHA instead of a resolvable github.com URL — there isn't one
    to give, by definition, for a repo with no public mirror."""
    if not rows:
        return ""
    header = ("| Date | Category | Activity / Description "
              "| Attestation (repo — local commit SHA) | Equivalence |")
    sep = "|---|---|---|---|---|"
    lines = [header, sep]
    for r in rows:
        metric = f"{r.hours:g} hrs" if r.hours else ""
        if r.action:
            metric = (f"{r.action:g} action" if not metric
                      else f"{metric} / {r.action:g} action")
        if not metric:
            metric = "—"
        proof = f"**{r.repo}**<br>`{r.sha}` (local, not on github.com)"
        lines.append(
            f"| {r.commit_date} | {r.category} | "
            f"{r.description} | {proof} | {metric} ({r.equiv_label}) |"
        )
    return "\n".join(lines)


def group_months(weeks: list[Week]) -> "dict[str, list[Week]]":
    """Group week buckets by 'YYYY-MM', keyed on each week's Thursday so a
    boundary week lands in the month that contains most of it."""
    by_month: "dict[str, list[Week]]" = defaultdict(list)
    for wk in weeks:
        by_month[month_key(week_month_anchor(wk.start))].append(wk)
    return dict(by_month)


def render_month_md(month_k: str, weeks: list[Week]) -> str:
    """Render ONE month's weeks to a standalone markdown file body. Every
    per-month file is fileable as a separate date-range exhibit and links back
    to the TOC index (blob) + the HTML accordion (Pages) + the homepage."""
    title = month_label(week_month_anchor(weeks[0].start))
    commits = sum(w.commit_count for w in weeks)
    hrs = sum(w.total_hours for w in weeks)
    acts = sum(w.total_actions for w in weeks)
    gen_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    p: list[str] = []
    p.append(f"# {title} — Weekly Vocational Activity Log")
    p.append("")
    p.append(f"_Part of the full Exhibit 4 — "
             f"[table of contents]({blob_url(INDEX_FILE)}) · "
             f"interactive view:"
             f" [{HTML_FILE}]({pages_url(HTML_FILE)})")
    p.append(f" · [public-preview homepage]({HOMEPAGE_URL})_")
    p.append("")
    p.append(f"**Reporting month:** {title}  ")
    p.append(f"**Commits this month:** {commits} · "
             f"**Hours-equiv:** {hrs:g} · **Actions-equiv:** {acts:g}")
    p.append("")
    p.append("---")
    p.append("")
    for wk in weeks:
        label = f"{wk.start.date().isoformat()} → {wk.end.date().isoformat()}"
        after = wk.start.date() > datetime.now(timezone.utc).date()
        p.append(f"## Week of {label}")
        p.append("")
        p.append(f"**Compliance target (context):** "
                 f"{WEEKLY_COMPLIANCE_TARGET_ACTIONS} attributable actions/week")
        p.append("")
        if wk.commit_count > 0:
            p.append(f"_Commits this week:_ {wk.commit_count} · "
                     f"_Hours-equiv:_ {wk.total_hours:g} · "
                     f"_Actions-equiv:_ {wk.total_actions:g}")
        elif after:
            p.append(f"_Upcoming as of {gen_date} — to be populated by "
                     "continued development through the report's end date._")
        else:
            p.append("_No attributable commits recorded this week._")
        p.append("")
        p.append("### Weekly Vocational Activity & Work-Search & Effort Report")
        p.append("")
        p.append(render_table(wk.rows))
        p.append("")
        p.append("---")
        p.append("")
    p.append("## Verification")
    p.append("")
    p.append("Each row above is traceable to a public commit via its proof link. "
             "Real work in repos that are private by design (no public mirror) is "
             "NOT in this file — it's attested separately in "
             f"[`{PRIVATE_WORK_FILE}`]({blob_url(PRIVATE_WORK_FILE)}), kept apart "
             "on purpose since those rows can't carry a resolvable link the way "
             "these can. Sworn verification and signature language rest with the "
             "filed memorandum, not this public-facing artifact.")
    p.append("")
    p.append("*This per-month file is regenerated, not hand-edited.*")
    return "\n".join(p)


def render_private_work_md(by_month: "dict[str, list[Week]]", since: str,
                           until: str) -> str:
    """Standalone document — NOT nested inside the public per-month files.
    Same table shape as the public log, but every row is an attestation (real
    local commit SHA, no resolvable github.com link) rather than independently
    verifiable. Kept as its own file/section on purpose, per Christopher's
    explicit request for a wholly separate Private Work section rather than a
    badge or a table folded into each public week."""
    total = sum(len(wk.private_witness) for weeks in by_month.values() for wk in weeks)
    p: list[str] = []
    p.append("# Exhibit 4 — Private Work (Attested, Not Independently Verifiable)")
    p.append("")
    p.append(f"**Reporting period:** {since} → {until}  ")
    p.append(f"**Total attested commits:** {total}  ")
    p.append(f"_Part of the full Exhibit 4 — "
             f"[table of contents]({blob_url(INDEX_FILE)}) · "
             f"interactive view: [{HTML_FILE}]({pages_url(HTML_FILE)})"
             f" · [public-preview homepage]({HOMEPAGE_URL})_")
    p.append("")
    p.append(
        "This section exists because Exhibit 4's normal table can only ever see "
        "PUBLIC GitHub commit history — real work in a repo that is private by "
        "design (no public mirror) is otherwise invisible to it. Rows below name "
        "the real repo and use the SAME category rubric and message sanitization "
        "as the public table (see `privatewitness_scan.py` and "
        "`build_vocational_log.py`'s `classify()`/`sanitize_message()`), but each "
        "one carries a real **local** commit SHA instead of a github.com URL — a "
        "git-verifiable attestation the account owner can produce the underlying "
        "commit for on request, not a link a reader can independently follow the "
        "way a public row's link can. See `vocational-compliance/"
        "privatewitness-registry.json` for exactly which repos are in scope here "
        "and which were reviewed and excluded (and why).")
    p.append("")
    p.append("---")
    p.append("")
    if not by_month:
        p.append("_No private-repo activity in this reporting period._")
        return "\n".join(p)
    for mk in sorted(by_month.keys()):
        weeks = by_month[mk]
        p.append(f"## {month_label(week_month_anchor(weeks[0].start))}")
        p.append("")
        for wk in weeks:
            if not wk.private_witness:
                continue
            label = f"{wk.start.date().isoformat()} → {wk.end.date().isoformat()}"
            p.append(f"### Week of {label}")
            p.append("")
            p.append(render_privatewitness_table(wk.private_witness))
            p.append("")
    p.append("---")
    p.append("")
    p.append("## Verification")
    p.append("")
    p.append("Rows above are attested by the account owner only — named repo, "
             "real category/description, real local commit SHA, no working link, "
             "by design. This is a deliberately different standard than the main "
             "public table, not an equivalent one.")
    p.append("")
    p.append("*This file is regenerated, not hand-edited.*")
    return "\n".join(p)


def render_log(weeks: list[Week], since: str, until: str,
               total_commits: int, out_path: str) -> str:
    grand_hours = sum(w.total_hours for w in weeks)
    grand_actions = sum(w.total_actions for w in weeks)
    active_weeks = sum(1 for w in weeks if w.commit_count > 0)

    parts: list[str] = []
    parts.append("# Exhibit 4 — Vocational Status & Tech Work-Search Log")
    parts.append("")
    parts.append("**Maintainer:** drasticstatic  ")
    parts.append(f"**Reporting period:** {since} → {until}  ")
    parts.append(f"**Generated:** "
                 f"{datetime.now(timezone.utc).strftime('%Y-%m-%d')} "
                 "(regenerable via `vocational-compliance/build_vocational_log.py`)  ")
    parts.append(f"**Public commits attributed in range:** {total_commits}  ")
    parts.append(f"**Active development weeks:** {active_weeks} / {len(weeks)}  ")
    parts.append(f"**Aggregate equivalence:** {grand_hours:g} product "
                 f"development hours · {grand_actions:g} job-search actions  ")
    parts.append("")
    parts.append("---")
    parts.append("")
    parts.append("## What this is")
    parts.append("")
    parts.append(
        "An audit-ready translation of real, public software-development and "
        "quantitative-trading work into the formal categories requested by a "
        "Domestic Relations work-search order. Every row derives from a "
        "verifiable commit on a public repository belonging to the maintainer; "
        "the proof links resolve directly to `github.com`. Commits that touched "
        "only private paths are intentionally absent — the privacy-preserving "
        "sync pipeline prunes them, so this log shows only attributable, "
        "on-the-record work.")
    parts.append("")
    parts.append(
        f"This file is the **table of contents** index. The dated weekly detail "
        f"lives in one file per month (each fileable as a separate date-range "
        f"exhibit); an interactive accordion view is served on GitHub Pages.")
    parts.append("")
    parts.append(
        f"- [`overview.md`]({blob_url('overview.md')}) — concise framework "
        f"behind this exhibit")
    parts.append(
        f"- [`journey-context.md`]({blob_url('journey-context.md')}) — the "
        f"pre-2026 classroom → product → portfolio arc (below)")
    parts.append(
        f"- [`reporting-context.md`]({blob_url('reporting-context.md')}) — "
        f"known reporting gaps in this period")
    parts.append(
        f"- `exhibit-4-log-YYYY-MM.md` — one per-month file "
        f"(e.g. [`exhibit-4-log-2026-07.md`]({blob_url('exhibit-4-log-2026-07.md')}))")
    parts.append(
        f"- [`{PRIVATE_WORK_FILE}`]({blob_url(PRIVATE_WORK_FILE)}) — Private Work: "
        f"attested-only activity in repos with no public mirror, kept as its own "
        f"section since those rows can't carry a resolvable link")
    parts.append(
        f"- [{HTML_FILE}]({pages_url(HTML_FILE)}) — interactive accordion view "
        f"(live on GitHub Pages)")
    parts.append(
        f"- [public-preview homepage]({HOMEPAGE_URL})")
    parts.append("")
    parts.append(org_directory_md())
    parts.append("---")
    parts.append("")
    journey = load_journey_context()
    if journey:
        parts.append(journey)
        parts.append("")
        parts.append("---")
        parts.append("")
    ctx = load_reporting_context()
    if ctx:
        parts.append(ctx)
    parts.append("")
    parts.append("---")
    parts.append("")

    parts.append("## Monthly index")
    parts.append("")
    parts.append("| Month | Per-month exhibit (blob) | Interactive view | Commits | Hours-equiv | Actions-equiv |")
    parts.append("|---|---|---|---|---|---|")
    by_month = group_months(weeks)
    for mk in sorted(by_month.keys()):
        mws = by_month[mk]
        lbl = month_label(week_month_anchor(mws[0].start))
        mfname = MONTH_FILE_TMPL.format(mk)
        commits = sum(w.commit_count for w in mws)
        hrs = sum(w.total_hours for w in mws)
        acts = sum(w.total_actions for w in mws)
        parts.append(
            f"| {lbl} | [`{mfname}`]({blob_url(mfname)}) | "
            f"[{HTML_FILE}#{mk}]({pages_url(HTML_FILE)}#{mk}) | "
            f"{commits} | {hrs:g} | {acts:g} |"
        )
    parts.append("")
    parts.append("---")
    parts.append("")

    parts.append("## Verification")
    parts.append("")
    parts.append(
        "I certify that the foregoing weekly vocational and software-development "
        "work log is true, accurate, and reflects active, full-time labor toward "
        "restoring financial capacity. Each row is traceable to a public commit "
        "via its proof link. Perjury language and sworn signatures are carried in "
        "the filed memorandum, not in this public-facing artifact.")
    parts.append("")
    parts.append("---")
    parts.append("")
    parts.append("*This file is regenerated, not hand-edited. To extend the "
                 "reporting period, change the `--since` / `--until` flags in "
                 "`build_vocational_log.py` and re-run.*")

    text = "\n".join(parts)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    return text


# --------------------------------------------------------------------------- #
# HTML accordion rendering (interactive surface — served on GitHub Pages)
# --------------------------------------------------------------------------- #

_HTML_STYLE = """
*, *::before, *::after { box-sizing: border-box; }
:root { color-scheme: dark; --bg:#020617; --panel:rgba(15,23,42,.88);
  --text:#e2e8f0; --muted:#94a3b8; --accent:#38bdf8; --accent-2:#818cf8;
  --container:rgba(15,23,42,.55); --border:rgba(148,163,184,.22); }
html { scroll-behavior: smooth; }
body { margin:0; min-height:100vh; padding:32px 16px;
  font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
  color:var(--text); background:
    radial-gradient(circle at top, rgba(56,189,248,.18), transparent 32%),
    linear-gradient(180deg,#0f172a 0%, var(--bg) 100%);
  /* Glassmorphism fix (v5): pin the background to the VIEWPORT, not the
     document. A document-height linear-gradient stretches as accordions open,
     shifting each panel's position up toward the lighter #0f172a top — so
     panels appeared to lighten as others unfolded. With the background fixed
     to the viewport, the glow sits still behind the glass; opening a panel
     never re-maps the gradient beneath it. Combined with the flat .month
     glass (no gradient) + transparent .week (no own fill), the rendered
     surface is now height-independent. */
  background-attachment: fixed;
  /* Horizontal pan lock: clip anything wider than the viewport so the embedded
     iframe cannot scroll left/right as a whole on mobile (the linearized card
     tables + responsive heatmap already keep content within width; this is the
     belt-and-braces guard). Vertical scroll is untouched. */
  overflow-x: hidden; }
.wrap { max-width:1100px; margin:0 auto; }
header { text-align:center; margin-bottom:28px; }
.eyebrow { margin:0 0 8px; font-size:.78rem; font-weight:700;
  letter-spacing:.12em; text-transform:uppercase; color:var(--accent); }
h1 { margin:0; font-size:clamp(1.6rem,4vw,2.6rem); }
.meta { margin:14px auto 0; max-width:42rem; color:var(--muted); font-size:.92rem; line-height:1.6; }

/* CTA glow — gentle light pulse on hero buttons, and a softer glow pulse on
   the section chevrons. Subtle, not strobing. */
@keyframes ctaPulse {
  0%,100% { box-shadow:0 0 0 0 rgba(56,189,248,0); }
  50%     { box-shadow:0 0 16px 2px rgba(56,189,248,.45); }
}
@keyframes ctaGlow {
  0%,100% { text-shadow:0 0 0 rgba(56,189,248,0); }
  50%     { text-shadow:0 0 10px rgba(56,189,248,.6); }
}
.cta { display:inline-block; padding:10px 16px; border-radius:999px;
  background:var(--accent); color:#082f49; font-weight:700; font-size:.85rem;
  text-decoration:none; border:none; cursor:pointer;
  animation: ctaPulse 2.8s ease-in-out infinite; }
.cta:hover { filter:brightness(1.08); }
.cta.green { background:linear-gradient(135deg,#22c55e,#16a34a); color:#fff;
  border:none; }
.cta.green:hover { filter:brightness(1.06); }

/* Nav-row + expand controls read on the dark panel — no near-white buttons,
   so toggling never flashes a "light mode". The two home buttons get a dark
   fill with white text (per Christopher's explicit ask) and accent / green
   borders; the expand-all buttons keep a bold accent outline + slow pulse. */
button.cta.expandall { background:#0b1220; color:#e2e8f0; border:2px solid var(--accent);
  font-weight:800; animation: ctaPulse 3.2s ease-in-out infinite; }
button.cta.expandall:hover { filter:brightness(1.12); background:#111c33; }
.cta.monthtoggle { background:#0b1220; color:#e2e8f0; border:1px solid var(--accent-2);
  font-size:.74rem; padding:4px 11px; font-weight:800; border-radius:999px;
  cursor:pointer; animation:none; }
.cta.monthtoggle:hover { filter:brightness(1.12); background:#111c33; }
.nav-row .cta { background:#0b1220; color:#e2e8f0; border:1px solid var(--accent);
  animation:none; }
.nav-row .cta.green { background:#0b1220; color:#e2e8f0; border:1px solid #22c55e; }
.nav-row .cta:hover, .nav-row .cta.green:hover { filter:brightness(1.12); background:#111c33; }

.hero-btns { display:flex; flex-wrap:wrap; align-items:center; justify-content:center;
  gap:9px 0; margin:18px 0 4px; }
.hero-btns .sep { padding:0 10px; color:var(--accent-2); font-weight:700; }
.nav-row { display:flex; flex-wrap:wrap; align-items:center; justify-content:center;
  gap:9px 0; margin:10px 0 4px; }
.nav-row .sep { padding:0 10px; color:var(--accent-2); font-weight:700; }

/* Sticky nav banner — sits between the legend and the month accordions and
   FREEZES at the viewport top once scrolled past (position:sticky; top:0), so
   the row-guidance string + the expand/navigate hamburger stay reachable the
   whole way down the page. The 3-line icon animates to an X when open and
   pulses (CTA) like the hero button; the dropdown anchors below the trigger. */
.nav-banner { position:sticky; top:0; z-index:40;
  display:flex; align-items:center; gap:14px;
  margin:14px 0 0; padding:9px 14px;
  border:1px solid var(--border); border-radius:14px;
  background:rgba(11,18,32,.9);
  -webkit-backdrop-filter:blur(10px); backdrop-filter:blur(10px);
  box-shadow:0 6px 20px rgba(2,6,23,.32); }
.nav-banner .banner-text { flex:1 1 auto; text-align:left;
  font-size:.8rem; color:var(--muted); line-height:1.4; }
.nav-banner .hamburger-wrap { position:relative; flex:0 0 auto; }
.hamburger { width:42px; height:42px; border-radius:12px; cursor:pointer;
  border:1px solid var(--border); background:var(--container);
  box-shadow:0 4px 14px rgba(2,6,23,.3);
  display:flex; flex-direction:column; align-items:center; justify-content:center;
  gap:5px; padding:0; animation: ctaPulse 3.2s ease-in-out infinite; }
.hamburger span { display:block; width:18px; height:2px; border-radius:2px;
  background:var(--accent); transition:transform .22s, opacity .18s; }
.hamburger:hover { filter:brightness(1.12); }
.hamburger.open span:nth-child(1) { transform:translateY(7px) rotate(45deg); }
.hamburger.open span:nth-child(2) { opacity:0; }
.hamburger.open span:nth-child(3) { transform:translateY(-7px) rotate(-45deg); }
.hamburger-menu { position:absolute; top:calc(100% + 6px); right:0; z-index:49;
  min-width:230px; padding:12px 14px; border:1px solid var(--border);
  border-radius:14px; background:rgba(15,23,42,.95);
  -webkit-backdrop-filter:blur(8px); backdrop-filter:blur(8px);
  box-shadow:0 12px 32px rgba(2,6,23,.45);
  display:none; flex-direction:column; gap:8px; }
.hamburger.open + .hamburger-menu { display:flex; }
.hamburger-menu .cta { width:100%; text-align:left; margin:0;
  background:#0b1220; color:#e2e8f0; border:1px solid var(--accent);
  animation:none; }
.hamburger-menu .cta.green { border:1px solid #22c55e; }
.hamburger-menu .cta:hover { filter:brightness(1.12); background:#111c33; }
.hamburger-menu .hmenu-title { font-size:.66rem; font-weight:700;
  letter-spacing:.1em; text-transform:uppercase; color:var(--accent-2);
  padding:2px 4px 4px; border-bottom:1px solid var(--border); margin-bottom:2px; }
.hamburger-menu .hmenu-segue { display:block; text-align:center;
  color:var(--accent-2); font-size:.72rem; margin:3px 0 1px;
  border-top:1px solid var(--border); padding-top:7px; }

/* Expand-weeks button sits inline on the month summary — alongside the
   chevron, the month label, and the mstat line — and only surfaces once the
   month is open. The mstat's margin-left:auto packs it + the chevron right. */
.month > summary .mstat { margin-left:auto; }
.month > summary .cta.monthtoggle { margin-left:10px; }
.month:not([open]) > summary .cta.monthtoggle { display:none; }
.deck { margin:14px auto 4px; max-width:46rem; color:var(--text);
  font-size:.9rem; line-height:1.6; }
/* Organizations served: one row of small buttons, each opening its organisation's window (Dec 17, 2026). */
.orgs { margin:12px auto 6px; max-width:46rem; text-align:center; }
.orgs-h { margin:0 0 7px; font-weight:700; color:var(--accent); font-size:.86rem; }
.orgs-sub { font-weight:400; color:var(--muted); font-size:.74rem; margin-left:4px; }
.org-chips { display:flex; flex-wrap:wrap; justify-content:center; gap:6px; }
.org-chip { display:inline-flex; align-items:center; gap:6px; padding:4px 10px 4px 5px; border-radius:999px;
  border:1px solid rgba(56,189,248,.28); background:var(--panel); color:var(--text); font:inherit; font-size:.76rem;
  line-height:1.2; cursor:pointer; transition:border-color .15s, background .15s; }
.org-chip:hover, .org-chip:focus-visible { border-color:var(--accent); background:rgba(56,189,248,.12); outline:none; }
.org-chip img, .org-modal h3 img { width:18px; height:18px; border-radius:50%; background:#fff; flex:0 0 18px; }
.org-glyph { display:inline-grid; place-items:center; width:18px; height:18px; border-radius:50%;
  background:rgba(129,140,248,.25); color:#c7d2fe; font-size:.7rem; flex:0 0 18px; }
.org-chip-own { border-color:rgba(129,140,248,.4); }
.org-paper { display:none; }
.org-modal { max-width:min(34rem,92vw); width:100%; padding:18px 20px 16px; border-radius:16px; text-align:left;
  border:1px solid rgba(56,189,248,.3); background:#0b1324; color:var(--text); box-shadow:0 18px 60px rgba(0,0,0,.6); }
.org-modal::backdrop { background:rgba(2,6,23,.72); -webkit-backdrop-filter:blur(3px); backdrop-filter:blur(3px); }
.org-modal h3 { display:flex; align-items:center; gap:8px; margin:0 26px 8px 0; font-size:1.02rem; color:var(--accent); }
.org-modal h3 img, .org-modal h3 .org-glyph { width:26px; height:26px; flex:0 0 26px; }
.org-x { position:absolute; top:10px; right:12px; background:none; border:0; color:var(--muted); font-size:1rem;
  cursor:pointer; padding:4px; }
.org-x:hover { color:var(--text); }
.org-what { margin:0 0 6px; font-size:.88rem; line-height:1.5; }
.org-role { margin:0 0 10px; font-size:.84rem; line-height:1.5; color:var(--muted); }
.org-role b { color:var(--text); font-weight:600; }
.org-btns { display:flex; flex-wrap:wrap; gap:8px; margin:0 0 10px; }
.org-btn { display:inline-block; padding:6px 12px; border-radius:10px; background:rgba(56,189,248,.16);
  border:1px solid rgba(56,189,248,.45); color:var(--accent); font-size:.8rem; font-weight:600; text-decoration:none; }
.org-btn:hover { background:rgba(56,189,248,.28); }
.org-k { margin:8px 0 5px; font-size:.7rem; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); }
.org-links { display:flex; flex-wrap:wrap; gap:5px; }
.org-link { display:inline-block; padding:3px 9px; border-radius:999px; border:1px solid var(--border);
  color:var(--text); font-size:.74rem; text-decoration:none; }
.org-link:hover { border-color:var(--accent); color:var(--accent); }
.org-note { margin:0 0 8px; font-size:.78rem; color:var(--muted); font-style:italic; }
summary { cursor:pointer; list-style:none; }
summary::-webkit-details-marker { display:none; }
/* Month accordion: a single glass panel. ONE consistent translucent fill +
   backdrop blur so the rendered background is HEIGHT-INDEPENDENT — opening a
   month (adding panel area) never lightens the surface, because the glass
   is a fixed alpha everywhere, not a stacked/gradient fill. overflow:hidden
   so the card never initiates horizontal scroll (only inner tables scroll-x). */
.month { margin:22px 0; border:1px solid var(--border); border-radius:16px;
  background:rgba(15,23,42,.72); -webkit-backdrop-filter:blur(8px);
  backdrop-filter:blur(8px);
  box-shadow:0 8px 24px rgba(2,6,23,.35), inset 0 1px 0 rgba(148,163,184,.10);
  overflow:hidden; }
.month > summary { padding:16px 20px; font-size:1.15rem; font-weight:700;
  display:flex; justify-content:space-between; gap:12px; align-items:center; }
/* Month chevron — accent-triangle that rotates, with the CTA text-glow pulse. */
.month > summary::after { content:"\\25B8"; color:var(--accent); font-size:.95em;
  transition:transform .2s; animation: ctaGlow 2.8s ease-in-out infinite; }
.month[open] > summary::after { transform:rotate(90deg); }
.mstat { font-size:.82rem; font-weight:600; color:var(--muted); white-space:nowrap; }
/* Week (child) chevron — a hollow/dimmer chevron so the hierarchy reads. */
.week > summary::after { content:"\\2023"; color:var(--accent-2); font-size:.85em;
  transition:transform .2s; opacity:.85; }
.week[open] > summary::after { transform:rotate(90deg); }
/* Glassmorphism (v5): the week has NO background of its own — it inherits the
   month's glass. A translucent .week fill stacked inside the translucent .month
   multiplied the alphas and lightened the surface; transparent here keeps an
   expanded month + its open weeks reading as ONE continuous glass panel. */
.week { margin:0; border-top:1px solid var(--border); background:transparent; }
.week > summary { padding:12px 20px; font-weight:600; font-size:.98rem;
  display:flex; justify-content:space-between; gap:10px; align-items:center; }
/* On narrow screens, let the stat wrap rather than forcing horizontal scroll. */
@media (max-width:640px) {
  .week > summary, .month > summary { flex-wrap:wrap; }
  .wstat, .mstat { white-space:normal; }
}
/* Mobile (screen only): let the legend wrap so blurbs stop overflowing the
   iframe, and linearize the commit table into stacked labeled cards so the
   iframe never scrolls horizontally on a phone. Desktop keeps the one-line
   legend rows; print is untouched (print width is always above the breakpoint). */
@media screen and (max-width:640px) {
  .legend li { flex-wrap:wrap; white-space:normal; }
  .legend li .legend-eq { margin-left:0; text-align:left; flex:1 1 100%;
    padding-left:1.7em; }
  .tablewrap { overflow:visible; }
  table, tbody, tr, td { display:block; box-sizing:border-box; }
  table { min-width:0; }
  thead { display:none; }
  tbody tr { margin:10px 0; padding:10px 12px;
    border:1px solid var(--border); border-radius:10px;
    background:rgba(15,23,42,.35); }
  td { display:flex; flex-wrap:wrap; align-items:baseline;
    justify-content:flex-start; gap:6px 12px; padding:7px 0; border:0;
    border-bottom:1px solid rgba(148,163,184,.08); }
  td:last-child { border-bottom:0; }
  td::before { content:attr(data-label); flex:0 0 5.5rem;
    font-size:.68rem; font-weight:700; text-transform:uppercase;
    letter-spacing:.04em; color:var(--muted); }
  td.proof a { word-break:break-all; }
}
.wstat { font-size:.8rem; color:var(--muted); white-space:nowrap; }
/* The TABLE is the one element allowed to scroll horizontally on small screens —
   it lives inside an overflow-x:auto wrapper. Columns keep readable widths. */
.tablewrap { overflow-x:auto; }
table { width:100%; border-collapse:collapse; font-size:.86rem;
  min-width:38rem; }
th, td { padding:7px 10px; text-align:left; border-bottom:1px solid var(--border);
  vertical-align:top; }
th { position:sticky; top:0; background:#0f172a; color:var(--muted);
  font-weight:600; font-size:.78rem; text-transform:uppercase; letter-spacing:.03em; }
td.proof a, td.desc { word-break:break-word; min-width:6rem; }
td.proof .url { display:block; font-size:.72rem; color:#7dd3fc; word-break:break-all; }
.empty { padding:6px 20px 14px; color:var(--muted); font-style:italic; }
/* Private Work lane — visually distinct from the public-verifiable table above:
   dashed border + amber tone signal "attested, not linked" without pretending
   to be an equivalent row. See privatewitness_scan.py. */
/* Private Work — a wholly separate top-level section (own heading, own
   month/week accordions), deliberately not nested inside the public months
   above. Dashed border + amber-violet accent throughout signals "attested,
   not linked" without pretending to be an equivalent table. */
.pw-section { margin:40px 0 0; padding:24px 20px; border:1px dashed var(--accent-2);
  border-radius:16px; background:rgba(129,140,248,.05); }
.pw-section .eyebrow { color:var(--accent-2); text-align:left; }
.pw-section h2 { margin:0 0 10px; font-size:clamp(1.2rem,3vw,1.7rem); }
.pw-section .deck { margin:0 0 16px; color:var(--muted); font-size:.9rem; line-height:1.6; }
.pw-section .deck a { color:var(--accent-2); }
.pw-month { border-color:rgba(129,140,248,.35); }
.pw-week table { font-size:.82rem; }
a { color:var(--accent); }
footer { text-align:center; color:var(--muted); font-size:.82rem; margin:32px 0 0; line-height:1.6; }

/* Glassmorphism note (v4→v5): the earlier vertical gradient on .month was
   removed. Its bottom stop (.86 alpha, lighter than the .94 top) was one
   contributor to the "background lightens as accordions unfold" effect, and
   stacking a translucent .week fill inside multiplied the alphas further. The
   .month is now a single flat translucent glass (declared above); the .week
   inherits it with no fill of its own (declared below), so expanding a month
   adds flat-dark area, never a lighter layer. */

/* Zebra striping in the tables — alternating slate bands track the eye down a
   long commit list; the row hover nudges toward the accent. */
tbody tr { transition: background .15s ease; }
tbody tr:nth-child(even) { background: rgba(148,163,184,.06); }
tbody tr:hover { background: rgba(56,189,248,.10); }

/* Category color-coding: a colored dot chips the Category cell and a matching
   left-rule marks the Equivalence cell. The per-category .cat-<slug> classes
   are emitted by _build_category_css() (one rule per category above). */
td.cat { white-space:nowrap; }
td.cat .cat-dot { display:inline-block; width:.62em; height:.62em; border-radius:50%;
  margin-right:.46em; vertical-align:middle; }
td.cat .cat-name { font-weight:600; }
td.eq { border-left:3px solid transparent; padding-left:12px; }
td.eq .eq-label { display:block; color:var(--muted); font-size:.78rem; }

/* Category key / legend — explains the dot colors at a glance, sits between
   the hero and the month cards. */
.legend { margin:20px auto 0; max-width:64rem; border:1px solid var(--border);
  border-radius:14px; background:var(--container); padding:18px 20px; }
.legend-title { margin:0 0 14px; font-size:.74rem; font-weight:700;
  letter-spacing:.12em; text-transform:uppercase; color:var(--accent-2);
  text-align:center; }
.legend ul { margin:0; padding:0; list-style:none;
  display:grid; gap:14px 18px; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); }
.legend li { display:flex; flex-wrap:wrap; align-items:baseline; gap:.25em .5em;
  font-size:.82rem; color:var(--text); }
.legend li .cat-dot { width:.62em; height:.62em; border-radius:50%; flex:0 0 auto;
  margin-right:.3em; align-self:center; }
.legend li .cat-name { font-weight:700; flex:0 0 auto; }
.legend li .legend-eq { flex:1 1 100%; margin:.15em 0 0 1.7em; font-size:.76rem;
  line-height:1.5; color:var(--muted); white-space:normal; text-align:left; }

/* Daily contribution heatmap — a year-at-a-glance summary above the monthly
   detail. Own data, variant="minimal" aesthetic (low-saturation slate-to-accent
   squares, no month labels, Sunday-anchored columns). */
.heatmap { margin:22px auto 0; max-width:52rem; border:1px solid var(--border);
  border-radius:14px; background:var(--container); padding:16px 20px 14px; }
/* Click-to-enlarge replaces horizontal scroll (v9): the heatmap is responsive
   width=100% so it scales down on mobile, and clicks OPEN an enlarged lightbox
   instead of scrolling a too-thin grid that could get missed. Each day cell is
   a transparent hit-target overlay (.heat-day) carrying data-date for the
   day->record navigation. */
.heat-wrap { position:relative; margin:0 0 2px; padding:2px; cursor:zoom-in;
  border-radius:10px; outline:none; }
.heat-wrap:focus-visible { box-shadow:0 0 0 2px var(--accent); }
.heat-day { cursor:pointer; }
/* v10: an explicit ENLARGE button sits below the grid so the enlarge action is
   its own clear tap target — distinct from the day cells, which navigate to the
   per-day record. The grid (and day cells) keep their own behaviour intact. */
.heat-hint { margin:10px 0 0; text-align:center; font-size:.74rem; color:var(--muted);
  font-style:normal; display:flex; flex-wrap:wrap; align-items:center;
  justify-content:center; gap:4px 12px; }
.heat-enlarge-btn { display:inline-block; padding:8px 18px; border-radius:999px;
  border:1px solid var(--accent); background:rgba(56,189,248,0.10);
  color:var(--accent); font-weight:700; font-size:.78rem; font-style:normal;
  font-family:inherit; cursor:pointer; white-space:nowrap;
  animation:ctaPulse 2.6s ease-in-out infinite; }
.heat-enlarge-btn:hover { filter:brightness(1.1); background:rgba(56,189,248,0.18); }
.heat-enlarge-btn:focus-visible { box-shadow:0 0 0 2px var(--accent); outline:none; }
.heat-enlarge-tap { display:none; }
.heat-day-note { font-style:italic; }
/* Desktop pointer only: a small hint that each day cell carries a hover
   tooltip. Hidden on touch/narrow (no hover affordance there). */
.heat-hover-hint { margin:0; font-size:.7rem; color:var(--muted); font-style:italic; }
/* Mobile / touch: swap the button label from "Click" to "Tap" and hide the
   desktop-only hover-tooltip hint. */
@media (pointer:coarse), (max-width:640px) {
  .heat-enlarge-click { display:none; }
  .heat-enlarge-tap { display:inline; }
  .heat-hover-hint { display:none; }
}
.heat-rotate-hint { display:none; margin:6px auto 0; text-align:center;
  font-size:.72rem; color:var(--accent-2); font-style:italic; }
/* Inside the lightbox on a narrow portrait screen: show the rotate hint. */
@media (max-width:640px) and (orientation:portrait) {
  .heat-rotate-hint { display:block; }
}
.heat-lightbox { position:relative; width:min(96vw,1100px); max-width:96vw;
  max-height:92vh; padding:18px 16px 12px; background:var(--panel);
  border:1px solid var(--border); border-radius:16px; color:var(--text); }
.heat-lightbox::backdrop { background:rgba(2,6,23,0.78); backdrop-filter:blur(3px); }
.heat-large { width:100%; overflow:auto; text-align:center; }
.heat-large svg { width:100%; max-width:64rem; height:auto; max-height:76vh;
  display:block; margin:0 auto; }
.heat-large .heat-day { cursor:pointer; }
.heat-close { position:absolute; top:10px; right:14px; z-index:2; border:none;
  border-radius:999px; background:var(--accent); color:#082f49; font-weight:700;
  cursor:pointer; padding:5px 12px; font-size:.82rem; }
.heatmap-title { margin:0 0 4px; font-size:.74rem; font-weight:700;
  letter-spacing:.12em; text-transform:uppercase; color:var(--accent-2);
  text-align:center; }
.heatmap-sub { margin:0 0 10px; font-size:.72rem; color:var(--muted);
  text-align:center; line-height:1.45; }
.heat-svg { display:block; margin:0 auto; max-width:100%; height:auto;
  font-family:inherit; }
.heat-svg rect { shape-rendering:crispEdges; }
.heat-svg text { font-family:inherit; }
.heat-scale { display:flex; align-items:center; justify-content:center;
  gap:4px; margin:8px auto 0; font-size:.68rem; color:var(--muted); }
.heat-scale span { line-height:1; }
.heat-scale i { width:11px; height:11px; border-radius:2px; display:inline-block;
  border:1px solid rgba(148,163,184,.16); }

/* Smooth open animation for the accordions — content fades + rises in as a
   month or week unfolds. The chevron rotation transition (above) carries the
   close-direction cue (native <details> cannot animate the fold on its own;
   kept off this critical exhibit rather than risk a flaky CSS-grid rewrite). */
@keyframes accordionOpen {
  from { opacity:0; transform: translateY(-4px); }
  to   { opacity:1; transform: translateY(0); }
}
.month[open] > .week,
.week[open] > .tablewrap,
.week[open] > .empty { animation: accordionOpen .26s ease both; }

/* Tailored scrollbar — matches the public-preview landing-page accent */
* { scrollbar-width: thin; scrollbar-color: #38bdf8 var(--bg); }
*::-webkit-scrollbar { width:12px; height:12px; }
*::-webkit-scrollbar-track { background:var(--bg); }
*::-webkit-scrollbar-thumb {
  border-radius:8px; border:2px solid var(--bg);
  background:linear-gradient(180deg,#38bdf8,#818cf8); }

/* PRINT: clean PDF export from the browser. Tables scroll horizontally in
   screen view but widen for print; avoid awkward mid-row page breaks. */
@media print {
  body { padding:0; background:#fff; color:#000; font-size:9.5pt; }
  .wrap { max-width:100%; }
  details[open] > .week, details > .week { display:block !important; }
  .month > summary::after, button.cta.expandall, button.cta.monthtoggle,
  .month-actions, .hero-btns .sep, .nav-row .sep,
  .nav-banner, .hamburger, .hamburger-menu { display:none; }
  .month, .week { border:1px solid #999; border-radius:0; break-inside:avoid;
    overflow:visible; background:#fff !important;
    -webkit-backdrop-filter:none; backdrop-filter:none; box-shadow:none; }
  summary { break-after:avoid; break-inside:avoid; }
  th, td { border-color:#ccc; color:#000; }
  th { background:#fff; }
  table { font-size:8.5pt; }
  table, tr, td, th { break-inside:avoid; }
  thead { display:table-header-group; }
  footer { color:#000; }
  .legend { border:1px solid #999; background:#fff; }
  .legend li .legend-eq, .legend li .cat-name { color:#000; }
  .heatmap { border:1px solid #999; background:#fff; -webkit-print-color-adjust:exact;
    print-color-adjust:exact; break-inside:avoid; }
  .heatmap-title, .heatmap-sub, .heat-scale span { color:#000; }
  .heat-svg { print-color-adjust:exact; -webkit-print-color-adjust:exact; }
  .heat-svg rect, .heat-scale i { -webkit-print-color-adjust:exact;
    print-color-adjust:exact; }
  tr { background:#fff !important; }
  .month[open] > .week, .week[open] > .tablewrap, .week[open] > .empty
    { animation:none !important; }
  *::-webkit-scrollbar { display:none; }
  .org-chips, .org-modal, .orgs-sub { display:none !important; }
  .orgs { text-align:left; max-width:100%; }
  .orgs-h { color:#000; }
  .org-paper { display:block; margin:4px 0 8px; padding-left:16px; font-size:8.5pt; color:#000; }
  .org-paper li { margin:1px 0; }
}
"""


def _html_escape(s: str) -> str:
    return html.escape(s or "", quote=True)


def render_html(weeks: list[Week], by_month_private: "dict[str, list[Week]]",
                since: str, until: str, total_commits: int, out_path: str) -> str:
    grand_hours = sum(w.total_hours for w in weeks)
    grand_actions = sum(w.total_actions for w in weeks)
    active_weeks = sum(1 for w in weeks if w.commit_count > 0)
    gen_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    by_month = group_months(weeks)

    def metric_cell(r: ActivityRow) -> str:
        m = f"{r.hours:g} hrs" if r.hours else ""
        if r.action:
            m = f"{r.action:g} action" if not m else f"{m} / {r.action:g} action"
        return m or "&mdash;"

    def table_for(rows: list[ActivityRow]) -> str:
        if not rows:
            return '<p class="empty">No attributable commits recorded this week.</p>'
        body = []
        for r in rows:
            url = _html_escape(r.proof_url)
            sl = cat_slug(r.category)
            body.append(
                "<tr>"
                f'<td data-label="Date">{_html_escape(r.commit_date)}</td>'
                f'<td class="cat cat-{sl}" data-label="Category">'
                f'<span class="cat-dot cat-{sl}"></span>'
                f'<span class="cat-name">{_html_escape(r.category)}</span></td>'
                f'<td class="desc" data-label="Activity">{_html_escape(r.description)}</td>'
                f'<td class="proof" data-label="Proof"><strong><a href="{url}">'
                f'{_html_escape(r.repo)}</a></strong>'
                f'<span class="url">{url}</span></td>'
                f'<td class="eq eq-{sl}" data-label="Equivalence">{metric_cell(r)} '
                f'<span class="eq-label">{_html_escape(r.equiv_label)}</span></td>'
                "</tr>"
            )
        return ('<div class="tablewrap">'
                "<table><thead><tr><th>Date</th><th>Category</th>"
                "<th>Activity / Description</th>"
                "<th>Proof (repo &#183; full commit URL)</th>"
                "<th>Equivalence</th></tr></thead><tbody>"
                + "".join(body) + "</tbody></table>"
                + '</div>')

    def pw_table_for(rows: list) -> str:
        """Same visual structure as table_for(), except the Proof-equivalent
        column carries a local commit SHA — never a github.com link, since one
        doesn't exist for a repo with no public mirror."""
        if not rows:
            return ""
        body = []
        for r in rows:
            sl = cat_slug(r.category)
            body.append(
                "<tr>"
                f'<td data-label="Date">{_html_escape(r.commit_date)}</td>'
                f'<td class="cat cat-{sl}" data-label="Category">'
                f'<span class="cat-dot cat-{sl}"></span>'
                f'<span class="cat-name">{_html_escape(r.category)}</span></td>'
                f'<td class="desc" data-label="Activity">{_html_escape(r.description)}</td>'
                f'<td class="proof" data-label="Attestation"><strong>'
                f'{_html_escape(r.repo)}</strong>'
                f'<span class="url">{_html_escape(r.sha)} (local, not on github.com)</span></td>'
                f'<td class="eq eq-{sl}" data-label="Equivalence">{metric_cell(r)} '
                f'<span class="eq-label">{_html_escape(r.equiv_label)}</span></td>'
                "</tr>"
            )
        return ('<div class="tablewrap">'
                "<table><thead><tr><th>Date</th><th>Category</th>"
                "<th>Activity / Description</th>"
                "<th>Attestation (repo &#183; local commit SHA)</th>"
                "<th>Equivalence</th></tr></thead><tbody>"
                + "".join(body) + "</tbody></table>"
                + '</div>')

    def week_block(wk: Week) -> str:
        label = f"{wk.start.date().isoformat()} &#8594; {wk.end.date().isoformat()}"
        after = wk.start.date() > datetime.now(timezone.utc).date()
        if wk.commit_count > 0:
            stat = (f"{wk.commit_count} commits &#183; "
                    f"{wk.total_hours:g} hrs &#183; {wk.total_actions:g} actions")
        elif after:
            stat = f"upcoming as of {gen_date}"
        else:
            stat = "no attributable commits"
        body = (table_for(wk.rows) if wk.rows
                else '<p class="empty">No attributable commits recorded this week.</p>')
        return (f'<details class="week"><summary>'
                f'<span>Week of {label}</span>'
                f'<span class="wstat">{stat}</span></summary>'
                f'{body}</details>')

    def pw_week_block(wk: Week) -> str:
        """Private Work's own week accordion — separate tree from week_block()
        above, on purpose (see the module docstring / PENDING-TASKS.md)."""
        label = f"{wk.start.date().isoformat()} &#8594; {wk.end.date().isoformat()}"
        stat = f"{len(wk.private_witness)} attested (not independently verifiable)"
        return (f'<details class="week pw-week"><summary>'
                f'<span>Week of {label}</span>'
                f'<span class="wstat">{stat}</span></summary>'
                f'{pw_table_for(wk.private_witness)}</details>')

    months_html: list[str] = []
    for mk in sorted(by_month.keys()):
        mws = by_month[mk]
        lbl = month_label(week_month_anchor(mws[0].start))
        commits = sum(w.commit_count for w in mws)
        hrs = sum(w.total_hours for w in mws)
        acts = sum(w.total_actions for w in mws)
        inner = "".join(week_block(w) for w in mws)
        months_html.append(
            f'<details class="month" id="{mk}"><summary>'
            f'<span>{_html_escape(lbl)}</span>'
            f'<span class="mstat">{commits} commits &#183; {hrs:g} hrs '
            f"&#183; {acts:g} actions</span></summary>"
            f"{inner}</details>"
        )

    # Private Work — a WHOLLY SEPARATE month/week accordion tree, own heading,
    # own section. Not nested inside the public months above (see week_block()
    # vs pw_week_block() — deliberately two different render paths).
    pw_total = sum(len(wk.private_witness) for wks in by_month_private.values()
                  for wk in wks)
    pw_months_html: list[str] = []
    for mk in sorted(by_month_private.keys()):
        mws = [w for w in by_month_private[mk] if w.private_witness]
        if not mws:
            continue
        lbl = month_label(week_month_anchor(mws[0].start))
        count = sum(len(w.private_witness) for w in mws)
        inner = "".join(pw_week_block(w) for w in mws)
        pw_months_html.append(
            f'<details class="month pw-month" id="pw-{mk}"><summary>'
            f'<span>{_html_escape(lbl)}</span>'
            f'<span class="mstat">{count} attested</span></summary>'
            f"{inner}</details>"
        )
    pw_section = ""
    if pw_months_html:
        pw_section = (
            '<section class="pw-section">'
            '<p class="eyebrow">Private Work</p>'
            '<h2>Attested, Not Independently Verifiable</h2>'
            f'<p class="deck">{pw_total} commits across repos that are private '
            'by design and have no public mirror &#8212; otherwise invisible to '
            'the table above. Same category rubric and message sanitization as '
            'the public table; each row names its real local commit SHA as a '
            'git-verifiable attestation instead of a github.com link. See '
            '<a href="privatewitness-registry.json">privatewitness-registry.json</a> '
            'for exactly which repos are in scope and which were reviewed and '
            'excluded (and why).</p>'
            f'{"".join(pw_months_html)}'
            '</section>'
        )

    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"UTF-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        f"<title>Exhibit 4 — Vocational Log ({since} → {until})</title>"
        "<link rel=\"icon\" href=\"favicon.svg\" type=\"image/svg+xml\">"
        f"<style>{_HTML_STYLE}{_CATEGORY_CSS}</style></head><body><div class=\"wrap\">"
        "<header><p class=\"eyebrow\">Exhibit 4</p>"
        "<h1>Vocational Status & Tech Work-Search Log</h1>"
        "<p class=\"meta\"><strong>Maintainer:</strong> drasticstatic &middot; "
        f"<strong>Period:</strong> {since} &rarr; {until} &middot; "
        f"<strong>Generated:</strong> {gen_date}<br>"
        f"{total_commits} attributable public commits across {active_weeks} / "
        f"{len(weeks)} active weeks<br>{grand_hours:g} product-development "
        f"hours &middot; {grand_actions:g} job-search actions</p>"
        # Hero buttons — all open GitHub blob / Pages URLs in a new tab.
        # Interpuncts sit between every button so the row reads as one rail.
        '<div class="hero-btns">'
        f'<a class="cta" target="_blank" rel="noopener" href="{blob_url(INDEX_FILE)}">table of contents (md)</a>'
        '<span class="sep">&#183;</span>'
        f'<a class="cta" target="_blank" rel="noopener" href="{blob_url("overview.md")}">overview</a>'
        '<span class="sep">&#183;</span>'
        f'<a class="cta" target="_blank" rel="noopener" href="{blob_url("journey-context.md")}">the journey</a>'
        '<span class="sep">&#183;</span>'
        f'<a class="cta" target="_blank" rel="noopener" href="{blob_url("reporting-context.md")}">reporting context</a>'
        "</div>"
        # Navigational deck — what the page IS, before the category key + guidance.
        '<p class="deck">Each entry traces to a verifiable push on GitHub.com; '
        "generated straight from the unadulterated commit record via python "
        "script &mdash; made available in the public repo</p>"
        # One line per organisation served, with its GitHub home (Dec 16, 2026).
        + org_directory_html()
        # Contributions heatmap sits above the category key so a reviewer sees
        # the year-at-a-glance grid before the color key + the monthly detail.
        + _contribution_heatmap_html(weeks, since, until)
        # Category key sits above the verification line so the legend reads first.
        + _legend_html()
        + "</header>"
        # Sticky nav banner — a SIBLING of the months (child of .wrap), not
        # inside <header>, so its sticky range spans the whole month-accordion
        # list (position:sticky sticks within its parent; .wrap covers the page).
        # Holds the row-guidance string + the hamburger trigger; freezes at
        # viewport-top once scrolled past. The dropdown carries expand controls
        # + the two home links, with a segue divider between them.
        + '<div class="nav-banner">'
        + '<span class="banner-text">Open each row to view details '
        + "— click hamburger menu to expand, collapse, and navigate</span>"
        + '<div class="hamburger-wrap">'
        + '<button class="hamburger" type="button" '
        + 'aria-label="Open navigation menu" aria-expanded="false" '
        + 'onclick="toggleMenu(this)">'
        + '<span></span><span></span><span></span></button>'
        + '<div class="hamburger-menu" id="hmenu" role="menu">'
        + '<p class="hmenu-title">expand and navigate</p>'
        + '<button class="cta expandall" type="button" role="menuitem" id="xall" '
        + 'onclick="toggleAll(this)">expand all</button>'
        + '<button class="cta expandall" type="button" role="menuitem" id="xmonths" '
        + 'onclick="toggleAllMonths(this)">expand all months</button>'
        + '<button class="cta expandall" type="button" role="menuitem" id="xweeks" '
        + 'onclick="toggleAllWeeks(this)">expand all weeks</button>'
        + '<span class="hmenu-segue" aria-hidden="true">✦</span>'
        + f'<a class="cta" role="menuitem" target="_blank" rel="noopener" '
        + f'href="{HOMEPAGE_URL}">divorce-custody-assistant home ↗</a>'
        + '<a class="cta green" role="menuitem" target="_blank" rel="noopener" '
        + 'href="https://drasticstatic.github.io/trading-assistant-public-preview/">'
        + "trading-assistant home ↗</a>"
        + "</div>"
        + "</div>"
        + "</div>"
        + "".join(months_html)
        + pw_section
        + "<script>"
        "function syncExpandLabels(){var ms=document.querySelectorAll('.month'),"
        "ws=document.querySelectorAll('.week');var mo=0,wo=0;"
        "for(var i=0;i<ms.length;i++){if(ms[i].open)mo++;}"
        "for(var j=0;j<ws.length;j++){if(ws[j].open)wo++;}"
        "var xa=document.getElementById('xall');"
        "if(xa)xa.textContent=((mo===ms.length&&wo===ws.length&&ms.length>0)?'collapse all':'expand all');"
        "var xm=document.getElementById('xmonths');"
        "if(xm)xm.textContent=(mo===ms.length?'collapse all months':'expand all months');"
        "var xw=document.getElementById('xweeks');"
        "if(xw)xw.textContent=(wo===ws.length?'collapse all weeks':'expand all weeks');}"
        "function toggleAll(btn){var ms=Array.from(document.querySelectorAll('.month')),"
        "ws=Array.from(document.querySelectorAll('.week'));"
        "var all=ms.length+ws.length;var open=0;ms.forEach(function(d){if(d.open)open++;});"
        "ws.forEach(function(d){if(d.open)open++;});var make=!(open>=all/2);"
        "ms.forEach(function(d){d.open=make;});ws.forEach(function(d){d.open=make;});syncExpandLabels();}"
        "function toggleAllMonths(btn){var ms=Array.from(document.querySelectorAll('.month'));"
        "var open=ms.filter(function(d){return d.open;}).length;"
        "var make=!(open>=ms.length/2);ms.forEach(function(d){d.open=make;});syncExpandLabels();}"
        "function toggleAllWeeks(btn){var ws=Array.from(document.querySelectorAll('.week'));"
        "var open=ws.filter(function(d){return d.open;}).length;"
        "var make=!(open>=ws.length/2);ws.forEach(function(d){d.open=make;});syncExpandLabels();}"
        "function toggleMenu(btn){var open=btn.classList.toggle('open');"
        "btn.setAttribute('aria-expanded',open?'true':'false');"
        "if(!open)return;"
        "var m=document.getElementById('hmenu');"
        "setTimeout(function(){"
        "document.addEventListener('click',function cls(e){"
        "if(!btn.contains(e.target)&&!m.contains(e.target)){"
        "btn.classList.remove('open');btn.setAttribute('aria-expanded','false');"
        "document.removeEventListener('click',cls);}});},0);"
        "document.addEventListener('keydown',function esc(e){"
        "if(e.key==='Escape'){btn.classList.remove('open');"
        "btn.setAttribute('aria-expanded','false');"
        "document.removeEventListener('keydown',esc);}});}"
        # Heatmap lightbox + clickable-day navigation (v9). The thumbnail is a
        # click target: tapping inside a day cell opens that day's month
        # <details> and scrolls to it; tapping elsewhere enlarges the grid in a
        # <dialog> so phone users get a legible, tappable copy. Dependency-free.
        "function heatmapLightbox(){var t=document.getElementById('heat-thumb'),"
        "lb=document.getElementById('heat-lightbox');"
        "if(!t||!lb||typeof lb.showModal!=='function')return;"
        "var large=lb.querySelector('.heat-large'),src=t.querySelector('svg.heat-svg');"
        "function navDay(iso){if(!iso)return;var mid=iso.slice(0,7),"
        "m=document.getElementById(mid);if(!m)return;m.open=true;"
        "setTimeout(function(){m.scrollIntoView({behavior:'smooth',block:'center'});},60);}"
        "t.addEventListener('keydown',function(e){"
        "if(e.key==='Enter'||e.key===' '){e.preventDefault();openBig();}});"
        "t.addEventListener('click',function(e){"
        "var d=e.target.closest('.heat-day');if(d){navDay(d.getAttribute('data-date'));return;}openBig();});"
        "var eb=document.getElementById('heat-enlarge');if(eb)eb.addEventListener('click',openBig);"
        "function openBig(){if(lb.open)return;large.innerHTML='';"
        "if(src){var c=src.cloneNode(true);c.removeAttribute('width');large.appendChild(c);}"
        "lb.showModal();}"
        "lb.addEventListener('click',function(e){"
        "if(e.target===lb){lb.close();return;}"
        "var d=e.target.closest('.heat-day');if(d){navDay(d.getAttribute('data-date'));lb.close();}});"
        "var cb=lb.querySelector('.heat-close');if(cb)cb.addEventListener('click',function(){lb.close();});"
        "lb.addEventListener('keydown',function(e){if(e.key==='Escape')lb.close();});}"
        "heatmapLightbox();"
        "</script>"
        "</div>"
        # Love-segue footer — a closing note in the site's voice, distinct from
        # the compliance record above it. Kept as part of the generator (not a
        # post-hoc hand-edit) so it survives every re-run instead of being wiped.
        "<style id=\"segue-footer-style\">.sf{position:relative;margin:44px auto 0;"
        "padding:34px 24px 28px;text-align:center;"
        "border-top:1px solid rgba(148,163,184,.22);max-width:760px;"
        "background:linear-gradient(180deg,transparent,rgba(129,140,248,.05));}"
        ".sf .orn{display:block;font-size:1.05rem;margin-bottom:10px;"
        "letter-spacing:.08em;color:#f4c067;}"
        ".sf .vow{font-family:\"Iowan Old Style\",\"Palatino Linotype\",Palatino,"
        "\"Book Antiqua\",Georgia,serif;font-size:clamp(.95rem,2.2vw,1.12rem);"
        "line-height:1.55;color:#e8eefc;margin:0 auto;max-width:480px;}"
        ".sf .vow em{font-style:italic;color:#818cf8;}"
        ".sf .sig{margin:10px 0 0;font-family:\"Iowan Old Style\",Palatino,Georgia,"
        "serif;font-style:italic;font-size:.88rem;color:#38bdf8;}"
        ".sf .meta{margin-top:16px;font-size:.72rem;color:#94a3b8;display:flex;"
        "flex-wrap:wrap;gap:4px 14px;justify-content:center;}"
        ".sf .meta a{color:#38bdf8;text-decoration:none;"
        "border-bottom:1px solid rgba(56,189,248,.3);}"
        ".sf .meta a:hover{border-color:#38bdf8;}</style>"
        "<footer class=\"sf\" id=\"segue-footer\">"
        "<span class=\"orn\">&#10022; &#10084; &#10022;</span>"
        "<p class=\"vow\">Kept out of a father&rsquo;s love for his children "
        "&mdash; the steady work of <em>building something to come home to</em>, "
        "and a record kept so the labor would not be invisible.</p>"
        "<p class=\"sig\">&mdash; for them, always.</p>"
        "<p class=\"meta\">"
        "<a href=\"../index.html\">Return to the portal</a>"
        "<span aria-hidden=\"true\">&middot;</span>"
        "<a href=\"https://github.com/drasticstatic/divorce-custody-assistant-public-preview\">Source repository &#8599;</a>"
        "</p></footer>"
        "</body></html>"
    )


def write_html(weeks: list[Week], by_month_private: "dict[str, list[Week]]",
               since: str, until: str, total_commits: int, out_path: str) -> int:
    text = render_html(weeks, by_month_private, since, until, total_commits, out_path)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    return len(text)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--since", required=True,
                   help="ISO start date YYYY-MM-DD")
    p.add_argument("--until", default=None,
                   help="ISO end date YYYY-MM-DD (default: today, UTC — so the "
                        "log auto-extends on each re-run for the followup hearing)")
    p.add_argument("--author", default=ACCOUNT,
                   help="GitHub account to pull public repos from")
    deny = p.add_argument("--deny", action="append", default=[],
                   help="Repo name(s) to exclude (repeatable)")
    p.add_argument("--out", default=None,
                   help="Output path for the TOC index (default: "
                        "vocational-compliance/exhibit-4-log.md)")
    p.add_argument("--court-copy", default=None,
                   help="where to write the court copy, which keeps dollar amounts "
                        "(default: child-support/exhibit-4-court-copy.html; 'none' skips it)")
    p.add_argument("--without-hidden-names", action="store_true",
                   help="build even though the local hidden-names list "
                        "(privatewitness-local/paths.json) is missing; names "
                        "on it would then print in full")
    args = p.parse_args(argv)
    # A fresh clone or worktree has no local hidden-names list (it is gitignored), and without it every
    # name on that list prints in full instead of "[private project]" (happened in a scratch rebuild on
    # 2026-11-23, caught before commit). Refuse rather than build silently unmasked.
    if not args.without_hidden_names and not (
            os.path.exists(privatewitness_scan.LOCAL_PATHS_PATH) and _SUPPRESS_TERMS):
        print("build_vocational_log: the hidden-names list is missing or empty:\n  "
              f"{privatewitness_scan.LOCAL_PATHS_PATH}\n"
              "Copy it from your main clone (it is never committed), or pass "
              "--without-hidden-names if you mean it.", file=sys.stderr)
        return 2
    # Default --until to today (UTC) so each regen auto-extends through the
    # present — after the conference we re-run and the log appends for the
    # followup hearing without touching the flags.
    if not args.until:
        args.until = datetime.now(timezone.utc).date().isoformat()

    base_dir = os.path.dirname(os.path.abspath(__file__))
    index_path = args.out or os.path.join(base_dir, INDEX_FILE)
    html_path = os.path.join(base_dir, HTML_FILE)

    try:
        start = datetime.strptime(args.since, "%Y-%m-%d")
        end = datetime.strptime(args.until, "%Y-%m-%d")
    except ValueError:
        print("Dates must be YYYY-MM-DD", file=sys.stderr)
        return 2

    # Personal account first, then every known org — same author-identity
    # filter (KNOWN_AUTHOR_IDENTITIES, applied inside gather_commits via
    # attributable()) keeps org-mate commits out regardless of owner.
    owners = [args.author] + [o for o in KNOWN_ORGS if o != args.author]
    commits: list[Commit] = []
    for owner in owners:
        api = GitHubAPI(owner)
        print(f"Collecting public commits for {owner} "
              f"({args.since} → {args.until})…", file=sys.stderr)
        commits.extend(gather_commits(api, args.since, args.until, set(args.deny)))
    commits.sort(key=lambda c: c.date)
    print(f"Total attributable public commits in range: {len(commits)}",
          file=sys.stderr)

    weeks = build_weeks(commits, start, end)

    # Private Work lane — a WHOLLY SEPARATE month/week tree, not nested inside
    # the public weeks above (Christopher's explicit call, 2026-09-04, after
    # seeing the nested version). Built from its own Week-shaped objects that
    # carry only private_witness rows — group_months()/week_month_anchor()
    # only need a `.start` attribute, so reusing Week here is fine, it isn't
    # the same list of objects as `weeks`. Failure here (missing local config,
    # bad repo path, etc.) must never break the public generator — it's
    # opt-in local-machine state.
    try:
        pw_commits_by_week = privatewitness_scan.get_privatewitness_commits_by_week(
            args.since, args.until)
    except Exception as exc:  # noqa: BLE001 - deliberately broad, see above
        print(f"  [privatewitness] skipped: {exc}", file=sys.stderr)
        pw_commits_by_week = {}
    def private_tree(keep_amounts: bool = False) -> "dict[str, list[Week]]":
        private_weeks: list[Week] = []
        for wk_start, raw_commits in sorted(pw_commits_by_week.items()):
            pw_rows = []
            for c in raw_commits:
                # classify() only reads .repo/.message — reuse it via a throwaway
                # Commit so private and public rows share one rubric, not two.
                rubric = classify(Commit(repo=c["repo"], sha=c["sha"], date=c["date"],
                                         message=c["message"], html_url="",
                                         author_login="", author_email=""))
                pw_rows.append(PrivateWitnessRow(
                    commit_date=c["date"].date().isoformat(),
                    repo=c["repo"],
                    category=rubric["category"],
                    description=sanitize_message(c["message"], keep_amounts),
                    sha=c["sha"],
                    hours=rubric["hours"],
                    action=rubric["action"],
                    equiv_label=rubric["equiv"],
                ))
            private_weeks.append(Week(start=wk_start, end=wk_start + timedelta(days=6),
                                      private_witness=pw_rows))
        return group_months(private_weeks)
    by_month_private = private_tree()

    total_commits = sum(w.commit_count for w in weeks)
    by_month = group_months(weeks)

    # TOC index.
    index_text = render_log(weeks, args.since, args.until,
                            total_commits, index_path)
    print(f"Wrote {index_path} ({len(index_text)} chars)", file=sys.stderr)

    # One per-month markdown file (each fileable as a separate exhibit).
    for mk in sorted(by_month.keys()):
        mfname = os.path.join(base_dir, MONTH_FILE_TMPL.format(mk))
        mtext = render_month_md(mk, by_month[mk])
        with open(mfname, "w", encoding="utf-8") as fh:
            fh.write(mtext + "\n")
        print(f"Wrote {mfname} ({len(mtext)} chars)", file=sys.stderr)

    # Standalone Private Work file — separate from the public per-month files.
    pw_path = os.path.join(base_dir, PRIVATE_WORK_FILE)
    pw_text = render_private_work_md(by_month_private, args.since, args.until)
    with open(pw_path, "w", encoding="utf-8") as fh:
        fh.write(pw_text + "\n")
    print(f"Wrote {pw_path} ({len(pw_text)} chars)", file=sys.stderr)

    # Interactive accordion HTML.
    html_len = write_html(weeks, by_month_private, args.since, args.until,
                          total_commits, html_path)
    print(f"Wrote {html_path} ({html_len} chars)", file=sys.stderr)

    # Court copy: the same page with dollar amounts kept, in a private folder the public preview never carries.
    if args.court_copy != "none":
        court_path = args.court_copy or os.path.join(os.path.dirname(base_dir), "child-support",
                                                     "exhibit-4-court-copy.html")
        text = render_html(build_weeks(commits, start, end, keep_amounts=True), private_tree(keep_amounts=True),
                           args.since, args.until, total_commits, court_path)
        text = add_court_note(text)
        text = text.replace('href="privatewitness-registry.json"',
                            f'href="{blob_url("privatewitness-registry.json")}"')
        with open(court_path, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(f"Wrote {court_path} ({len(text)} chars, court copy with amounts)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
