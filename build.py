#!/usr/bin/env python3
"""Builds the Clip Library add-on from the addon folder. Needs only Python, no extra packages.

	python build.py                 build dist/clipLibrary-<version>.nvda-addon
	python build.py --strings       list the strings that a translation does not have yet

For each add-on:
	1. doc/<lang>/readme.md  ->  readme.html
	2. locale/<lang>/LC_MESSAGES/nvda.po  ->  nvda.mo
	3. checks that every Python file compiles
	4. dist/<name>-<version>.nvda-addon
"""

import ast
import html
import py_compile
import re
import struct
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
ADDONS = ("addon",)

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<title>{title}</title>
<link rel="stylesheet" href="../style.css">
</head>
<body>
{body}
</body>
</html>
"""


# ----------------------------------------------------------------------
# Markdown (the small part that the readme files use)
# ----------------------------------------------------------------------

def _inline(text):
	text = html.escape(text, quote=False)
	text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
	text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
	text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
	text = re.sub(r"&lt;(https?://[^&\s]+)&gt;", r'<a href="\1">\1</a>', text)
	return text


def markdownToHtml(source):
	out = []
	lines = source.splitlines()
	i = 0
	paragraph = []
	# Stack of open lists: (indent, tag)
	lists = []

	def flushParagraph():
		if paragraph:
			out.append("<p>" + _inline(" ".join(paragraph)) + "</p>")
			paragraph.clear()

	def closeLists(indent=-1):
		while lists and lists[-1][0] > indent:
			out.append(f"</li></{lists.pop()[1]}>")

	while i < len(lines):
		line = lines[i].rstrip()
		stripped = line.lstrip()
		indent = len(line) - len(stripped)
		listMatch = re.match(r"(\*|-|\d+\.)\s+(.*)", stripped)
		if not stripped:
			flushParagraph()
			i += 1
			continue
		if stripped.startswith("#"):
			flushParagraph()
			closeLists()
			level = len(stripped) - len(stripped.lstrip("#"))
			out.append(f"<h{level}>{_inline(stripped[level:].strip())}</h{level}>")
		elif stripped.startswith("|"):
			flushParagraph()
			closeLists()
			rows = []
			while i < len(lines) and lines[i].strip().startswith("|"):
				rows.append([cell.strip() for cell in lines[i].strip().strip("|").split("|")])
				i += 1
			out.append("<table>")
			for n, row in enumerate(rows):
				if n == 1 and all(re.fullmatch(r":?-+:?", cell) for cell in row):
					continue
				tag = "th" if n == 0 else "td"
				out.append("<tr>" + "".join(f"<{tag}>{_inline(cell)}</{tag}>" for cell in row) + "</tr>")
			out.append("</table>")
			continue
		elif listMatch:
			flushParagraph()
			tag = "ol" if listMatch.group(1)[0].isdigit() else "ul"
			if lists and lists[-1][0] > indent:
				closeLists(indent)
			if lists and lists[-1][0] == indent:
				out.append("</li>")
			else:
				out.append(f"<{tag}>")
				lists.append((indent, tag))
			out.append("<li>" + _inline(listMatch.group(2)))
		elif lists and indent > 0:
			out.append(" " + _inline(stripped))
		else:
			closeLists()
			paragraph.append(stripped)
		i += 1
	flushParagraph()
	closeLists()
	return "\n".join(out)


def buildDocs(addon):
	for source in sorted(addon.glob("doc/*/readme.md")):
		text = source.read_text(encoding="utf-8")
		title = text.splitlines()[0].lstrip("# ").strip() if text else addon.name
		lang = source.parent.name
		page = HTML_TEMPLATE.format(lang=lang, title=html.escape(title), body=markdownToHtml(text))
		source.with_suffix(".html").write_text(page, encoding="utf-8")
		print(f"  {source.with_suffix('.html').relative_to(ROOT)}")


# ----------------------------------------------------------------------
# Translations
# ----------------------------------------------------------------------

def _unquote(text):
	return ast.literal_eval(text)


def readPo(path):
	"""Returns {msgid: msgstr}, without fuzzy and untranslated entries. The header has msgid ''"""
	entries = {}
	text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
	# Entries are separated by empty lines
	for block in re.split(r"\n[ \t]*\n", text):
		msgid = msgstr = target = None
		fuzzy = False
		for raw in block.splitlines():
			line = raw.strip()
			if line.startswith("#,") and "fuzzy" in line:
				fuzzy = True
			elif line.startswith("msgid "):
				msgid, target = _unquote(line[6:]), "id"
			elif line.startswith("msgstr "):
				msgstr, target = _unquote(line[7:]), "str"
			elif line.startswith('"'):
				if target == "id":
					msgid += _unquote(line)
				elif target == "str":
					msgstr += _unquote(line)
		if msgid is not None and msgstr is not None and not fuzzy and (msgstr or msgid == ""):
			entries[msgid] = msgstr
	return entries


def writeMo(entries, path):
	keys = sorted(entries)
	ids = b""
	strs = b""
	offsets = []
	for key in keys:
		k, v = key.encode("utf-8"), entries[key].encode("utf-8")
		offsets.append((len(ids), len(k), len(strs), len(v)))
		ids += k + b"\0"
		strs += v + b"\0"
	keyStart = 7 * 4 + 16 * len(keys)
	valueStart = keyStart + len(ids)
	koffsets, voffsets = [], []
	for o1, l1, o2, l2 in offsets:
		koffsets += [l1, o1 + keyStart]
		voffsets += [l2, o2 + valueStart]
	output = struct.pack("Iiiiiii", 0x950412DE, 0, len(keys), 7 * 4, 7 * 4 + len(keys) * 8, 0, 0)
	output += struct.pack(f"{len(koffsets)}i", *koffsets) + struct.pack(f"{len(voffsets)}i", *voffsets)
	path.write_bytes(output + ids + strs)


def buildTranslations(addon):
	for po in sorted(addon.glob("locale/*/LC_MESSAGES/*.po")):
		entries = readPo(po)
		writeMo(entries, po.with_suffix(".mo"))
		print(f"  {po.with_suffix('.mo').relative_to(ROOT)} ({len(entries) - 1} strings)")


def sourceStrings(addon):
	"""Every text in _("...") of the add-on's Python files"""
	strings = set()
	for path in addon.rglob("*.py"):
		tree = ast.parse(path.read_text(encoding="utf-8"))
		for node in ast.walk(tree):
			if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "_" and node.args:
				arg = node.args[0]
				if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
					strings.add(arg.value)
	return strings


def reportStrings(addon):
	strings = sourceStrings(addon)
	for po in sorted(addon.glob("locale/*/LC_MESSAGES/*.po")):
		have = readPo(po)
		missing = sorted(strings - set(have))
		unused = sorted(set(have) - strings - {""})
		print(f"{po.relative_to(ROOT)}: {len(strings) - len(missing)} of {len(strings)} translated")
		for text in missing:
			print(f"  MISSING: {text!r}")
		for text in unused:
			print(f"  not used any more: {text!r}")


# ----------------------------------------------------------------------
# Package
# ----------------------------------------------------------------------

def manifestValue(addon, key):
	text = (addon / "manifest.ini").read_text(encoding="utf-8")
	match = re.search(rf"^{key}\s*=\s*(.+?)\s*$", text, re.MULTILINE)
	if not match:
		sys.exit(f"{addon.name}/manifest.ini has no {key}")
	return match.group(1).strip('"')


def checkPython(addon):
	for path in sorted(addon.rglob("*.py")):
		py_compile.compile(str(path), cfile=str(DIST / "pycheck" / "x.pyc"), doraise=True)


def package(addon):
	name, version = manifestValue(addon, "name"), manifestValue(addon, "version")
	DIST.mkdir(exist_ok=True)
	target = DIST / f"{name}-{version}.nvda-addon"
	with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
		for path in sorted(addon.rglob("*")):
			if path.is_dir() or "__pycache__" in path.parts or path.suffix in (".pyc", ".pyo"):
				continue
			archive.write(path, path.relative_to(addon).as_posix())
	print(f"  {target.relative_to(ROOT)}")


def main(args):
	if "--strings" in args:
		for name in ADDONS:
			reportStrings(ROOT / name)
		return
	names = [a for a in args if not a.startswith("-")] or ADDONS
	for name in names:
		addon = ROOT / name
		print(name)
		buildDocs(addon)
		buildTranslations(addon)
		checkPython(addon)
		package(addon)


if __name__ == "__main__":
	main(sys.argv[1:])
