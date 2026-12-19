# Clip Library add-on for NVDA
# Copyright (C) 2026 Dr. Narayan B Raikar
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""The library: the automatic history of copied text and the groups of saved text.

Every item is a dict:
	id      unique text
	text    the text itself
	title   a short name given by the user ("" if none)
	group   name of the group the item is saved in, "" for the history
	created when the item was first copied or saved (seconds since 1970)
	used    when it was last copied or pasted
	uses    how many times it was pasted
	app     the program it was copied in ("" if not known)

History items are removed automatically when there are too many. Saved items stay until the user deletes them.
The file is written atomically (a temporary file, then a rename), so a crash never leaves half a file.
"""

import json
import os
import threading
import time
import uuid

from logHandler import log

FILE_VERSION = 1
HISTORY = ""


def newItem(text, group=HISTORY, title="", app=""):
	now = time.time()
	return {
		"id": uuid.uuid4().hex,
		"text": text,
		"title": title,
		"group": group,
		"created": now,
		"used": now,
		"uses": 0,
		"app": app,
	}


def _cleanItem(raw):
	"""Returns a valid item made from data read from a file, or None"""
	if isinstance(raw, str):
		raw = {"text": raw}
	if not isinstance(raw, dict):
		return None
	text = raw.get("text")
	if not isinstance(text, str) or not text.strip():
		return None
	item = newItem(text)
	for key in ("title", "group", "app"):
		if isinstance(raw.get(key), str):
			# A name, group or program is one line
			item[key] = normalizeSpaces(raw[key])
	# An empty or missing id gets a new one: two items with the same empty id would make one of them disappear
	if isinstance(raw.get("id"), str) and raw["id"].strip():
		item["id"] = raw["id"]
	for key in ("created", "used"):
		if isinstance(raw.get(key), (int, float)) and not isinstance(raw.get(key), bool):
			item[key] = float(raw[key])
	if isinstance(raw.get("uses"), int) and not isinstance(raw.get("uses"), bool):
		item["uses"] = raw["uses"]
	item["group"] = item["group"].strip()
	return item


def normalizeSpaces(text):
	return " ".join(text.split())


def startOf(text, chars):
	"""The start of the text with its spaces and line breaks made single spaces, at least chars long when the text is.
	Only the start is looked at, so a very long item costs no more than a short one"""
	size = chars * 2 + 64
	while True:
		part = normalizeSpaces(text[:size])
		if len(part) > chars or size >= len(text):
			return part
		size *= 4


def writeJson(path, data):
	"""Writes the file atomically: a temporary file, then a rename. A program that has the file open for a moment
	(a virus scanner, a backup tool) can make the rename fail, so it is tried a few times"""
	folder = os.path.dirname(path)
	if folder:
		os.makedirs(folder, exist_ok=True)
	temporary = path + ".tmp"
	with open(temporary, "w", encoding="utf-8") as f:
		json.dump(data, f, ensure_ascii=False, indent=1)
	for attempt in range(5):
		try:
			os.replace(temporary, path)
			return
		except PermissionError:
			if attempt == 4:
				raise
			time.sleep(0.2)


class Library:

	def __init__(self, path):
		self.path = path
		self.items = []
		self.groups = []
		self.loadError = None
		# Lower-case text for searching, by id: (title, text, group, lower-case text)
		self._searchCache = {}
		# Only one save writes the file at a time
		self._writeLock = threading.Lock()

	# ------------------------------------------------------------------
	# File
	# ------------------------------------------------------------------

	def load(self):
		self.items, self.groups, self.loadError = [], [], None
		if not os.path.exists(self.path):
			return
		try:
			with open(self.path, "r", encoding="utf-8") as f:
				data = json.load(f)
		except Exception as e:
			# Keep the damaged file for the user, and start with an empty library
			broken = self.path + ".damaged"
			try:
				os.replace(self.path, broken)
			except OSError:
				pass
			self.loadError = str(e)
			log.error(f"Clip Library: the library file could not be read and was renamed to {broken}", exc_info=True)
			return
		self._takeData(data)

	def _takeData(self, data):
		rawItems = data.get("items") if isinstance(data, dict) else None
		rawGroups = data.get("groups") if isinstance(data, dict) else None
		if not isinstance(rawItems, list):
			rawItems = []
		if not isinstance(rawGroups, list):
			rawGroups = []
		seen = set()
		for raw in rawItems:
			item = _cleanItem(raw)
			if item is None or item["id"] in seen:
				continue
			seen.add(item["id"])
			self.items.append(item)
		for name in rawGroups:
			if isinstance(name, str) and name.strip():
				self.addGroup(name)
		for item in self.items:
			if item["group"]:
				self.addGroup(item["group"])

	def snapshot(self, keepHistory=True):
		"""A copy of what is saved. It is quick to make (the texts are shared, not copied), and it can be written
		to the file in another thread while the library goes on changing"""
		items = [dict(item) for item in self.items if keepHistory or item["group"]]
		return {"version": FILE_VERSION, "groups": list(self.groups), "items": items}

	def write(self, data):
		with self._writeLock:
			writeJson(self.path, data)

	def save(self, keepHistory=True):
		self.write(self.snapshot(keepHistory))

	# ------------------------------------------------------------------
	# Groups
	# ------------------------------------------------------------------

	def addGroup(self, name):
		name = name.strip()
		if name and not self.hasGroup(name):
			self.groups.append(name)
			self.groups.sort(key=str.lower)
		return self.findGroup(name) or name

	def findGroup(self, name):
		"""The group with this name, ignoring case, or None"""
		lower = name.strip().lower()
		for group in self.groups:
			if group.lower() == lower:
				return group
		return None

	def hasGroup(self, name):
		return self.findGroup(name) is not None

	def renameGroup(self, old, new):
		new = new.strip()
		if not new or old not in self.groups:
			return False
		existing = self.findGroup(new)
		if existing is not None and existing != old:
			# Renaming to another group's name joins the two groups
			target = existing
			self.groups.remove(old)
		else:
			target = new
			self.groups[self.groups.index(old)] = new
			self.groups.sort(key=str.lower)
		for item in self.items:
			if item["group"] == old:
				item["group"] = target
		return True

	def deleteGroup(self, name):
		"""Removes the group. Its items go back to the history, so nothing is lost by mistake. Returns their number"""
		if name not in self.groups:
			return 0
		self.groups.remove(name)
		moved = 0
		for item in self.items:
			if item["group"] == name:
				item["group"] = HISTORY
				moved += 1
		return moved

	def countIn(self, group):
		return sum(1 for item in self.items if item["group"] == group)

	def counts(self):
		"""The number of items of every group ("" is the history), in one pass"""
		result = {}
		for item in self.items:
			result[item["group"]] = result.get(item["group"], 0) + 1
		return result

	# ------------------------------------------------------------------
	# Items
	# ------------------------------------------------------------------

	def findById(self, itemId):
		for item in self.items:
			if item["id"] == itemId:
				return item
		return None

	def findText(self, text, group=None):
		for item in self.items:
			if item["text"] == text and (group is None or item["group"] == group):
				return item
		return None

	def recordCopy(self, text, app="", historySize=300):
		"""Text was copied. Returns the item. Text that is already in the library is not added twice: it only
		becomes the most recent"""
		item = self.findText(text)
		if item is not None:
			item["used"] = time.time()
			if app:
				item["app"] = app
			return item
		item = newItem(text, app=app)
		self.items.append(item)
		self.trimHistory(historySize)
		return item

	def add(self, text, group=HISTORY, title=""):
		if group:
			group = self.addGroup(group)
		item = newItem(text, group=group, title=title.strip())
		self.items.append(item)
		return item

	def update(self, item, text=None, title=None, group=None):
		if text is not None:
			item["text"] = text
		if title is not None:
			item["title"] = title.strip()
		if group is not None:
			item["group"] = self.addGroup(group) if group else HISTORY

	def markUsed(self, item):
		item["used"] = time.time()
		item["uses"] = int(item.get("uses", 0)) + 1

	def delete(self, items):
		ids = {item["id"] for item in items}
		self.items = [item for item in self.items if item["id"] not in ids]

	def restore(self, item, position):
		"""Brings back a deleted item at its old place (its group comes back too)"""
		if self.findById(item["id"]) is not None:
			return
		if item["group"]:
			item["group"] = self.addGroup(item["group"])
		self.items.insert(max(0, min(position, len(self.items))), item)

	def clearHistory(self):
		count = self.countIn(HISTORY)
		self.items = [item for item in self.items if item["group"]]
		return count

	def trimHistory(self, historySize):
		history = [item for item in self.items if not item["group"]]
		if len(history) <= historySize:
			return
		history.sort(key=lambda item: item["used"], reverse=True)
		remove = {item["id"] for item in history[historySize:]}
		self.items = [item for item in self.items if item["id"] not in remove]

	# ------------------------------------------------------------------
	# Finding
	# ------------------------------------------------------------------

	def query(self, group=None, search=""):
		"""Items of a group (None: all, "": the history) that contain every word of the search, in title, text or
		group name, ignoring case. The history and the full list are newest first; a group is in alphabetical order"""
		words = search.lower().split()
		result = []
		for item in self.items:
			if group is not None and item["group"] != group:
				continue
			if words:
				haystack = self._searchText(item)
				if not all(word in haystack for word in words):
					continue
			result.append(item)
		if group:
			result.sort(key=lambda item: (item["title"] or startOf(item["text"], 60)).lower())
		else:
			result.sort(key=lambda item: item["used"], reverse=True)
		return result

	def _searchText(self, item):
		"""The lower-case title, text and group of the item. Kept between searches, so that typing in the search
		field does not lower-case every long text again"""
		cached = self._searchCache.get(item["id"])
		if cached is not None and cached[0] is item["title"] and cached[1] is item["text"] and cached[2] is item["group"]:
			return cached[3]
		if len(self._searchCache) > 2 * len(self.items) + 100:
			# Forget the items that were deleted
			ids = {i["id"] for i in self.items}
			self._searchCache = {key: value for key, value in self._searchCache.items() if key in ids}
		haystack = f"{item['title']}\n{item['text']}\n{item['group']}".lower()
		self._searchCache[item["id"]] = (item["title"], item["text"], item["group"], haystack)
		return haystack

	# ------------------------------------------------------------------
	# Import and export
	# ------------------------------------------------------------------

	def exportTo(self, path):
		writeJson(path, self.snapshot(keepHistory=True))

	def importFrom(self, path, pinnedGroup):
		"""Adds the items of a Clip Library export, or of a Clip Manager history file (its pinned items go to
		pinnedGroup). Text that is already in the same group is skipped. Returns the number of added items.
		Raises ValueError if the file is not one of these"""
		# utf-8-sig: a file saved by Notepad may start with a byte order mark
		with open(path, "r", encoding="utf-8-sig") as f:
			data = json.load(f)
		incoming = []
		if isinstance(data, dict) and isinstance(data.get("items"), list):
			for name in data.get("groups") or []:
				if isinstance(name, str) and name.strip():
					self.addGroup(name)
			incoming = [_cleanItem(raw) for raw in data["items"]]
		elif isinstance(data, list):
			# Clip Manager: a list of {"text": ..., "pinned": ...} or of plain text
			for raw in data:
				item = _cleanItem(raw)
				if item is not None and isinstance(raw, dict) and raw.get("pinned"):
					item["group"] = pinnedGroup
				incoming.append(item)
		else:
			raise ValueError("unknown file")
		added = 0
		# Sets, so that a big file is imported quickly
		have = {(item["group"], item["text"]) for item in self.items}
		ids = {item["id"] for item in self.items}
		for item in incoming:
			if item is None:
				continue
			if item["group"]:
				item["group"] = self.addGroup(item["group"])
			if (item["group"], item["text"]) in have:
				continue
			if item["id"] in ids:
				item["id"] = uuid.uuid4().hex
			self.items.append(item)
			have.add((item["group"], item["text"]))
			ids.add(item["id"])
			added += 1
		return added
