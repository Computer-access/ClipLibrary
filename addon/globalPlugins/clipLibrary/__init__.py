# Clip Library add-on for NVDA
# Copyright (C) 2026 Dr. Narayan B Raikar
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.
# The idea of a clipboard history window comes from the Clip Manager add-on by Abdalrahmen Maher (Diamond Star).

"""Clip Library: keeps the text you copy, lets you save it in groups, find it by typing, and paste it where you
were working.

How the pieces fit:
	* The clipboard is watched with GetClipboardSequenceNumber on a timer. This needs no hidden window and no
	  callback that could crash NVDA. Text that Clip Library puts on the clipboard itself is not recorded again.
	  The text is read in a thread of its own, because some programs make it only when it is asked for, and that
	  can take seconds. The library file is written in a thread too. NVDA never waits for either.
	* Text from password managers is never recorded: they mark it with the standard clipboard formats that ask
	  clipboard tools to ignore it, and the programs in the "do not record" list are skipped too.
	* Pasting: the window that was in front when the library was opened is remembered. After the library closes,
	  that window is brought back, and only when it is in front is Control+V sent.
"""

import os
import threading

import wx
import api
import ui
import gui
import config
import winUser
import globalVars
import addonHandler
import globalPluginHandler
from keyboardHandler import KeyboardInputGesture
from scriptHandler import script
from logHandler import log
from gui.settingsDialogs import NVDASettingsDialog

addonHandler.initTranslation()

from .store import Library  # noqa: E402
from . import dialogs, transform, windows  # noqa: E402

config.conf.spec[dialogs.CONFIG_SECTION] = {
	"recordHistory": "boolean(default=True)",
	"historySize": "integer(default=300, min=10, max=10000)",
	"keepHistory": "boolean(default=True)",
	"restoreClipboard": "boolean(default=False)",
	"confirmDelete": "boolean(default=False)",
	"displayChars": "integer(default=150, min=20, max=2000)",
	"ignoredApps": "string(default='keepass,keepassxc,1password,bitwarden,lastpass,dashlane,enpass,roboform')",
}

POLL_INTERVAL = 400  # milliseconds
SAVE_DELAY = 3000  # milliseconds
RESTORE_DELAY = 1500  # milliseconds
CURSOR_DELAY = 250  # milliseconds after Control+V before the cursor is moved back to {cursor}
MAX_CURSOR_STEPS = 2000
# Longer text is not recorded in the history (it can still be saved by hand)
MAX_HISTORY_TEXT = 200000
# How often an unreadable clipboard is tried again before it is skipped
MAX_READ_ATTEMPTS = 5
# How long a paste waits for the user to let go of Shift, Control, Alt and Windows (polls of 60 ms)
MAX_PASTE_ATTEMPTS = 50
# Clipboard formats with which programs ask clipboard tools not to record their text
PRIVATE_FORMATS = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")

# Translators: The category of the Clip Library commands in NVDA's Input gestures window
CATEGORY = _("Clip Library")

# The running plugin, for the settings panel
instance = None


def _clipboardSequence():
	return windows.clipboardSequence()


class _Timer(wx.Timer):
	"""A timer without an owner window: wx calls Notify"""

	def __init__(self, callback):
		super().__init__()
		self._callback = callback

	def Notify(self):
		self._callback()


class GlobalPlugin(globalPluginHandler.GlobalPlugin):

	def __init__(self, *args, **kwargs):
		super().__init__(*args, **kwargs)
		global instance
		self.library = None
		self.dialog = None
		self.paused = False
		self.lastGroup = ""
		self._targetWindow = None
		self._timer = None
		self._saveTimer = None
		self._menuItem = None
		self._readAttempts = 0
		self._reading = False
		self._readFrom = None
		self._lastSetText = None
		self._saveErrorTold = False
		# The window that saves the clipboard text, while it is open
		self._saveDialog = None
		# Saving in a thread: the newest copy of the library waits here for it
		self._saveLock = threading.Lock()
		self._pendingSave = None
		self._saveThread = None
		if getattr(globalVars.appArgs, "secure", False):
			# Never on the sign-in and other secure screens
			return
		configPath = globalVars.appArgs.configPath
		self.clipManagerFile = os.path.join(configPath, "clipManager", "history.json")
		self.library = Library(os.path.join(configPath, "clipLibrary", "library.json"))
		self.library.load()
		if self.library.loadError:
			# Translators: Spoken when the library file was damaged and could not be read
			wx.CallLater(8000, ui.message, _("Clip Library: the library file was damaged. A copy was kept as library.json.damaged."))
		self._privateFormats = [f for f in (windows.registerClipboardFormat(name) for name in PRIVATE_FORMATS) if f]
		self._lastSequence = _clipboardSequence()
		self._timer = _Timer(self._onTimer)
		self._timer.Start(POLL_INTERVAL)
		NVDASettingsDialog.categoryClasses.append(dialogs.ClipLibrarySettingsPanel)
		try:
			toolsMenu = gui.mainFrame.sysTrayIcon.toolsMenu
			# Translators: An item of NVDA's Tools menu, and its help text
			self._menuItem = toolsMenu.Append(wx.ID_ANY, _("Clip &Library..."), _("Find, organize and paste the text you copied"))
			gui.mainFrame.sysTrayIcon.Bind(wx.EVT_MENU, self._onMenu, self._menuItem)
		except Exception:
			log.debugWarning("Clip Library: unable to add the Tools menu item", exc_info=True)
		instance = self

	def terminate(self):
		global instance
		instance = None
		if self._timer is not None:
			self._timer.Stop()
			self._timer = None
		if self._saveTimer is not None:
			self._saveTimer.Stop()
			self._saveTimer = None
		if self._saveDialog is not None:
			# Ends its ShowModal; _saveText then destroys it
			try:
				self._saveDialog.EndModal(wx.ID_CANCEL)
			except Exception:
				pass
		if self.dialog is not None:
			try:
				self.dialog.Destroy()
			except Exception:
				pass
		self.dialog = None
		if self.library is not None:
			self._saveBeforeExit()
		try:
			NVDASettingsDialog.categoryClasses.remove(dialogs.ClipLibrarySettingsPanel)
		except ValueError:
			pass
		if self._menuItem is not None:
			try:
				gui.mainFrame.sysTrayIcon.Unbind(wx.EVT_MENU, source=self._menuItem)
				gui.mainFrame.sysTrayIcon.toolsMenu.Remove(self._menuItem)
			except Exception:
				log.debugWarning("Clip Library: unable to remove the Tools menu item", exc_info=True)
			self._menuItem = None
		super().terminate()

	# ------------------------------------------------------------------
	# Watching the clipboard
	# ------------------------------------------------------------------

	def _onTimer(self):
		try:
			self._checkClipboard()
		except Exception:
			log.error("Clip Library: error while reading the clipboard", exc_info=True)

	def _checkClipboard(self):
		if self._reading:
			return
		sequence = _clipboardSequence()
		if sequence == self._lastSequence:
			return
		section = config.conf[dialogs.CONFIG_SECTION]
		if self.paused or not section["recordHistory"] or any(windows.isClipboardFormatAvailable(f) for f in self._privateFormats):
			self._lastSequence = sequence
			return
		app = self._foregroundApp()
		ignored = {name.strip().lower() for name in section["ignoredApps"].split(",") if name.strip()}
		if app and app.lower() in ignored:
			self._lastSequence = sequence
			return
		self._reading = True
		# Where the watch stood when the reading began
		self._readFrom = self._lastSequence
		threading.Thread(target=self._readClipboard, args=(sequence, app), name="clipLibrary.read", daemon=True).start()

	def _readClipboard(self, sequence, app):
		"""In a thread: reads the text, then hands it to NVDA's main thread"""
		try:
			result = windows.readClipboardText(MAX_HISTORY_TEXT)
		except Exception:
			log.error("Clip Library: error while reading the clipboard", exc_info=True)
			result = windows.NO_TEXT
		wx.CallAfter(self._onClipboardRead, sequence, app, result)

	def _onClipboardRead(self, sequence, app, result):
		self._reading = False
		if self.library is None or instance is not self:
			# NVDA is stopping, or the add-ons were reloaded
			return
		if result == windows.BUSY:
			# Another program has the clipboard open. Try again at the next tick, a few times
			self._readAttempts += 1
			if self._readAttempts >= MAX_READ_ATTEMPTS:
				self._readAttempts = 0
				self._skipTo(sequence)
			return
		self._readAttempts = 0
		wroteMeanwhile = self._lastSequence != self._readFrom
		self._skipTo(sequence)
		if wroteMeanwhile and result == self._lastSetText:
			# The reading came after Clip Library put its own text on the clipboard
			return
		if result in (windows.NO_TEXT, windows.TOO_LONG) or not result.strip() or self.paused:
			return
		section = config.conf[dialogs.CONFIG_SECTION]
		if not section["recordHistory"]:
			return
		self.library.recordCopy(result, app=app, historySize=section["historySize"])
		self.scheduleSave()
		if self.dialog is not None:
			self.dialog.libraryChanged()

	def _skipTo(self, sequence):
		"""Marks the clipboard as read up to this change. If Clip Library put text on the clipboard itself while
		the reading went on, the watch already stands after that, and must not go back to record that text"""
		if self._lastSequence == self._readFrom:
			self._lastSequence = sequence

	@staticmethod
	def _foregroundApp():
		try:
			return api.getForegroundObject().appModule.appName or ""
		except Exception:
			return ""

	def _setClipboard(self, text):
		"""Puts text on the clipboard without recording it again"""
		try:
			done = api.copyToClip(text, notify=False)
		except Exception:
			log.error("Clip Library: unable to write to the clipboard", exc_info=True)
			done = False
		self._lastSequence = _clipboardSequence()
		self._lastSetText = text
		return done

	# ------------------------------------------------------------------
	# Saving
	# ------------------------------------------------------------------

	def scheduleSave(self):
		if self._saveTimer is not None and self._saveTimer.IsRunning():
			self._saveTimer.Restart(SAVE_DELAY)
		else:
			self._saveTimer = wx.CallLater(SAVE_DELAY, self.saveNow)

	def saveNow(self):
		"""Writes the library in a thread, so that a big library never makes NVDA wait"""
		if self.library is None:
			return
		data = self.library.snapshot(keepHistory=config.conf[dialogs.CONFIG_SECTION]["keepHistory"])
		with self._saveLock:
			self._pendingSave = data
			if self._saveThread is None:
				self._saveThread = threading.Thread(target=self._saveWorker, name="clipLibrary.save", daemon=True)
				self._saveThread.start()

	def _saveWorker(self):
		while True:
			with self._saveLock:
				data, self._pendingSave = self._pendingSave, None
				if data is None:
					self._saveThread = None
					return
			try:
				self.library.write(data)
				wx.CallAfter(self._saveDone, None)
			except Exception as e:
				log.error("Clip Library: unable to save the library", exc_info=True)
				wx.CallAfter(self._saveDone, e)

	def _saveDone(self, error):
		if error is None:
			self._saveErrorTold = False
		elif not self._saveErrorTold:
			self._saveErrorTold = True
			# Translators: Spoken when the library cannot be written to the disk
			ui.message(_("Clip Library: the library could not be saved. See the NVDA log."))

	def _saveBeforeExit(self):
		"""When NVDA stops: waits for a save that is under way, then writes the newest library at once"""
		with self._saveLock:
			self._pendingSave = None
			thread = self._saveThread
		if thread is not None:
			thread.join(10)
		try:
			self.library.save(keepHistory=config.conf[dialogs.CONFIG_SECTION]["keepHistory"])
		except Exception:
			log.error("Clip Library: unable to save the library", exc_info=True)

	def settingsChanged(self):
		if self.library is None:
			return
		self.library.trimHistory(config.conf[dialogs.CONFIG_SECTION]["historySize"])
		self.scheduleSave()
		if self.dialog is not None:
			self.dialog.fillViews()
			self.dialog.refresh()

	# ------------------------------------------------------------------
	# The window
	# ------------------------------------------------------------------

	def _onMenu(self, evt):
		# The window behind the NVDA menu is not known here: paste goes to the window in front after closing
		self._targetWindow = None
		wx.CallAfter(self.showLibrary)

	def showLibrary(self):
		if self.library is None:
			return
		if self._bringBack(self._saveDialog):
			return
		if self._bringBack(self.dialog):
			return
		self.dialog = None
		gui.mainFrame.prePopup()
		try:
			self.dialog = dialogs.LibraryDialog(gui.mainFrame, self)
			windows.showInTaskbar(self.dialog.GetHandle())
			self.dialog.Show()
			self.dialog.Raise()
		finally:
			gui.mainFrame.postPopup()

	@staticmethod
	def _bringBack(window):
		"""Brings an open window of Clip Library back in front after the user worked in another program. If it
		waits for a window that it opened (a question, Edit item, Save to group), that window comes in front, so
		the user is never left in a window that does not respond. Returns False if the window is not open"""
		if window is None:
			return False
		try:
			window.Show()
			window.Raise()
			windows.bringToFront(window.GetHandle())
			return True
		except RuntimeError:
			# The window was destroyed
			return False
		except Exception:
			log.debugWarning("Clip Library: unable to bring the window back", exc_info=True)
			return True

	def dialogClosed(self, dialog):
		if self.dialog is dialog:
			self.dialog = None

	def openSettings(self):
		wx.CallAfter(gui.mainFrame.popupSettingsDialog, NVDASettingsDialog, dialogs.ClipLibrarySettingsPanel)

	def togglePause(self):
		self.paused = not self.paused
		if self.paused:
			# Translators: Spoken when recording of copied text is paused
			ui.message(_("Recording of copied text paused. It starts again when NVDA restarts."))
		else:
			self._lastSequence = _clipboardSequence()
			# Translators: Spoken when recording of copied text is resumed
			ui.message(_("Recording of copied text resumed"))

	# ------------------------------------------------------------------
	# Copying and pasting
	# ------------------------------------------------------------------

	def copyItem(self, item):
		if not self._setClipboard(item["text"]):
			# Translators: Spoken when the clipboard cannot be used
			ui.message(_("The clipboard could not be used. Please try again."))
			return False
		self.library.markUsed(item)
		self.scheduleSave()
		return True

	def appendToClipboard(self, text):
		"""Adds text to the end of the text on the clipboard, on a new line"""
		try:
			current = api.getClipData()
		except Exception:
			current = ""
		combined = f"{current.rstrip()}\n{text}" if current and current.strip() else text
		if not self._setClipboard(combined):
			# Translators: Spoken when the clipboard cannot be used
			ui.message(_("The clipboard could not be used. Please try again."))
			return False
		# The combined text is a new item of the history
		section = config.conf[dialogs.CONFIG_SECTION]
		if section["recordHistory"] and not self.paused and len(combined) <= MAX_HISTORY_TEXT:
			self.library.recordCopy(combined, app=self._foregroundApp(), historySize=section["historySize"])
			self.scheduleSave()
		return True

	def pasteItem(self, item, dialog=None, how=None):
		"""Pastes the item where the user was working. how: a key of transform.CHOICES, or None"""
		section = config.conf[dialogs.CONFIG_SECTION]
		previous = None
		if section["restoreClipboard"]:
			try:
				previous = api.getClipData()
			except Exception:
				previous = None
		text, cursorBack = item["text"], None
		if item["group"]:
			text, cursorBack = transform.expandPlaceholders(text)
		if how:
			text = transform.apply(text, how)
			cursorBack = None
		target = self._targetWindow
		if dialog is not None:
			dialog.Close()
		if not self._setClipboard(text):
			# Translators: Spoken when the clipboard cannot be used
			ui.message(_("The clipboard could not be used. Please try again."))
			return
		self.library.markUsed(item)
		self.scheduleSave()
		wx.CallLater(80, self._pasteWhenReady, target, previous, 0, cursorBack)

	@staticmethod
	def _isNvdaWindow(hwnd):
		try:
			return winUser.getWindowThreadProcessID(hwnd)[0] == os.getpid()
		except Exception:
			return False

	def _pasteWhenReady(self, target, previous, attempt, cursorBack=None):
		"""Sends Control+V once the window to paste into is in front again, and the user has let go of Shift,
		Control, Alt and Windows (otherwise the program would get, for example, Control+Alt+V)"""
		foreground = winUser.getForegroundWindow()
		if target:
			if not winUser.isWindow(target):
				# Translators: Spoken when the window to paste into does not exist any more
				ui.message(_("The window to paste into was closed. The text is on the clipboard."))
				return
			ready = foreground == target
			if not ready and attempt in (0, 5):
				try:
					winUser.setForegroundWindow(target)
				except Exception:
					log.debugWarning("Clip Library: unable to bring the window back", exc_info=True)
		else:
			ready = bool(foreground) and not self._isNvdaWindow(foreground)
		windowReady = ready
		try:
			ready = ready and not windows.modifiersDown()
		except Exception:
			pass
		if not ready and attempt < (15 if not windowReady else MAX_PASTE_ATTEMPTS):
			wx.CallLater(60, self._pasteWhenReady, target, previous, attempt + 1, cursorBack)
			return
		if not ready:
			# Translators: Spoken when the text could not be pasted
			ui.message(_("Could not return to the window to paste into. The text is on the clipboard: press Control+V."))
			return
		KeyboardInputGesture.fromName("control+v").send()
		if cursorBack:
			# The item had {cursor}: move back to that place once the program has pasted
			wx.CallLater(CURSOR_DELAY, self._moveCursorBack, min(cursorBack, MAX_CURSOR_STEPS))
		if previous:
			wx.CallLater(RESTORE_DELAY, self._setClipboard, previous)

	@staticmethod
	def _moveCursorBack(steps):
		"""Moves the cursor with Left arrow, without reading every character it passes"""
		import speech
		left = KeyboardInputGesture.fromName("leftArrow")
		try:
			oldMode = speech.getState().speechMode
			speech.setSpeechMode(speech.SpeechMode.off)
		except Exception:
			oldMode = None
		try:
			for _step in range(steps):
				left.send()
		finally:
			if oldMode is not None:
				# The program reports the cursor moves a little later: keep speech off until then
				wx.CallLater(400, speech.setSpeechMode, oldMode)

	def _rememberTarget(self):
		window = winUser.getForegroundWindow()
		self._targetWindow = None if (not window or self._isNvdaWindow(window)) else window

	# ------------------------------------------------------------------
	# Commands
	# ------------------------------------------------------------------

	def _available(self):
		if self.library is None:
			# Translators: Spoken when a command is used on a secure screen
			ui.message(_("Clip Library is not available on this screen."))
			return False
		return True

	@script(
		# Translators: Description of a command in the Input gestures window
		description=_("Opens Clip Library: find, organize and paste the text you copied"),
		category=CATEGORY,
		gesture="kb:NVDA+alt+v",
	)
	def script_openLibrary(self, gesture):
		if not self._available():
			return
		foreground = winUser.getForegroundWindow()
		if self.dialog is None or (foreground and not self._isNvdaWindow(foreground)):
			# Paste goes to the program the command was pressed in, also when the library was left open in
			# another program
			self._rememberTarget()
		wx.CallAfter(self.showLibrary)

	@script(
		# Translators: Description of a command in the Input gestures window
		description=_("Saves the text on the clipboard in a group of Clip Library"),
		category=CATEGORY,
	)
	def script_saveClipboard(self, gesture):
		if not self._available():
			return
		try:
			text = api.getClipData()
		except Exception:
			text = ""
		if not text or not text.strip():
			# Translators: Spoken when there is no text on the clipboard
			ui.message(_("There is no text on the clipboard."))
			return
		wx.CallAfter(self._saveText, text)

	def _saveText(self, text):
		if self._bringBack(self._saveDialog):
			# The window is already open: bring it back instead of opening a second one
			return
		if self.dialog is not None and not self.dialog.IsEnabled():
			# The library waits for a window of its own: finish that first
			self._bringBack(self.dialog)
			return
		existing = self.library.findText(text)
		group = (existing["group"] if existing is not None else "") or self.lastGroup or (self.library.groups[0] if self.library.groups else _("Saved"))
		title = existing["title"] if existing is not None else ""
		gui.mainFrame.prePopup()
		try:
			# Translators: Title of the window that saves the clipboard text in a group
			dialog = dialogs.ItemDialog(gui.mainFrame, self.library, _("Save to group"), text=text, title=title, group=group, focus="group")
			windows.showInTaskbar(dialog.GetHandle())
			self._saveDialog = dialog
			try:
				result = dialog.result if dialog.ShowModal() == wx.ID_OK else None
			finally:
				self._saveDialog = None
				dialog.Destroy()
		finally:
			gui.mainFrame.postPopup()
		if result is None or self.library is None:
			return
		title, group, text = result
		if existing is not None and existing["text"] == text:
			self.library.update(existing, title=title, group=group)
			item = existing
		else:
			item = self.library.add(text, group=group, title=title)
		self.scheduleSave()
		if item["group"]:
			self.lastGroup = item["group"]
			# Translators: Spoken after the clipboard text was saved in a group
			ui.message(_("Saved in {group}").format(group=item["group"]))
		if self.dialog is not None:
			self.dialog.libraryChanged()

	@script(
		# Translators: Description of a command in the Input gestures window
		description=_("Adds the selected text to the end of the clipboard, so that several pieces can be collected and pasted together"),
		category=CATEGORY,
		gesture="kb:NVDA+alt+c",
	)
	def script_appendSelection(self, gesture):
		if not self._available():
			return
		text = self._selectedText()
		if not text:
			# Translators: Spoken when the add to clipboard command finds no selected text
			ui.message(_("No text is selected."))
			return
		if self.appendToClipboard(text):
			# Translators: Spoken after the selected text was added to the end of the clipboard
			ui.message(_("Added to the clipboard"))

	@staticmethod
	def _selectedText():
		"""The selected text of the focused control or of the browse mode document"""
		import textInfos
		import treeInterceptorHandler
		obj = api.getFocusObject()
		treeInterceptor = obj.treeInterceptor
		if isinstance(treeInterceptor, treeInterceptorHandler.DocumentTreeInterceptor) and not treeInterceptor.passThrough:
			obj = treeInterceptor
		try:
			info = obj.makeTextInfo(textInfos.POSITION_SELECTION)
		except (RuntimeError, NotImplementedError, LookupError):
			return ""
		except Exception:
			log.debugWarning("Clip Library: unable to read the selection", exc_info=True)
			return ""
		return info.text if info and not info.isCollapsed else ""

	@script(
		# Translators: Description of a command in the Input gestures window
		description=_("Pastes the text that was copied before the last one"),
		category=CATEGORY,
	)
	def script_pastePrevious(self, gesture):
		if not self._available():
			return
		# Every item, newest first: text copied again that is saved in a group counts too
		items = self.library.query(None)
		if len(items) < 2:
			# Translators: Spoken when there is no earlier text in the history
			ui.message(_("There is no earlier text in the history."))
			return
		self._rememberTarget()
		self.pasteItem(items[1])

	@script(
		# Translators: Description of a command in the Input gestures window
		description=_("Pauses or resumes recording of copied text, for example while you copy passwords"),
		category=CATEGORY,
	)
	def script_togglePause(self, gesture):
		if self._available():
			self.togglePause()
