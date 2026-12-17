#!/usr/bin/env python3
"""sdoc2gaphor - one-way requirements sync from StrictDoc to Gaphor.

StrictDoc is the master for requirement IDs, titles, statements and parent
links. This tool copies them into a Gaphor model:

* a requirement ID that is not in the model is added (ID, TITLE as name,
  STATEMENT as text) to the chosen package, in the model tree only;
* a requirement whose text or name differs is overwritten from StrictDoc;
* every StrictDoc Parent link becomes a <<deriveReqt>> in the model;
* requirements and <<deriveReqt>> links that exist only in the model are
  reported as warnings and never deleted.

Nothing is written until you press "Apply Changes" (or pass --apply).
Before writing, the model is backed up to sdoc2gaphor_backups/ next to it.

Usage:
    python sdoc2gaphor.py                              # GUI
    python sdoc2gaphor.py DOCS MODEL.gaphor            # check only (CLI)
    python sdoc2gaphor.py DOCS MODEL.gaphor --apply    # check and apply (CLI)
    options: --package NAME   target package for new requirements

CLI exit codes: 0 = in sync or applied, 1 = error, 2 = changes pending.

Needs Python 3.9+ and StrictDoc in the same environment (or on the PATH).
Tested with StrictDoc 0.31.0 and Gaphor 3.3.2 (model file format version 4).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

VERSION = "1.0+ota.prac5"
LOG_NAME = "sdoc2gaphor.log"
BACKUP_DIR = "sdoc2gaphor_backups"
BACKUPS_KEPT = 10
SETTINGS_FILE = os.path.join(os.path.expanduser("~"), ".sdoc2gaphor.json")

NS_MODEL = "https://gaphor.org/model"
NS_UML = "https://gaphor.org/modelinglanguage/UML"
NS_SYSML = "https://gaphor.org/modelinglanguage/SysML"
SUPPORTED_FORMAT = "4"


class SyncError(Exception):
    """An error the user can fix (bad path, StrictDoc error, unsupported file)."""


def norm(text: str | None) -> str:
    """Collapse all whitespace, so line wrapping is not reported as a change."""
    return " ".join((text or "").split())


# --------------------------------------------------------------------------
# StrictDoc side
# --------------------------------------------------------------------------

@dataclass
class SdocRequirement:
    uid: str
    title: str
    statement: str
    parents: list[str]
    document: str


def _strictdoc_command() -> list[str]:
    try:
        import strictdoc  # noqa: F401

        return [sys.executable, "-c",
                "import sys; from strictdoc.cli.main import main; sys.exit(main())"]
    except ImportError:
        exe = shutil.which("strictdoc")
        if exe:
            return [exe]
    raise SyncError(
        "StrictDoc not found. Start this tool with the Python of your StrictDoc "
        "virtual environment, or install it: pip install strictdoc==0.31.0")


def read_strictdoc(docs_dir: str) -> list[SdocRequirement]:
    """Run 'strictdoc export --formats=json' and collect all requirements.

    The export also validates every document, so a broken .sdoc file stops the
    sync before anything is compared.
    """
    if not os.path.isdir(docs_dir):
        raise SyncError(f"StrictDoc folder not found: {docs_dir}")
    with tempfile.TemporaryDirectory(prefix="sdoc2gaphor_") as tmp:
        cmd = _strictdoc_command() + [
            "export", os.path.abspath(docs_dir), "--formats=json", "--output-dir", tmp]
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)
        index = os.path.join(tmp, "json", "index.json")
        if proc.returncode != 0 or not os.path.isfile(index):
            out = (proc.stdout + "\n" + proc.stderr).strip().splitlines()
            relevant = [ln.strip() for ln in out
                        if "error" in ln.lower() and "error source" not in ln.lower()]
            if not relevant:
                relevant = [ln for ln in out if ln.strip()][-10:]
            raise SyncError("StrictDoc export failed. Fix this in StrictDoc first:\n  "
                            + "\n  ".join(relevant[-10:]))
        with open(index, encoding="utf-8") as f:
            data = json.load(f)

    reqs: list[SdocRequirement] = []

    def walk(nodes, doc_title):
        for node in nodes or []:
            ntype = node.get("_NODE_TYPE", "")
            # Prac5: only sync requirements; tests remain in StrictDoc.
            if ntype == "REQUIREMENT" and node.get("UID"):
                parents = [r["VALUE"] for r in node.get("RELATIONS", [])
                           if r.get("TYPE") == "Parent" and r.get("VALUE")]
                reqs.append(SdocRequirement(
                    uid=node["UID"].strip(), title=norm(node.get("TITLE")),
                    statement=norm(node.get("STATEMENT")), parents=parents,
                    document=doc_title))
            walk(node.get("NODES"), doc_title)

    for doc in data.get("DOCUMENTS", []):
        walk(doc.get("NODES"), doc.get("TITLE", "?"))
    return reqs


# --------------------------------------------------------------------------
# Gaphor side: read and write the .gaphor XML in Gaphor's own layout
# --------------------------------------------------------------------------

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _ns(tag: str) -> str:
    return tag[1:].split("}", 1)[0] if tag.startswith("{") else ""


def _q(name: str, ns: str = NS_MODEL) -> str:
    return "{%s}%s" % (ns, name)


class GaphorModel:
    """A .gaphor file, parsed so that unchanged parts are written back byte
    for byte the way Gaphor writes them (one tag per line, no indentation)."""

    def __init__(self, path: str):
        self.path = path
        with open(path, "rb") as f:
            raw = f.read()
        self.raw = raw
        text = raw.decode("utf-8")
        self.newline = "\r\n" if "\r\n" in text[:500] else "\n"
        text = text.replace("\r\n", "\n")
        m = re.match(r'(<\?xml[^>]*\?>\n)?(<gaphor\b[^>]*>)', text)
        if not m:
            raise SyncError(f"Not a Gaphor model: {path}")
        self.decl = m.group(1) or ""
        self.root_tag = m.group(2)
        self.trailing = text[len(text.rstrip()):]
        self.prefix: dict[str, str] = {}
        for _ev, (pfx, uri) in ET.iterparse(io.StringIO(text), events=("start-ns",)):
            self.prefix.setdefault(uri, pfx)
        try:
            self.root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise SyncError(f"Cannot read {path}: {exc}") from exc
        fmt = self.root.get("version")
        if fmt != SUPPORTED_FORMAT:
            raise SyncError(
                f"Model file format version {fmt} is not supported (expected "
                f"{SUPPORTED_FORMAT}, Gaphor 3.x). Open and save the model with Gaphor 3.")
        self.model = self.root.find(_q("model"))
        if self.model is None:
            raise SyncError(f"No <model> section in {path}")
        self.by_id = {el.get("id"): el for el in self.model}

    # ---- property access -------------------------------------------------
    @staticmethod
    def prop(el, name):
        return el.find(_q(name))

    def val(self, el, name) -> str | None:
        p = self.prop(el, name)
        if p is None:
            return None
        v = p.find(_q("val"))
        return v.text if v is not None else None

    def ref(self, el, name) -> str | None:
        p = self.prop(el, name)
        if p is None:
            return None
        r = p.find(_q("ref"))
        return r.get("refid") if r is not None else None

    def refs(self, el, name) -> list[str]:
        p = self.prop(el, name)
        if p is None:
            return []
        rl = p.find(_q("reflist"))
        return [r.get("refid") for r in rl] if rl is not None else []

    @staticmethod
    def _insert_sorted(el, child):
        name = _local(child.tag)
        for i, existing in enumerate(list(el)):
            if _local(existing.tag) > name:
                el.insert(i, child)
                return
        el.append(child)

    def set_val(self, el, name, value: str):
        p = self.prop(el, name)
        if p is None:
            p = ET.Element(_q(name))
            self._insert_sorted(el, p)
        v = p.find(_q("val"))
        if v is None:
            v = ET.SubElement(p, _q("val"))
        v.text = value

    def set_ref(self, el, name, refid: str):
        p = self.prop(el, name)
        if p is None:
            p = ET.Element(_q(name))
            self._insert_sorted(el, p)
        for c in list(p):
            p.remove(c)
        ET.SubElement(p, _q("ref"), {"refid": refid})

    def add_ref(self, el, name, refid: str):
        p = self.prop(el, name)
        if p is None:
            p = ET.Element(_q(name))
            self._insert_sorted(el, p)
        rl = p.find(_q("reflist"))
        if rl is None:
            rl = ET.SubElement(p, _q("reflist"))
        if refid not in [r.get("refid") for r in rl]:
            ET.SubElement(rl, _q("ref"), {"refid": refid})

    def new_element(self, ns: str, typ: str):
        el = ET.Element("{%s}%s" % (ns, typ), {"id": str(uuid.uuid1())})
        self.model.append(el)
        self.by_id[el.get("id")] = el
        if ns not in self.prefix:
            self.prefix[ns] = {NS_SYSML: "SysML", NS_UML: "UML"}.get(ns, "ns%d" % len(self.prefix))
        return el

    # ---- queries ---------------------------------------------------------
    def elements(self, ns: str, typ: str):
        tag = "{%s}%s" % (ns, typ)
        return [el for el in self.model if el.tag == tag]

    def packages(self) -> list[tuple[str, str]]:
        """(id, path) of all packages, path like 'LKA / 02 Requirements'."""
        result = []
        for el in self.elements(NS_UML, "Package"):
            names, cur, seen = [], el, set()
            while cur is not None and cur.get("id") not in seen:
                seen.add(cur.get("id"))
                names.append(self.val(cur, "name") or "(unnamed)")
                parent = self.ref(cur, "nestingPackage") or self.ref(cur, "owningPackage")
                cur = self.by_id.get(parent) if parent else None
            result.append((el.get("id"), " / ".join(reversed(names))))
        return sorted(result, key=lambda t: t[1].lower())

    # ---- writing -----------------------------------------------------------
    def _qname(self, tag: str) -> str:
        ns, local = _ns(tag), _local(tag)
        pfx = self.prefix.get(ns, "")
        return f"{pfx}:{local}" if pfx else local

    def _emit(self, el, out: list[str]):
        attrs = "".join(f" {k}={quoteattr(v)}" for k, v in el.attrib.items())
        name = self._qname(el.tag)
        children = list(el)
        if children:
            out.append(f"<{name}{attrs}>")
            for c in children:
                self._emit(c, out)
            out.append(f"</{name}>")
        elif el.text:
            out.append(f"<{name}{attrs}>{escape(el.text)}</{name}>")
        elif _local(el.tag) == "val":
            out.append(f"<{name}{attrs}></{name}>")
        else:
            out.append(f"<{name}{attrs}/>")

    def serialize(self) -> bytes:
        root_tag = self.root_tag
        for uri, pfx in self.prefix.items():
            if pfx and f'xmlns:{pfx}="' not in root_tag:
                # insert in alphabetical order of the prefixes, like Gaphor
                decl = f' xmlns:{pfx}="{uri}"'
                later = [m.start() for m in re.finditer(r' xmlns:(\w+)="', root_tag)
                         if m.group(1) > pfx]
                at = later[0] if later else root_tag.index(" version=")
                root_tag = root_tag[:at] + decl + root_tag[at:]
        lines: list[str] = [root_tag]
        for child in self.root:
            self._emit(child, lines)
        lines.append("</gaphor>")
        text = self.decl + "\n".join(lines) + self.trailing
        return text.replace("\n", self.newline).encode("utf-8")


# --------------------------------------------------------------------------
# Comparing and applying
# --------------------------------------------------------------------------

@dataclass
class Action:
    kind: str          # ADD, TEXT, NAME, DERIVE
    uid: str
    detail: str
    old: str = ""
    new: str = ""
    parent: str = ""   # for DERIVE
    req: SdocRequirement | None = None

    def key(self):
        return (self.kind, self.uid, self.parent, self.new)

    def describe(self) -> str:
        if self.kind == "ADD":
            return f"ADD     {self.uid}  \"{self.new}\""
        if self.kind == "TEXT":
            return f"TEXT    {self.uid}  overwrite text\n          was: \"{self.old}\"\n          new: \"{self.new}\""
        if self.kind == "NAME":
            return f"NAME    {self.uid}  \"{self.old}\" -> \"{self.new}\""
        return f"DERIVE  {self.uid} <<deriveReqt>> from {self.parent}"


@dataclass
class Plan:
    actions: list[Action] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    info: list[str] = field(default_factory=list)
    package_id: str = ""
    package_path: str = ""

    def signature(self):
        return sorted(a.key() for a in self.actions)


def choose_package(model: GaphorModel, wanted: str | None) -> tuple[str, str]:
    pkgs = model.packages()
    if not pkgs:
        raise SyncError("The model has no package. Create one in Gaphor first.")
    if wanted:
        for pid, path in pkgs:
            if wanted in (pid, path) or path.split(" / ")[-1] == wanted:
                return pid, path
        raise SyncError(f'Package "{wanted}" not found. Packages: ' +
                        ", ".join(p for _, p in pkgs))
    for pid, path in pkgs:
        if "requirement" in path.split(" / ")[-1].lower():
            return pid, path
    return pkgs[0]


def make_plan(sdoc: list[SdocRequirement], model: GaphorModel,
              package: str | None) -> Plan:
    plan = Plan()
    plan.package_id, plan.package_path = choose_package(model, package)

    # Requirements in the model, by ID
    g_by_uid: dict[str, list] = {}
    for el in model.elements(NS_SYSML, "Requirement"):
        uid = norm(model.val(el, "externalId"))
        if not uid:
            plan.warnings.append(
                f'Requirement "{model.val(el, "name") or "(unnamed)"}" in the model has no ID; ignored.')
            continue
        g_by_uid.setdefault(uid, []).append(el)
    duplicates = {u for u, els in g_by_uid.items() if len(els) > 1}
    for u in sorted(duplicates):
        plan.warnings.append(
            f"ID {u} appears {len(g_by_uid[u])} times in the model; skipped. "
            "Delete the extra copies in Gaphor.")
    s_by_uid = {r.uid: r for r in sdoc}

    # Requirements: add, overwrite text / name
    for r in sdoc:
        if r.uid in duplicates:
            continue
        name = r.title or r.uid
        if r.uid not in g_by_uid:
            plan.actions.append(Action("ADD", r.uid, "add", new=name, req=r))
            continue
        el = g_by_uid[r.uid][0]
        old_text = model.val(el, "text")
        if norm(old_text) != r.statement:
            plan.actions.append(Action("TEXT", r.uid, "text", old=norm(old_text), new=r.statement))
        old_name = model.val(el, "name")
        if norm(old_name) != name:
            plan.actions.append(Action("NAME", r.uid, "name", old=norm(old_name), new=name))

    for u in sorted(set(g_by_uid) - set(s_by_uid) - duplicates):
        plan.warnings.append(
            f'{u} "{norm(model.val(g_by_uid[u][0], "name"))}" is in the model but not in '
            "StrictDoc. Left unchanged: delete it in Gaphor or add it to StrictDoc.")

    # deriveReqt: sourceContext = parent (arrow head), targetContext = child (owner)
    id2uid = {els[0].get("id"): u for u, els in g_by_uid.items() if u not in duplicates}
    existing = set()
    for d in model.elements(NS_SYSML, "DeriveReqt"):
        src, tgt = id2uid.get(model.ref(d, "sourceContext")), id2uid.get(model.ref(d, "targetContext"))
        if src and tgt:
            existing.add((tgt, src))   # (child, parent)
    wanted = set()
    for r in sdoc:
        for p in r.parents:
            if r.uid in duplicates or p in duplicates:
                continue
            wanted.add((r.uid, p))
            if (r.uid, p) not in existing:
                plan.actions.append(Action("DERIVE", r.uid, "derive", parent=p))
    for child, parent in sorted(existing - wanted):
        if child in s_by_uid and parent in s_by_uid:
            hint = (" It points the wrong way: the arrow must point from the child to the parent."
                    if (parent, child) in wanted else "")
            plan.warnings.append(
                f"<<deriveReqt>> {child} -> {parent} is in the model but {parent} is not a "
                f"Parent of {child} in StrictDoc. Left unchanged.{hint}")

    n_add = sum(a.kind == "ADD" for a in plan.actions)
    plan.info.append(f"StrictDoc: {len(sdoc)} requirements. Model: "
                     f"{sum(len(v) for v in g_by_uid.values())} requirements with an ID.")
    plan.info.append(f"New requirements go to package: {plan.package_path}" if n_add else
                     "No new requirements.")
    return plan


def apply_plan(plan: Plan, model: GaphorModel) -> None:
    """Carry out the actions on the parsed model (in memory)."""
    pkg = model.by_id[plan.package_id]
    uid2el = {}
    for el in model.elements(NS_SYSML, "Requirement"):
        uid = norm(model.val(el, "externalId"))
        if uid:
            uid2el.setdefault(uid, el)
    for a in plan.actions:
        if a.kind == "ADD":
            el = model.new_element(NS_SYSML, "Requirement")
            model.set_val(el, "externalId", a.uid)
            model.set_val(el, "name", a.new)
            model.set_ref(el, "owningPackage", plan.package_id)
            model.set_ref(el, "package", plan.package_id)
            model.set_val(el, "text", a.req.statement if a.req else "")
            model.add_ref(pkg, "ownedType", el.get("id"))
            model.add_ref(pkg, "packagedElement", el.get("id"))
            uid2el[a.uid] = el
        elif a.kind == "TEXT":
            model.set_val(uid2el[a.uid], "text", a.new)
        elif a.kind == "NAME":
            model.set_val(uid2el[a.uid], "name", a.new)
    for a in plan.actions:
        if a.kind == "DERIVE":
            child, parent = uid2el.get(a.uid), uid2el.get(a.parent)
            if child is None or parent is None:
                raise SyncError(f"Internal error: {a.uid} or {a.parent} missing in the model.")
            d = model.new_element(NS_SYSML, "DeriveReqt")
            model.set_ref(d, "sourceContext", parent.get("id"))
            model.set_ref(d, "targetContext", child.get("id"))
            model.add_ref(child, "targetDirectedRelationshipPropertyPath_", d.get("id"))


# --------------------------------------------------------------------------
# Session: check, apply, log file, backup
# --------------------------------------------------------------------------

class Logger:
    def __init__(self, sink=None):
        self.sink = sink or (lambda kind, text: print(text))
        self.lines: list[str] = []

    def __call__(self, text: str, kind: str = "info"):
        self.lines.append(text)
        self.sink(kind, text)

    def flush_to(self, path: str):
        try:
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n".join(self.lines) + "\n\n")
        except OSError as exc:
            self.sink("error", f"Could not write log file {path}: {exc}")
        self.lines = []


class SyncSession:
    def __init__(self, docs: str, model_path: str, package: str | None, log: Logger):
        self.docs, self.model_path, self.package, self.log = docs, model_path, package, log
        self.plan: Plan | None = None
        self.model_bytes: bytes | None = None

    @property
    def log_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(self.model_path)), LOG_NAME)

    def _header(self, what):
        now = _dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.log(f"===== {what}  {now}  (sdoc2gaphor {VERSION})", "head")
        self.log(f"StrictDoc folder: {os.path.abspath(self.docs)}")
        self.log(f"Gaphor model:     {os.path.abspath(self.model_path)}")

    def _analyse(self) -> tuple[Plan, GaphorModel]:
        if not os.path.isfile(self.model_path):
            raise SyncError(f"Gaphor model not found: {self.model_path}")
        sdoc = read_strictdoc(self.docs)
        model = GaphorModel(self.model_path)
        return make_plan(sdoc, model, self.package), model

    def _report(self, plan: Plan):
        for line in plan.info:
            self.log(line)
        for kind in ("ADD", "TEXT", "NAME", "DERIVE"):
            for a in plan.actions:
                if a.kind == kind:
                    self.log(a.describe(), kind.lower())
        for w in plan.warnings:
            self.log("WARNING " + w, "warn")
        counts = {k: sum(a.kind == k for a in plan.actions) for k in ("ADD", "TEXT", "NAME", "DERIVE")}
        self.log(f"Summary: {counts['ADD']} to add, {counts['TEXT']} texts and {counts['NAME']} names "
                 f"to overwrite, {counts['DERIVE']} <<deriveReqt>> to add, "
                 f"{len(plan.warnings)} warnings.", "head")

    def check(self) -> Plan | None:
        self._header("CHECK")
        try:
            plan, model = self._analyse()
        except SyncError as exc:
            self.log("ERROR " + str(exc), "error")
            self.plan = None
            self.log.flush_to(self.log_path)
            return None
        self.plan, self.model_bytes = plan, model.raw
        self._report(plan)
        if plan.actions:
            self.log("Nothing has been written yet. Press \"Apply Changes\" to carry out the actions above.", "head")
        else:
            self.log("The model is in sync with StrictDoc. Nothing to do.", "head")
        self.log.flush_to(self.log_path)
        return plan

    def apply(self) -> bool:
        self._header("APPLY")
        try:
            if self.plan is None:
                raise SyncError("Run a check first.")
            plan, model = self._analyse()
            if model.raw != self.model_bytes or plan.signature() != self.plan.signature():
                self.log("The StrictDoc documents or the model changed since the check. "
                         "Nothing was written. Here is the new check; press \"Apply Changes\" again.", "warn")
                self.plan, self.model_bytes = plan, model.raw
                self._report(plan)
                self.log.flush_to(self.log_path)
                return False
            if not plan.actions:
                self.log("Nothing to do.", "head")
                self.log.flush_to(self.log_path)
                return True
            backup = self._backup()
            apply_plan(plan, model)
            data = model.serialize()
            _verify_bytes(data, plan)  # parse again before replacing the file
            tmp = self.model_path + ".sdoc2gaphor.tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, self.model_path)
            for a in plan.actions:
                self.log("done    " + a.describe().split("\n")[0], a.kind.lower())
            self.log(f"Backup of the previous model: {backup}")
            self.log(f"Applied {len(plan.actions)} actions. Open the model in Gaphor; new requirements "
                     f"are in the model tree under {plan.package_path}.", "head")
            self.plan, self.model_bytes = None, None
            self.log.flush_to(self.log_path)
            return True
        except (SyncError, OSError) as exc:
            self.log("ERROR " + str(exc) + "  Nothing was written.", "error")
            self.log.flush_to(self.log_path)
            return False

    def _backup(self) -> str:
        folder = os.path.join(os.path.dirname(os.path.abspath(self.model_path)), BACKUP_DIR)
        os.makedirs(folder, exist_ok=True)
        stem = os.path.splitext(os.path.basename(self.model_path))[0]
        stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = os.path.join(folder, f"{stem}-{stamp}.gaphor")
        n = 2
        while os.path.exists(dest):
            dest = os.path.join(folder, f"{stem}-{stamp}-{n}.gaphor")
            n += 1
        shutil.copy2(self.model_path, dest)
        mine = sorted(f for f in os.listdir(folder) if f.startswith(stem + "-") and f.endswith(".gaphor"))
        for old in mine[:-BACKUPS_KEPT]:
            try:
                os.remove(os.path.join(folder, old))
            except OSError:
                pass
        return dest


def _verify_bytes(data: bytes, plan: Plan) -> None:
    """Re-read the serialized model and check that every action is in it."""
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".gaphor")
    try:
        tmp.write(data)
        tmp.close()
        model = GaphorModel(tmp.name)
    finally:
        os.unlink(tmp.name)
    uids = {}
    for el in model.elements(NS_SYSML, "Requirement"):
        uids.setdefault(norm(model.val(el, "externalId")), el)
    for a in plan.actions:
        el = uids.get(a.uid)
        if el is None:
            raise SyncError(f"Verification failed: {a.uid} missing after writing.")
        if a.kind == "TEXT" and norm(model.val(el, "text")) != a.new:
            raise SyncError(f"Verification failed: text of {a.uid}.")
        if a.kind in ("ADD", "NAME") and norm(model.val(el, "name")) != a.new:
            raise SyncError(f"Verification failed: name of {a.uid}.")


# --------------------------------------------------------------------------
# GUI (Tkinter, part of the Python standard library)
# --------------------------------------------------------------------------

def run_gui():
    import queue
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from tkinter.scrolledtext import ScrolledText

    settings = {}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        pass

    if sys.platform.startswith("win"):
        try:  # sharp text on high-DPI screens
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    root.title("sdoc2gaphor - StrictDoc → Gaphor requirements sync")
    root.geometry("980x640")
    root.minsize(700, 420)

    docs_var = tk.StringVar(value=settings.get("docs", ""))
    model_var = tk.StringVar(value=settings.get("model", ""))
    pkg_var = tk.StringVar()
    status_var = tk.StringVar(value="Choose the StrictDoc folder and the Gaphor model, then press Check.")
    pkg_ids: dict[str, str] = {}
    state = {"session": None, "busy": False}
    events: queue.Queue = queue.Queue()

    frm = ttk.Frame(root, padding=10)
    frm.pack(fill="both", expand=True)
    frm.columnconfigure(1, weight=1)

    def browse_docs():
        d = filedialog.askdirectory(title="StrictDoc folder (contains the .sdoc files)",
                                    initialdir=docs_var.get() or os.getcwd())
        if d:
            docs_var.set(d)
            invalidate()

    def browse_model():
        f = filedialog.askopenfilename(title="Gaphor model",
                                       filetypes=[("Gaphor model", "*.gaphor"), ("All files", "*")],
                                       initialdir=os.path.dirname(model_var.get()) or os.getcwd())
        if f:
            model_var.set(f)
            load_packages()
            invalidate()

    ttk.Label(frm, text="StrictDoc folder:").grid(row=0, column=0, sticky="w", pady=2)
    ttk.Entry(frm, textvariable=docs_var).grid(row=0, column=1, sticky="ew", padx=6)
    ttk.Button(frm, text="Browse…", command=browse_docs).grid(row=0, column=2)
    ttk.Label(frm, text="Gaphor model:").grid(row=1, column=0, sticky="w", pady=2)
    ttk.Entry(frm, textvariable=model_var).grid(row=1, column=1, sticky="ew", padx=6)
    ttk.Button(frm, text="Browse…", command=browse_model).grid(row=1, column=2)
    ttk.Label(frm, text="Package for new requirements:").grid(row=2, column=0, sticky="w", pady=2)
    pkg_box = ttk.Combobox(frm, textvariable=pkg_var, state="readonly")
    pkg_box.grid(row=2, column=1, sticky="ew", padx=6)

    bar = ttk.Frame(frm)
    bar.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(8, 4))
    check_btn = ttk.Button(bar, text="Check")
    apply_btn = ttk.Button(bar, text="Apply Changes", state="disabled")
    log_btn = ttk.Button(bar, text="Open log file")
    check_btn.pack(side="left")
    apply_btn.pack(side="left", padx=6)
    log_btn.pack(side="left")
    ttk.Label(bar, textvariable=status_var).pack(side="left", padx=12)

    out = ScrolledText(frm, wrap="word", height=20, font=("Courier", 11), state="disabled")
    out.grid(row=4, column=0, columnspan=3, sticky="nsew")
    frm.rowconfigure(4, weight=1)
    for tag, colour in (("add", "#1a7f37"), ("text", "#0550ae"), ("name", "#0550ae"),
                        ("derive", "#8250df"), ("warn", "#9a6700"), ("error", "#cf222e")):
        out.tag_configure(tag, foreground=colour)
    out.tag_configure("head", font=("Courier", 11, "bold"))

    def write(kind, text):
        out.configure(state="normal")
        out.insert("end", text + "\n", kind)
        out.see("end")
        out.configure(state="disabled")

    def load_packages():
        pkg_ids.clear()
        try:
            model = GaphorModel(model_var.get())
            pkgs = model.packages()
        except (SyncError, OSError, UnicodeDecodeError) as exc:
            pkg_box["values"] = []
            pkg_var.set("")
            write("error", f"ERROR {exc}")
            return
        for pid, path in pkgs:
            pkg_ids[path] = pid
        pkg_box["values"] = [p for _, p in pkgs]
        remembered = settings.get("package")
        if remembered in pkg_ids:
            pkg_var.set(remembered)
        elif pkgs:
            pkg_var.set(choose_package(model, None)[1])

    def invalidate(*_):
        state["session"] = None
        apply_btn.configure(state="disabled")

    def save_settings():
        try:
            with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
                json.dump({"docs": docs_var.get(), "model": model_var.get(),
                           "package": pkg_var.get()}, f)
        except OSError:
            pass

    def set_busy(busy, text=""):
        state["busy"] = busy
        check_btn.configure(state="disabled" if busy else "normal")
        if busy:
            apply_btn.configure(state="disabled")
        status_var.set(text)

    def worker(fn):
        try:
            result = fn()
        except Exception as exc:  # report unexpected errors instead of dying silently
            events.put(("log", "error", f"ERROR unexpected: {exc!r}"))
            result = None
        events.put(("done", result))

    def poll():
        try:
            while True:
                ev = events.get_nowait()
                if ev[0] == "log":
                    write(ev[1], ev[2])
                else:
                    finish(ev[1])
        except queue.Empty:
            pass
        root.after(100, poll)

    def finish(result):
        mode = state.get("mode")
        set_busy(False)
        sess = state["session"]
        if mode == "check":
            if result is None:
                status_var.set("Check failed, see the log.")
            elif result.actions:
                apply_btn.configure(state="normal")
                status_var.set(f"{len(result.actions)} changes ready. Review them, then Apply Changes.")
            else:
                status_var.set("In sync. Nothing to do.")
        else:
            if result:
                status_var.set("Changes applied. Open the model in Gaphor.")
                invalidate()
            elif sess is not None and sess.plan is not None and sess.plan.actions:
                apply_btn.configure(state="normal")
                status_var.set("Nothing written, see the log.")
            else:
                status_var.set("Nothing written, see the log.")

    def make_session():
        def sink(kind, text):
            events.put(("log", kind, text))
        pkg = pkg_ids.get(pkg_var.get()) or None
        return SyncSession(docs_var.get(), model_var.get(), pkg, Logger(sink))

    def do_check():
        if state["busy"]:
            return
        if not docs_var.get() or not model_var.get():
            messagebox.showinfo("sdoc2gaphor", "Choose the StrictDoc folder and the Gaphor model first.")
            return
        if not pkg_ids:
            load_packages()
        save_settings()
        sess = make_session()
        state["session"], state["mode"] = sess, "check"
        set_busy(True, "Running StrictDoc export…")
        threading.Thread(target=worker, args=(sess.check,), daemon=True).start()

    def do_apply():
        sess = state["session"]
        if state["busy"] or sess is None:
            return
        if not messagebox.askokcancel(
                "Apply Changes",
                "Close this model in Gaphor first (or at least do not save it there "
                "afterwards): Gaphor would overwrite the changes when it saves.\n\n"
                "A backup is written to sdoc2gaphor_backups/ next to the model.\n\nApply now?"):
            return
        apply_without_dialog()

    def apply_without_dialog():  # also used by the tests
        if state["session"] is not None and not state["busy"]:
            state["mode"] = "apply"
            set_busy(True, "Applying…")
            threading.Thread(target=worker, args=(state["session"].apply,), daemon=True).start()

    def open_log():
        if not model_var.get():
            return
        path = os.path.join(os.path.dirname(os.path.abspath(model_var.get())), LOG_NAME)
        if not os.path.exists(path):
            messagebox.showinfo("sdoc2gaphor", f"No log file yet:\n{path}")
            return
        if sys.platform.startswith("win"):
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])

    check_btn.configure(command=do_check)
    apply_btn.configure(command=do_apply)
    log_btn.configure(command=open_log)
    pkg_box.bind("<<ComboboxSelected>>", invalidate)
    docs_var.trace_add("write", invalidate)
    model_var.trace_add("write", invalidate)
    if model_var.get() and os.path.isfile(model_var.get()):
        load_packages()
    write("head", f"sdoc2gaphor {VERSION}: one-way sync StrictDoc → Gaphor.")
    write("info", "Check compares and lists the changes; nothing is written until you press Apply Changes.")
    root.sdoc2gaphor_test_hook = dict(docs=docs_var, model=model_var, package=pkg_var,
                                      check=do_check, apply=apply_without_dialog,
                                      output=out, status=status_var, state=state)
    poll()
    return root


# --------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="One-way requirements sync StrictDoc -> Gaphor. Without arguments the GUI starts.")
    ap.add_argument("docs", nargs="?", help="StrictDoc folder (e.g. docs)")
    ap.add_argument("model", nargs="?", help="Gaphor model (.gaphor)")
    ap.add_argument("--apply", action="store_true", help="apply the changes (default: check only)")
    ap.add_argument("--package", help="package for new requirements (name or path)")
    ap.add_argument("--version", action="version", version=f"sdoc2gaphor {VERSION}")
    args = ap.parse_args(argv)

    if not args.docs and not args.model:
        try:
            root = run_gui()
        except ImportError:
            print("Tkinter is not available in this Python. Use the command line: "
                  "python sdoc2gaphor.py DOCS MODEL.gaphor [--apply]", file=sys.stderr)
            return 1
        root.mainloop()
        return 0
    if not (args.docs and args.model):
        ap.error("give both DOCS and MODEL, or nothing for the GUI")

    def sink(kind, text):
        print(text, file=sys.stderr if kind == "error" else sys.stdout, flush=True)

    sess = SyncSession(args.docs, args.model, args.package, Logger(sink))
    plan = sess.check()
    if plan is None:
        return 1
    if not plan.actions:
        return 0
    if not args.apply:
        return 2
    return 0 if sess.apply() else 1


if __name__ == "__main__":
    sys.exit(main())
