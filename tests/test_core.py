"""Tests of the parts of Clip Library that do not need NVDA or Windows: the library file and the changes made when
pasting. Run with: python -m unittest discover tests"""

import builtins
import json
import os
import sys
import tempfile
import types
import unittest

# The few NVDA modules that these parts import
_log = types.ModuleType("logHandler")
_log.log = types.SimpleNamespace(error=lambda *a, **k: None, debugWarning=lambda *a, **k: None)
sys.modules.setdefault("logHandler", _log)
_addonHandler = types.ModuleType("addonHandler")
_addonHandler.initTranslation = lambda: None
sys.modules.setdefault("addonHandler", _addonHandler)
builtins.__dict__.setdefault("_", lambda text: text)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "addon", "globalPlugins", "clipLibrary"))
import store  # noqa: E402
import transform  # noqa: E402


class LibraryTests(unittest.TestCase):

	def setUp(self):
		self.folder = tempfile.TemporaryDirectory()
		self.path = os.path.join(self.folder.name, "clipLibrary", "library.json")
		self.library = store.Library(self.path)

	def tearDown(self):
		self.folder.cleanup()

	def test_saveAndLoad(self):
		self.library.recordCopy("one")
		self.library.add("ನಮಸ್ಕಾರ", group="Replies", title="Hello")
		self.library.save()
		other = store.Library(self.path)
		other.load()
		self.assertEqual(sorted(i["text"] for i in other.items), ["one", "ನಮಸ್ಕಾರ"])
		self.assertEqual(other.groups, ["Replies"])
		with open(self.path, encoding="utf-8") as f:
			self.assertIn("ನಮಸ್ಕಾರ", f.read())

	def test_saveWithoutHistory(self):
		self.library.recordCopy("copied")
		self.library.add("kept", group="G")
		self.library.save(keepHistory=False)
		other = store.Library(self.path)
		other.load()
		self.assertEqual([i["text"] for i in other.items], ["kept"])

	def test_snapshotIsIndependent(self):
		item = self.library.add("a", group="G")
		data = self.library.snapshot()
		item["text"] = "changed"
		self.library.add("b", group="G")
		self.assertEqual([i["text"] for i in data["items"]], ["a"])

	def test_damagedFileIsKept(self):
		os.makedirs(os.path.dirname(self.path))
		with open(self.path, "w", encoding="utf-8") as f:
			f.write("{not json")
		self.library.load()
		self.assertTrue(self.library.loadError)
		self.assertTrue(os.path.exists(self.path + ".damaged"))
		self.assertEqual(self.library.items, [])

	def test_strangeFileShapes(self):
		os.makedirs(os.path.dirname(self.path))
		for data in ({"items": {"a": 1}, "groups": "abc"}, [1, 2], {"items": [None, 5, {"text": " "}, "plain"]}):
			with open(self.path, "w", encoding="utf-8") as f:
				json.dump(data, f)
			self.library.load()
			self.assertEqual(self.library.groups, [])
		self.assertEqual([i["text"] for i in self.library.items], ["plain"])

	def test_emptyAndDuplicateIds(self):
		self.library._takeData({"items": [{"id": "", "text": "a"}, {"id": "", "text": "b"}, {"id": "x", "text": "c"}, {"id": "x", "text": "d"}]})
		self.assertEqual([i["text"] for i in self.library.items], ["a", "b", "c"])

	def test_titleAndGroupAreOneLine(self):
		self.library._takeData({"items": [{"text": "a", "title": "two\nlines", "group": " My \n group "}]})
		item = self.library.items[0]
		self.assertEqual((item["title"], item["group"]), ("two lines", "My group"))

	def test_recordCopyDoesNotRepeat(self):
		first = self.library.recordCopy("same")
		second = self.library.recordCopy("same")
		self.assertIs(first, second)
		self.assertEqual(len(self.library.items), 1)

	def test_historyIsTrimmedButGroupsAreKept(self):
		self.library.add("saved", group="G")
		for n in range(20):
			item = self.library.recordCopy(f"text {n}", historySize=10)
			item["used"] = n
		self.assertEqual(self.library.countIn(store.HISTORY), 10)
		self.assertEqual(self.library.countIn("G"), 1)

	def test_counts(self):
		self.library.add("a", group="G")
		self.library.add("b", group="G")
		self.library.recordCopy("c")
		self.assertEqual(self.library.counts(), {"G": 2, "": 1})

	def test_search(self):
		self.library.add("Home address: Ankola", group="Addresses", title="Home")
		self.library.add("ಶೃಂಗೇರಿ ವಿಳಾಸ", group="Addresses")
		self.library.recordCopy("something else")
		self.assertEqual(len(self.library.query(None, "ankola home")), 1)
		self.assertEqual(len(self.library.query(None, "ADDRESSES")), 2)
		self.assertEqual(len(self.library.query(None, "ಶೃಂಗೇರಿ")), 1)
		self.assertEqual(len(self.library.query("", "")), 1)

	def test_searchSeesEdits(self):
		item = self.library.add("old words", group="G")
		self.assertEqual(len(self.library.query(None, "old")), 1)
		self.library.update(item, text="new words")
		self.assertEqual(len(self.library.query(None, "old")), 0)
		self.assertEqual(len(self.library.query(None, "new")), 1)
		self.library.update(item, title="Named")
		self.assertEqual(len(self.library.query(None, "named")), 1)

	def test_groupOrderIsByNameOrTitle(self):
		self.library.add("zebra", group="G")
		self.library.add("apple", group="G")
		self.library.add("mango", group="G", title="Banana")
		self.assertEqual([i["text"] for i in self.library.query("G")], ["apple", "mango", "zebra"])

	def test_renameAndJoinGroups(self):
		self.library.add("a", group="One")
		self.library.add("b", group="Two")
		self.assertTrue(self.library.renameGroup("One", "two"))
		self.assertEqual(self.library.groups, ["Two"])
		self.assertEqual(self.library.countIn("Two"), 2)

	def test_deleteGroupKeepsItems(self):
		self.library.add("a", group="One")
		self.assertEqual(self.library.deleteGroup("One"), 1)
		self.assertEqual(self.library.countIn(store.HISTORY), 1)

	def test_deleteAndRestoreSeveral(self):
		items = [self.library.add(t, group="G") for t in "abcd"]
		positions = [(item, self.library.items.index(item)) for item in (items[1], items[3])]
		self.library.delete([items[1], items[3]])
		for item, position in sorted(positions, key=lambda pair: pair[1]):
			self.library.restore(item, position)
		self.assertEqual([i["text"] for i in self.library.items], list("abcd"))

	def test_importExportAndClipManager(self):
		self.library.add("saved", group="G")
		export = os.path.join(self.folder.name, "export.json")
		self.library.exportTo(export)
		other = store.Library(os.path.join(self.folder.name, "other.json"))
		self.assertEqual(other.importFrom(export, "Pinned"), 1)
		# Importing twice adds nothing
		self.assertEqual(other.importFrom(export, "Pinned"), 0)
		clipManager = os.path.join(self.folder.name, "history.json")
		with open(clipManager, "w", encoding="utf-8-sig") as f:
			json.dump([{"text": "pin", "pinned": True}, "plain", {"text": "saved"}], f)
		self.assertEqual(other.importFrom(clipManager, "Pinned"), 3)
		self.assertEqual(other.countIn("Pinned"), 1)

	def test_importUnknownFile(self):
		path = os.path.join(self.folder.name, "x.json")
		with open(path, "w", encoding="utf-8") as f:
			json.dump(5, f)
		with self.assertRaises(ValueError):
			self.library.importFrom(path, "Pinned")

	def test_startOf(self):
		self.assertEqual(store.startOf("a  b\n\nc", 100), "a b c")
		longText = "\n" * 5000 + "word " * 100000
		start = store.startOf(longText, 150)
		self.assertTrue(start.startswith("word word"))
		self.assertGreater(len(start), 150)
		self.assertLess(len(start), 2000)


class TransformTests(unittest.TestCase):

	def test_apply(self):
		self.assertEqual(transform.apply("a\n b  c", "oneLine"), "a b c")
		self.assertEqual(transform.apply("  a  b \n\n c ", "trim"), "a b\nc")
		self.assertEqual(transform.apply("Ab", "upper"), "AB")
		self.assertEqual(transform.apply("Ab", "lower"), "ab")
		self.assertEqual(transform.apply("ab cd", "title"), "Ab Cd")
		self.assertEqual(transform.apply("x", None), "x")

	def test_placeholders(self):
		text, back = transform.expandPlaceholders("Dear {cursor},\nThanks {cursor}")
		self.assertEqual(text, "Dear ,\nThanks ")
		self.assertEqual(back, len(",\nThanks "))
		text, back = transform.expandPlaceholders("{date} {time}")
		self.assertNotIn("{", text)
		self.assertIsNone(back)

	def test_cursorStepsInKannada(self):
		# ನ ಮ ಸ್ ಕಾ ರ: five letters, eight characters
		self.assertEqual(transform.leftArrowSteps("ನಮಸ್ಕಾರ"), 5)
		self.assertEqual(transform.leftArrowSteps("ಕಿ\r\nab"), 4)
		self.assertEqual(transform.leftArrowSteps("नमस्ते"), 4)
		self.assertEqual(transform.leftArrowSteps(""), 0)


if __name__ == "__main__":
	unittest.main()
