# Clip Library add-on for NVDA
# Copyright (C) 2026 Dr. Narayan B Raikar
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""The windows of Clip Library: the library window, the item window, the groups window and the settings panel."""

import os
import time
import wx
import gui
import ui
import config
import addonHandler
from gui import guiHelper, nvdaControls
from gui.settingsDialogs import SettingsPanel
from logHandler import log

from .store import HISTORY, normalizeSpaces, startOf
from . import transform

addonHandler.initTranslation()

CONFIG_SECTION = "clipLibrary"
# The group that receives the pinned items of a Clip Manager history
# Translators: Name of the group that receives the pinned items imported from Clip Manager
PINNED_GROUP = _("Pinned")
# Translators: The name of the automatic history in the lists of groups
HISTORY_LABEL = _("History (not saved)")
# The "Full text" field shows at most this many characters. A Windows rich edit field lays out a long text in an
# Indian script very slowly, and while it does, NVDA itself cannot speak. Space still reads the whole text.
PREVIEW_CHARS = 10000
# A font that has the letters of Kannada and the other Indian scripts as well as Latin (Windows 8 and later)
INDIC_FONT = "Nirmala UI"


def conf():
	return config.conf[CONFIG_SECTION]


def _confirm(parent, message, title):
	return gui.messageBox(message, title, wx.YES_NO | wx.NO_DEFAULT | wx.ICON_QUESTION, parent) == wx.YES


def useIndicFont(ctrl):
	"""Shows Kannada and the other Indian scripts in the field with a font that has their letters"""
	try:
		if not wx.FontEnumerator.IsValidFacename(INDIC_FONT):
			return
		font = ctrl.GetFont()
		font.SetFaceName(INDIC_FONT)
		ctrl.SetFont(font)
		if ctrl.GetWindowStyleFlag() & (wx.TE_RICH | wx.TE_RICH2):
			from . import windows
			windows.keepRichEditFont(ctrl.GetHandle())
	except Exception:
		log.debugWarning("Clip Library: unable to set the font", exc_info=True)


def itemLabel(item, maxChars, showGroup):
	"""The text of an item in the list: its name (if any), the start of its text, and its group when the list shows
	more than one group"""
	# Only the start of the text is looked at: a very long item makes the list no slower
	text = startOf(item["text"], maxChars)
	if len(text) > maxChars:
		text = text[:maxChars].rstrip() + "..."
	if item["title"]:
		# Translators: An item of the list: {title} is the name given by the user, {text} the start of the text
		text = _("{title}: {text}").format(title=normalizeSpaces(item["title"]), text=text)
	if showGroup and item["group"]:
		# Translators: An item of the list that is saved in a group
		text = _("{text} (in {group})").format(text=text, group=item["group"])
	return text


def _when(stamp):
	return time.strftime("%d-%m-%Y %H:%M", time.localtime(stamp))


def itemDetails(item):
	"""Where the item is, when and where it was copied, how often it was pasted, and how long it is"""
	text = item["text"]
	lines = text.count("\n") + 1
	parts = [item["group"] or _("History")]
	if item["app"]:
		# Translators: Part of the details of an item. {app} is the program, {when} the date and time
		parts.append(_("copied in {app} on {when}").format(app=item["app"], when=_when(item["created"])))
	else:
		# Translators: Part of the details of an item. {when} is the date and time
		parts.append(_("added on {when}").format(when=_when(item["created"])))
	# Translators: Part of the details of an item
	parts.append(_("pasted {count} times").format(count=item.get("uses", 0)))
	# Translators: Part of the details of an item
	parts.append(_("{chars} characters, {lines} lines").format(chars=len(text), lines=lines))
	if transform.hasPlaceholders(text):
		# Translators: Part of the details of an item that contains {date} or {time}
		parts.append(_("has placeholders"))
	return ". ".join(parts)


# ----------------------------------------------------------------------
# The window of one item
# ----------------------------------------------------------------------

class ItemDialog(wx.Dialog):
	"""New item, Edit item and Save to group. After OK, self.result is (title, group, text)"""

	def __init__(self, parent, library, heading, text="", title="", group=HISTORY, focus="title"):
		super().__init__(parent, title=heading, style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.library = library
		self.result = None
		main = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the name of an item
		self.titleCtrl = helper.addLabeledControl(_("&Name (optional):"), wx.TextCtrl, value=title)
		# Translators: Label of the group of an item
		self.groupCtrl = helper.addLabeledControl(
			_("&Group (choose one, or type a new name):"), wx.ComboBox,
			choices=[HISTORY_LABEL] + list(library.groups), style=wx.CB_DROPDOWN,
		)
		self.groupCtrl.SetValue(group if group else HISTORY_LABEL)
		# Translators: Label of the text of an item
		self.textCtrl = helper.addLabeledControl(_("&Text:"), wx.TextCtrl, value=text, style=wx.TE_MULTILINE, size=(500, 200))
		useIndicFont(self.textCtrl)
		helper.addDialogDismissButtons(self.CreateButtonSizer(wx.OK | wx.CANCEL), separated=True)
		self.Bind(wx.EVT_BUTTON, self.onOk, id=wx.ID_OK)
		# Control+Enter is OK also in the Text field, where Enter starts a new line
		self.Bind(wx.EVT_CHAR_HOOK, self.onCharHook)
		main.Add(helper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL | wx.EXPAND, proportion=1)
		self.SetSizer(main)
		main.Fit(self)
		self.CentreOnScreen()
		{"title": self.titleCtrl, "group": self.groupCtrl, "text": self.textCtrl}.get(focus, self.titleCtrl).SetFocus()

	def onCharHook(self, evt):
		if evt.GetKeyCode() in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and evt.ControlDown() and not evt.AltDown() and not evt.ShiftDown():
			self.onOk(None)
		else:
			evt.Skip()

	def onOk(self, evt):
		text = self.textCtrl.GetValue()
		if not text.strip():
			# Translators: Shown when the user tries to keep an item without text
			gui.messageBox(_("Please type the text of the item."), self.GetTitle(), wx.OK | wx.ICON_ERROR, self)
			self.textCtrl.SetFocus()
			return
		group = self.groupCtrl.GetValue().strip()
		if group == HISTORY_LABEL:
			group = HISTORY
		self.result = (self.titleCtrl.GetValue().strip(), group, text)
		self.EndModal(wx.ID_OK)


# ----------------------------------------------------------------------
# The groups window
# ----------------------------------------------------------------------

class GroupsDialog(wx.Dialog):

	def __init__(self, parent, plugin):
		# Translators: Title of the window to manage groups
		super().__init__(parent, title=_("Groups"))
		self.plugin = plugin
		self.library = plugin.library
		main = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)
		# Translators: Label of the list of groups
		self.list = helper.addLabeledControl(_("&Groups:"), wx.ListBox, size=(350, 200))
		# The group to show in the library after this window closes (Enter on a group)
		self.chosen = None
		# Groups renamed or deleted here: {old name: new name, or None when deleted}
		self.changed = {}
		# Like the library window: the actions are in the context menu, only Close is a button
		helper.addDialogDismissButtons(self.CreateButtonSizer(wx.CLOSE), separated=True)
		self.Bind(wx.EVT_BUTTON, lambda evt: self.EndModal(wx.ID_CLOSE), id=wx.ID_CLOSE)
		self.SetEscapeId(wx.ID_CLOSE)
		# A char hook sees Enter before the dialog gives it to a button
		self.Bind(wx.EVT_CHAR_HOOK, self.onListKey)
		self.list.Bind(wx.EVT_CONTEXT_MENU, self.onContextMenu)
		self.list.Bind(wx.EVT_LISTBOX_DCLICK, lambda evt: self.onShow(None))
		main.Add(helper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL | wx.EXPAND)
		self.SetSizer(main)
		main.Fit(self)
		self.CentreOnScreen()
		self.refresh()
		self.list.SetFocus()

	def refresh(self, select=None):
		labels = []
		for group in self.library.groups:
			# Translators: A group in the groups window. {count} is the number of its items
			labels.append(_("{group}, {count} items").format(group=group, count=self.library.countIn(group)))
		self.list.Set(labels)
		if self.library.groups:
			index = self.library.groups.index(select) if select in self.library.groups else 0
			self.list.SetSelection(index)

	def selected(self):
		index = self.list.GetSelection()
		if 0 <= index < len(self.library.groups):
			return self.library.groups[index]
		# Translators: Spoken when a group command is used but there is no group
		ui.message(_("No group is selected."))
		return None

	def onListKey(self, evt):
		key = evt.GetKeyCode()
		plain = not evt.HasAnyModifiers()
		if self.FindFocus() is not self.list:
			evt.Skip()
		elif key == wx.WXK_DELETE and plain:
			self.onDelete(None)
		elif key == wx.WXK_F2 and plain:
			self.onRename(None)
		elif key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and plain:
			self.onShow(None)
		elif key == ord("N") and evt.ControlDown() and not evt.AltDown() and not evt.ShiftDown():
			self.onNew(None)
		else:
			evt.Skip()

	def onContextMenu(self, evt):
		menu = wx.Menu()
		hasGroup = bool(self.library.groups) and self.list.GetSelection() >= 0
		for label, handler, enabled in (
			# Translators: An item of the context menu of the groups window
			(_("&Show this group\tEnter"), self.onShow, hasGroup),
			# Translators: An item of the context menu of the groups window
			(_("&New group...\tCtrl+N"), self.onNew, True),
			# Translators: An item of the context menu of the groups window
			(_("&Rename...\tF2"), self.onRename, hasGroup),
			# Translators: An item of the context menu of the groups window
			(_("&Delete\tDelete"), self.onDelete, hasGroup),
		):
			menuItem = menu.Append(wx.ID_ANY, label)
			menuItem.Enable(enabled)
			self.Bind(wx.EVT_MENU, handler, menuItem)
		self.list.PopupMenu(menu)
		menu.Destroy()

	def onShow(self, evt):
		group = self.selected()
		if group is not None:
			self.chosen = group
			self.EndModal(wx.ID_OK)

	def _askName(self, heading, value=""):
		# Translators: Label of the field for the name of a group
		with wx.TextEntryDialog(self, _("Name of the group:"), heading, value=value) as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return None
			name = dialog.GetValue().strip()
		if not name or name == HISTORY_LABEL:
			return None
		return name

	def onNew(self, evt):
		# Translators: Title of the window that asks for the name of a new group
		name = self._askName(_("New group"))
		if name is None:
			return
		name = self.library.addGroup(name)
		self.plugin.scheduleSave()
		self.refresh(select=name)
		self.list.SetFocus()

	def onRename(self, evt):
		old = self.selected()
		if old is None:
			return
		# Translators: Title of the window that asks for the new name of a group
		name = self._askName(_("Rename group"), old)
		if name is None or name == old:
			return
		self.library.renameGroup(old, name)
		self.changed[old] = self.library.findGroup(name)
		self.plugin.scheduleSave()
		self.refresh(select=self.library.findGroup(name))
		self.list.SetFocus()

	def onDelete(self, evt):
		group = self.selected()
		if group is None:
			return
		count = self.library.countIn(group)
		# Translators: Asked before a group is deleted
		message = _("Delete the group \"{group}\"? Its {count} items are moved to the history.").format(group=group, count=count)
		if not _confirm(self, message, _("Delete group")):
			return
		self.library.deleteGroup(group)
		self.changed[group] = None
		self.plugin.scheduleSave()
		self.refresh()
		self.list.SetFocus()


# ----------------------------------------------------------------------
# The library window
# ----------------------------------------------------------------------

class LibraryDialog(wx.Dialog):

	def __init__(self, parent, plugin, group=None):
		# Translators: Title of the main window of the add-on
		super().__init__(parent, title=_("Clip Library"), style=wx.DEFAULT_DIALOG_STYLE | wx.RESIZE_BORDER)
		self.plugin = plugin
		self.library = plugin.library
		self.shown = []
		self.views = []
		self._refreshTimer = None
		# Copied text arrived while the window was in the background: show it when the window comes back
		self._stale = False
		main = wx.BoxSizer(wx.VERTICAL)
		helper = guiHelper.BoxSizerHelper(self, orientation=wx.VERTICAL)

		# Translators: Label of the search field of the library window
		self.searchCtrl = helper.addLabeledControl(_("&Search:"), wx.TextCtrl, style=wx.TE_PROCESS_ENTER)
		# Translators: Label of the list that chooses which items are shown
		self.viewChoice = helper.addLabeledControl(_("S&how:"), wx.Choice, choices=[])
		# Translators: Label of the list of items
		self.list = helper.addLabeledControl(_("&Items:"), wx.ListBox, size=(600, 260), style=wx.LB_SINGLE)
		# Translators: Label of the field that shows the whole text of the selected item
		self.preview = helper.addLabeledControl(_("&Full text:"), wx.TextCtrl, style=wx.TE_MULTILINE | wx.TE_READONLY | wx.TE_RICH2, size=(600, 120))
		useIndicFont(self.preview)

		# All actions are in the context menu of the list (Applications key or Shift+F10) and have keys of their
		# own. The window has only the Close button
		self.closeButton = helper.addItem(wx.Button(self, wx.ID_CLOSE, label=_("Close")), flag=wx.ALIGN_RIGHT)
		self._lastDeleted = None

		main.Add(helper.sizer, border=guiHelper.BORDER_FOR_DIALOGS, flag=wx.ALL | wx.EXPAND, proportion=1)
		self.SetSizer(main)
		main.Fit(self)

		self.searchCtrl.Bind(wx.EVT_TEXT, self.onSearchText)
		self.searchCtrl.Bind(wx.EVT_TEXT_ENTER, self.onPaste)
		self.searchCtrl.Bind(wx.EVT_KEY_DOWN, self.onSearchKey)
		self.viewChoice.Bind(wx.EVT_CHOICE, lambda evt: self.refresh(announce=True))
		self.list.Bind(wx.EVT_LISTBOX, lambda evt: self.updatePreview())
		self.list.Bind(wx.EVT_LISTBOX_DCLICK, self.onPaste)
		self.list.Bind(wx.EVT_CONTEXT_MENU, self.onContextMenu)
		self.list.Bind(wx.EVT_CHAR, self.onListChar)
		self.closeButton.Bind(wx.EVT_BUTTON, lambda evt: self.Close())
		self.Bind(wx.EVT_CHAR_HOOK, self.onCharHook)
		self.Bind(wx.EVT_CLOSE, self.onClose)
		self.Bind(wx.EVT_ACTIVATE, self.onActivate)

		self.fillViews(select=group)
		self.refresh()
		self.CentreOnScreen()
		self.list.SetFocus()
		if not self.library.items:
			# An empty list says nothing by itself
			# Translators: Spoken when the library window opens and there is nothing in it yet
			wx.CallLater(500, ui.message, _("The library is empty. Copy some text, or press Control+N to type a new item."))

	def libraryChanged(self):
		"""Text was copied or saved from outside the window"""
		if self.IsActive():
			self.fillViews()
			self.refresh(keepId=self._selectedId())
		else:
			self._stale = True

	def onActivate(self, evt):
		if evt.GetActive() and self._stale:
			self._stale = False
			self.fillViews()
			self.refresh(keepId=self._selectedId())
		evt.Skip()

	def _selectedId(self):
		item = self._selection(quiet=True)
		return item["id"] if item is not None else None

	# ------------------------------------------------------------------
	# Showing the items
	# ------------------------------------------------------------------

	@property
	def currentGroup(self):
		index = self.viewChoice.GetSelection()
		return self.views[index] if 0 <= index < len(self.views) else None

	def fillViews(self, select=False):
		"""The list "Show": all items, the history, then every group, each with its number of items.
		select: the view to choose (None: all items, "": history, a group name); False keeps the current one"""
		if select is False:
			select = self.currentGroup
		self.views = [None, HISTORY] + list(self.library.groups)
		counts = self.library.counts()
		# Translators: An item of the list "Show". {count} is the number of items
		labels = [_("All items ({count})").format(count=len(self.library.items))]
		# Translators: An item of the list "Show". {count} is the number of items
		labels.append(_("History ({count})").format(count=counts.get(HISTORY, 0)))
		for group in self.library.groups:
			labels.append(f"{group} ({counts.get(group, 0)})")
		self.viewChoice.Set(labels)
		self.viewChoice.SetSelection(self.views.index(select) if select in self.views else 0)

	def refresh(self, keepId=None, index=None, announce=False):
		group = self.currentGroup
		search = self.searchCtrl.GetValue()
		self.shown = self.library.query(group, search)
		maxChars = max(10, int(conf()["displayChars"]))
		showGroup = group is None
		self.list.Set([itemLabel(item, maxChars, showGroup) for item in self.shown])
		if self.shown:
			position = 0
			if keepId is not None:
				for i, item in enumerate(self.shown):
					if item["id"] == keepId:
						position = i
						break
			elif index is not None:
				position = max(0, min(index, len(self.shown) - 1))
			self.list.SetSelection(position)
		self.updatePreview()
		if announce:
			if self.shown:
				# Translators: Spoken after searching or choosing what to show. {count} is the number of items
				ui.message(_("{count} items").format(count=len(self.shown)))
			else:
				# Translators: Spoken when nothing matches the search or the chosen group is empty
				ui.message(_("No items"))

	def updatePreview(self):
		item = self._selection(quiet=True)
		text = item["text"] if item is not None else ""
		if len(text) > PREVIEW_CHARS:
			# Translators: Added at the end of the Full text field when the item is too long to show all of it.
			# {count} is the number of characters not shown
			text = text[:PREVIEW_CHARS] + "\n\n" + _("... {count} more characters. Press Space in the list to hear the whole text.").format(count=len(text) - PREVIEW_CHARS)
		# ChangeValue: no text event, and the same text is not laid out again
		if self.preview.GetValue() != text:
			self.preview.ChangeValue(text)

	def onSearchText(self, evt):
		# Wait until the user stops typing, then show and announce the result
		if self._refreshTimer is not None:
			self._refreshTimer.Stop()
		self._refreshTimer = wx.CallLater(400, self._searchNow)

	def _searchNow(self):
		self._refreshTimer = None
		self.refresh(announce=True)

	def onSearchKey(self, evt):
		if evt.GetKeyCode() in (wx.WXK_DOWN, wx.WXK_UP) and not evt.HasAnyModifiers():
			if self._refreshTimer is not None:
				self._refreshTimer.Stop()
				self._searchNow()
			self.list.SetFocus()
		else:
			evt.Skip()

	def onListChar(self, evt):
		"""Typing letters in the list starts a search with them"""
		key = evt.GetUnicodeKey()
		# Control and Alt together are AltGr, which types letters on Indian and European keyboard layouts
		altGr = evt.ControlDown() and evt.AltDown()
		plainOrAltGr = altGr or (not evt.ControlDown() and not evt.AltDown())
		if key != wx.WXK_NONE and key >= 32 and plainOrAltGr and chr(key) != " ":
			self.searchCtrl.SetFocus()
			self.searchCtrl.AppendText(chr(key))
		else:
			evt.Skip()

	def _selection(self, quiet=False):
		index = self.list.GetSelection()
		if 0 <= index < len(self.shown):
			return self.shown[index]
		if not quiet:
			# Translators: Spoken when an item command is used but no item is selected
			ui.message(_("No item is selected."))
		return None

	# ------------------------------------------------------------------
	# Keys and menus
	# ------------------------------------------------------------------

	def onCharHook(self, evt):
		key = evt.GetKeyCode()
		control = evt.ControlDown() and not evt.AltDown()
		focus = self.FindFocus()
		inList = focus is self.list
		shift = evt.ShiftDown()
		plain = not evt.HasAnyModifiers()
		if key == wx.WXK_ESCAPE:
			self.Close()
		elif control and key == ord("F"):
			self.searchCtrl.SetFocus()
			self.searchCtrl.SelectAll()
		elif control and key == ord("N") and not shift:
			self.onNew(None)
		elif control and key == ord("G") and not shift:
			self.onGroups(None)
		elif control and key == ord("Z") and not shift and not isinstance(focus, wx.TextCtrl):
			self.onUndoDelete(None)
		elif inList and key in (wx.WXK_RETURN, wx.WXK_NUMPAD_ENTER) and plain:
			self.onPaste(None)
		elif inList and key == wx.WXK_SPACE and plain:
			self.onReadText(None)
		elif inList and key == wx.WXK_DELETE and plain:
			self.onDelete(None)
		elif inList and key == wx.WXK_DELETE and shift and not evt.ControlDown() and not evt.AltDown():
			self.onDeleteShown(None)
		elif inList and key == wx.WXK_F2 and plain:
			self.onEdit(None)
		elif inList and control and key == ord("C"):
			if shift:
				self.onAppendToClipboard(None)
			else:
				self.onCopy(None)
		elif inList and control and key == ord("S") and not shift:
			self.onSaveToGroup(None)
		elif inList and control and key == ord("I") and not shift:
			self.onDetails(None)
		else:
			evt.Skip()

	def _addItem(self, menu, label, handler, enabled=True):
		menuItem = menu.Append(wx.ID_ANY, label)
		menuItem.Enable(enabled)
		self.Bind(wx.EVT_MENU, handler, menuItem)
		return menuItem

	def onContextMenu(self, evt):
		"""Every action of the window, for the selected item and for the whole library"""
		menu = wx.Menu()
		item = self._selection(quiet=True)
		if item is not None:
			# Translators: An item of the context menu of the list
			self._addItem(menu, _("&Paste\tEnter"), self.onPaste)
			pasteAs = wx.Menu()
			for key, label in transform.CHOICES:
				self._addItem(pasteAs, label, lambda evt, key=key: self.onPaste(evt, key))
			# Translators: A submenu of the context menu: paste the item changed in some way
			menu.AppendSubMenu(pasteAs, _("Paste &as"))
			# Translators: An item of the context menu of the list
			self._addItem(menu, _("&Copy\tCtrl+C"), self.onCopy)
			# Translators: An item of the context menu: add the item's text to the end of the clipboard
			self._addItem(menu, _("Add to the clip&board\tCtrl+Shift+C"), self.onAppendToClipboard)
			# Translators: An item of the context menu: speak the whole text of the item
			self._addItem(menu, _("&Read the full text\tSpace"), self.onReadText)
			# Translators: An item of the context menu: speak when and where the item was copied
			self._addItem(menu, _("Deta&ils\tCtrl+I"), self.onDetails)
			menu.AppendSeparator()
			# Translators: An item of the context menu of the list
			self._addItem(menu, _("Save to &group...\tCtrl+S"), self.onSaveToGroup)
			# Translators: An item of the context menu of the list
			self._addItem(menu, _("&Edit...\tF2"), self.onEdit)
			# Translators: An item of the context menu of the list
			self._addItem(menu, _("&Delete\tDelete"), self.onDelete)
		if self.shown:
			# Translators: An item of the context menu: delete every item that the list shows
			self._addItem(menu, _("Delete all &shown items...\tShift+Delete"), self.onDeleteShown)
		# Translators: An item of the context menu: bring back the item deleted last
		self._addItem(menu, _("&Undo delete\tCtrl+Z"), self.onUndoDelete, enabled=self._lastDeleted is not None)
		menu.AppendSeparator()
		# Translators: An item of the context menu of the list
		self._addItem(menu, _("&New item...\tCtrl+N"), self.onNew)
		# Translators: An item of the context menu of the list
		self._addItem(menu, _("&Manage groups...\tCtrl+G"), self.onGroups)

		library = wx.Menu()
		# Translators: An item of the Library submenu
		self._addItem(library, _("&Import from a file..."), self.onImport)
		if os.path.isfile(self.plugin.clipManagerFile):
			# Translators: An item of the Library submenu
			self._addItem(library, _("Import the history of &Clip Manager"), self.onImportClipManager)
		# Translators: An item of the Library submenu
		self._addItem(library, _("&Export to a file..."), self.onExport)
		# Translators: An item of the Library submenu
		self._addItem(library, _("C&lear the history..."), self.onClearHistory)
		library.AppendSeparator()
		if self.plugin.paused:
			# Translators: An item of the Library submenu
			label = _("&Resume recording copied text")
		else:
			# Translators: An item of the Library submenu
			label = _("&Pause recording copied text")
		self._addItem(library, label, self.onTogglePause)
		# Translators: An item of the Library submenu
		self._addItem(library, _("&Settings..."), self.onSettings)
		# Translators: A submenu of the context menu with the actions for the whole library
		menu.AppendSubMenu(library, _("&Library"))
		self.list.PopupMenu(menu)
		menu.Destroy()

	# ------------------------------------------------------------------
	# Actions
	# ------------------------------------------------------------------

	def onPaste(self, evt, how=None):
		if self._refreshTimer is not None:
			# Enter was pressed right after typing in the search field: search first
			self._refreshTimer.Stop()
			self._refreshTimer = None
			self.refresh()
		item = self._selection()
		if item is not None:
			self.plugin.pasteItem(item, self, how=how)

	def onCopy(self, evt):
		item = self._selection()
		if item is not None and self.plugin.copyItem(item):
			# Translators: Spoken after an item was put on the clipboard
			ui.message(_("Copied to the clipboard"))

	def onAppendToClipboard(self, evt):
		item = self._selection()
		if item is not None and self.plugin.appendToClipboard(item["text"]):
			# Translators: Spoken after the item's text was added to the end of the clipboard
			ui.message(_("Added to the clipboard"))

	def onReadText(self, evt):
		item = self._selection()
		if item is not None:
			ui.message(item["text"])

	def onDetails(self, evt):
		item = self._selection()
		if item is not None:
			ui.message(itemDetails(item))

	def onUndoDelete(self, evt):
		if self._lastDeleted is None:
			# Translators: Spoken when there is nothing to undo
			ui.message(_("Nothing to undo"))
			return
		deleted = self._lastDeleted
		self._lastDeleted = None
		# In the order of their old places, so that each comes back where it was
		for item, position in sorted(deleted, key=lambda pair: pair[1]):
			self.library.restore(item, position)
		if len(deleted) == 1:
			# Translators: Spoken after a deleted item was brought back
			ui.message(_("Item restored"))
		else:
			# Translators: Spoken after several deleted items were brought back
			ui.message(_("{count} items restored").format(count=len(deleted)))
		self._afterChange(keepId=deleted[0][0]["id"])

	def _afterChange(self, keepId=None, index=None):
		self.plugin.scheduleSave()
		self.fillViews()
		self.refresh(keepId=keepId, index=index)
		self.list.SetFocus()

	def onNew(self, evt):
		group = self.currentGroup or HISTORY
		# Translators: Title of the window for a new item
		with ItemDialog(self, self.library, _("New item"), group=group, focus="text") as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return
			title, group, text = dialog.result
		item = self.library.add(text, group=group, title=title)
		self._afterChange(keepId=item["id"])

	def onEdit(self, evt):
		item = self._selection()
		if item is None:
			return
		# Translators: Title of the window to change an item
		with ItemDialog(self, self.library, _("Edit item"), text=item["text"], title=item["title"], group=item["group"], focus="text") as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return
			title, group, text = dialog.result
		self.library.update(item, text=text, title=title, group=group)
		self._afterChange(keepId=item["id"])

	def onSaveToGroup(self, evt):
		item = self._selection()
		if item is None:
			return
		group = item["group"] or self.plugin.lastGroup or (self.library.groups[0] if self.library.groups else "")
		if not group:
			# Translators: The group offered when the user saves an item and has no group yet
			group = _("Saved")
		# Translators: Title of the window that saves an item in a group
		with ItemDialog(self, self.library, _("Save to group"), text=item["text"], title=item["title"], group=group, focus="group") as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return
			title, group, text = dialog.result
		self.library.update(item, text=text, title=title, group=group)
		if item["group"]:
			self.plugin.lastGroup = item["group"]
			# Translators: Spoken after an item was saved in a group
			ui.message(_("Saved in {group}").format(group=item["group"]))
		self._afterChange(keepId=item["id"])

	def onDelete(self, evt):
		item = self._selection()
		if item is None:
			return
		if conf()["confirmDelete"]:
			# Translators: Asked before an item is deleted. {item} is the start of its text
			message = _("Delete this item?\n\n{item}").format(item=itemLabel(item, 200, True))
			# Translators: Title of the question before an item is deleted
			if not _confirm(self, message, _("Delete item")):
				return
		index = self.list.GetSelection()
		self._lastDeleted = self._positions([item])
		self.library.delete([item])
		# Translators: Spoken after an item was deleted
		ui.message(_("Deleted. Control+Z brings it back."))
		self._afterChange(index=index)

	def _positions(self, items):
		"""(item, its place in the library) for each item, so that undo can put them back"""
		place = {id(item): index for index, item in enumerate(self.library.items)}
		return [(item, place[id(item)]) for item in items if id(item) in place]

	def onDeleteShown(self, evt):
		items = list(self.shown)
		if not items:
			ui.message(_("No items"))
			return
		# Translators: Asked before every item that the list shows is deleted. {count} is their number
		message = _("Delete all {count} items that the list shows? Control+Z brings them back.").format(count=len(items))
		# Translators: Title of the question before the shown items are deleted
		if not _confirm(self, message, _("Delete items")):
			return
		self._lastDeleted = self._positions(items)
		self.library.delete(items)
		# Translators: Spoken after several items were deleted
		ui.message(_("{count} items deleted. Control+Z brings them back.").format(count=len(items)))
		self._afterChange()

	def onGroups(self, evt):
		current = self.currentGroup
		with GroupsDialog(self, self.plugin) as dialog:
			dialog.ShowModal()
			chosen = dialog.chosen
			changed = dialog.changed
		if not chosen and current in changed:
			# The group that was shown was renamed (keep showing it) or deleted (show everything)
			chosen = changed[current]
		self.fillViews(select=chosen if chosen else False)
		self.refresh(announce=bool(chosen))
		self.list.SetFocus()

	def onClearHistory(self, evt):
		count = self.library.countIn(HISTORY)
		if not count:
			ui.message(_("The history is empty."))
			return
		# Translators: Asked before the history is cleared
		message = _("Delete all {count} items of the history? Items saved in groups are kept.").format(count=count)
		if not _confirm(self, message, _("Clear the history")):
			return
		self.library.clearHistory()
		self._afterChange()

	def onTogglePause(self, evt):
		self.plugin.togglePause()

	def onSettings(self, evt):
		self.plugin.openSettings()

	def onExport(self, evt):
		# Translators: Title of the window to choose the file for the export
		with wx.FileDialog(self, _("Export the library"), defaultFile="clipLibrary.json", wildcard=_("JSON files (*.json)|*.json"), style=wx.FD_SAVE | wx.FD_OVERWRITE_PROMPT) as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return
			path = dialog.GetPath()
		if not path.lower().endswith(".json"):
			path += ".json"
		try:
			self.library.exportTo(path)
		except Exception as e:
			log.error("Clip Library: export failed", exc_info=True)
			gui.messageBox(_("The library could not be exported.\n\n{error}").format(error=e), _("Clip Library"), wx.OK | wx.ICON_ERROR, self)
			return
		# Translators: Shown after the export. {count} is the number of items
		gui.messageBox(_("{count} items were exported to\n{path}").format(count=len(self.library.items), path=path), _("Clip Library"), wx.OK | wx.ICON_INFORMATION, self)

	def onImport(self, evt):
		# Translators: Title of the window to choose the file to import
		with wx.FileDialog(self, _("Import into the library"), wildcard=_("JSON files (*.json)|*.json"), style=wx.FD_OPEN | wx.FD_FILE_MUST_EXIST) as dialog:
			if dialog.ShowModal() != wx.ID_OK:
				return
			path = dialog.GetPath()
		self._import(path)

	def onImportClipManager(self, evt):
		self._import(self.plugin.clipManagerFile)

	def _import(self, path):
		try:
			added = self.library.importFrom(path, PINNED_GROUP)
		except Exception as e:
			log.error("Clip Library: import failed", exc_info=True)
			# Translators: Shown when a file cannot be imported
			gui.messageBox(_("This file could not be imported. It must be a Clip Library export or a Clip Manager history.\n\n{error}").format(error=e), _("Clip Library"), wx.OK | wx.ICON_ERROR, self)
			return
		self._afterChange()
		# Translators: Shown after an import. {count} is the number of new items
		gui.messageBox(_("{count} new items were added. Text that was already in the library was skipped.").format(count=added), _("Clip Library"), wx.OK | wx.ICON_INFORMATION, self)

	def onClose(self, evt):
		if self._refreshTimer is not None:
			self._refreshTimer.Stop()
		self.plugin.dialogClosed(self)
		self.Destroy()


# ----------------------------------------------------------------------
# Settings panel (NVDA menu, Preferences, Settings, Clip Library)
# ----------------------------------------------------------------------

class ClipLibrarySettingsPanel(SettingsPanel):
	# Translators: Title of the settings panel
	title = _("Clip Library")

	def makeSettings(self, settingsSizer):
		helper = guiHelper.BoxSizerHelper(self, sizer=settingsSizer)
		section = conf()
		# Translators: A setting of Clip Library
		self.recordCheck = helper.addItem(wx.CheckBox(self, label=_("&Record copied text in the history")))
		self.recordCheck.SetValue(section["recordHistory"])
		# Translators: A setting of Clip Library
		self.ignoreCtrl = helper.addLabeledControl(_("Do not record text copied in these &programs (names separated by commas):"), wx.TextCtrl, value=section["ignoredApps"])
		# Translators: A setting of Clip Library
		self.sizeCtrl = helper.addLabeledControl(_("Number of items to keep in the &history:"), nvdaControls.SelectOnFocusSpinCtrl, min=10, max=10000, initial=section["historySize"])
		# Translators: A setting of Clip Library
		self.keepCheck = helper.addItem(wx.CheckBox(self, label=_("&Keep the history when NVDA restarts")))
		self.keepCheck.SetValue(section["keepHistory"])
		# Translators: A setting of Clip Library
		self.restoreCheck = helper.addItem(wx.CheckBox(self, label=_("After pasting, put back the text that was on the clip&board before")))
		self.restoreCheck.SetValue(section["restoreClipboard"])
		# Translators: A setting of Clip Library
		self.confirmCheck = helper.addItem(wx.CheckBox(self, label=_("Ask before &deleting an item")))
		self.confirmCheck.SetValue(section["confirmDelete"])
		# Translators: A setting of Clip Library
		self.charsCtrl = helper.addLabeledControl(_("Characters of each item shown in the &list:"), nvdaControls.SelectOnFocusSpinCtrl, min=20, max=2000, initial=section["displayChars"])

	def onSave(self):
		section = conf()
		section["recordHistory"] = self.recordCheck.GetValue()
		section["historySize"] = self.sizeCtrl.GetValue()
		section["keepHistory"] = self.keepCheck.GetValue()
		section["restoreClipboard"] = self.restoreCheck.GetValue()
		section["confirmDelete"] = self.confirmCheck.GetValue()
		section["displayChars"] = self.charsCtrl.GetValue()
		section["ignoredApps"] = ",".join(part.strip().lower() for part in self.ignoreCtrl.GetValue().split(",") if part.strip())
		try:
			from . import instance
			if instance is not None:
				instance.settingsChanged()
		except Exception:
			log.debugWarning("Clip Library: unable to apply the settings", exc_info=True)
