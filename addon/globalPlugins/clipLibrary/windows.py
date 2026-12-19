# Clip Library add-on for NVDA
# Copyright (C) 2026 Dr. Narayan B Raikar
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Small helpers that talk to Windows directly: reading the clipboard, finding and bringing back the windows of
Clip Library, and the state of the modifier keys.

The functions are declared on private copies of user32 and kernel32, with the right types for 64-bit NVDA, so
that nothing changes for NVDA or other add-ons that use ctypes.windll."""

import ctypes
import os
import time
from ctypes import wintypes

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)


def _declare(dll, name, restype, *argtypes):
	function = getattr(dll, name)
	function.restype = restype
	function.argtypes = argtypes
	return function


_GetClipboardSequenceNumber = _declare(_user32, "GetClipboardSequenceNumber", wintypes.DWORD)
_RegisterClipboardFormatW = _declare(_user32, "RegisterClipboardFormatW", wintypes.UINT, wintypes.LPCWSTR)
_IsClipboardFormatAvailable = _declare(_user32, "IsClipboardFormatAvailable", wintypes.BOOL, wintypes.UINT)
_OpenClipboard = _declare(_user32, "OpenClipboard", wintypes.BOOL, wintypes.HWND)
_CloseClipboard = _declare(_user32, "CloseClipboard", wintypes.BOOL)
_GetClipboardData = _declare(_user32, "GetClipboardData", wintypes.HANDLE, wintypes.UINT)
_GlobalLock = _declare(_kernel32, "GlobalLock", wintypes.LPVOID, wintypes.HGLOBAL)
_GlobalUnlock = _declare(_kernel32, "GlobalUnlock", wintypes.BOOL, wintypes.HGLOBAL)
_GlobalSize = _declare(_kernel32, "GlobalSize", ctypes.c_size_t, wintypes.HGLOBAL)

_WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_EnumWindows = _declare(_user32, "EnumWindows", wintypes.BOOL, _WNDENUMPROC, wintypes.LPARAM)
_GetWindow = _declare(_user32, "GetWindow", wintypes.HWND, wintypes.HWND, wintypes.UINT)
_GetWindowThreadProcessId = _declare(_user32, "GetWindowThreadProcessId", wintypes.DWORD, wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_IsWindowVisible = _declare(_user32, "IsWindowVisible", wintypes.BOOL, wintypes.HWND)
_IsWindowEnabled = _declare(_user32, "IsWindowEnabled", wintypes.BOOL, wintypes.HWND)
_IsIconic = _declare(_user32, "IsIconic", wintypes.BOOL, wintypes.HWND)
_ShowWindow = _declare(_user32, "ShowWindow", wintypes.BOOL, wintypes.HWND, ctypes.c_int)
_SetForegroundWindow = _declare(_user32, "SetForegroundWindow", wintypes.BOOL, wintypes.HWND)
_BringWindowToTop = _declare(_user32, "BringWindowToTop", wintypes.BOOL, wintypes.HWND)
_GetWindowLongW = _declare(_user32, "GetWindowLongW", ctypes.c_long, wintypes.HWND, ctypes.c_int)
_SetWindowLongW = _declare(_user32, "SetWindowLongW", ctypes.c_long, wintypes.HWND, ctypes.c_int, ctypes.c_long)
_GetAsyncKeyState = _declare(_user32, "GetAsyncKeyState", ctypes.c_short, ctypes.c_int)

CF_UNICODETEXT = 13
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_APPWINDOW = 0x00040000
SW_RESTORE = 9
# Shift, Control, Alt and the two Windows keys
_MODIFIER_KEYS = (0x10, 0x11, 0x12, 0x5B, 0x5C)

# What readClipboardText returns when it cannot give text
BUSY = "busy"
NO_TEXT = "noText"
TOO_LONG = "tooLong"


def clipboardSequence():
	return _GetClipboardSequenceNumber()


def registerClipboardFormat(name):
	return _RegisterClipboardFormatW(name)


def isClipboardFormatAvailable(fmt):
	return bool(_IsClipboardFormatAvailable(fmt))


def readClipboardText(maxChars, attempts=10):
	"""The text on the clipboard, or BUSY, NO_TEXT or TOO_LONG.

	Clip Library calls this in a thread of its own. Some programs (a spreadsheet after copying many cells, for
	example) make the text only when it is asked for, which can take seconds. NVDA keeps speaking meanwhile."""
	if not _IsClipboardFormatAvailable(CF_UNICODETEXT):
		return NO_TEXT
	for attempt in range(attempts):
		if _OpenClipboard(None):
			break
		# Another program has the clipboard open for a moment
		time.sleep(0.05 * (attempt + 1))
	else:
		return BUSY
	try:
		handle = _GetClipboardData(CF_UNICODETEXT)
		if not handle:
			return NO_TEXT
		size = _GlobalSize(handle)
		if size > (maxChars + 1) * 2:
			return TOO_LONG
		pointer = _GlobalLock(handle)
		if not pointer:
			return NO_TEXT
		try:
			text = ctypes.wstring_at(pointer, size // 2)
		finally:
			_GlobalUnlock(handle)
	finally:
		_CloseClipboard()
	end = text.find("\0")
	return text if end < 0 else text[:end]


def showInTaskbar(hwnd):
	"""Gives a window of Clip Library its own button on the taskbar and a place in Alt+Tab. NVDA's own windows
	are owned by a hidden window, so without this a window of Clip Library could not be found again after
	switching to another program. Call it before the window is shown."""
	try:
		style = _GetWindowLongW(hwnd, GWL_EXSTYLE)
		_SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_APPWINDOW)
	except Exception:
		pass


def _owners(hwnd):
	"""The windows that own this window, nearest first"""
	result = []
	owner = _GetWindow(hwnd, GW_OWNER)
	while owner and len(result) < 20:
		result.append(owner)
		owner = _GetWindow(owner, GW_OWNER)
	return result


def activeWindowOf(hwnd):
	"""The window to bring forward for this window: the window itself, or, when it waits for a window that it
	opened (a question, the Edit item window, a file window), the newest of those"""
	best, bestDepth = hwnd, 0
	pid = os.getpid()
	found = []

	def callback(candidate, lParam):
		found.append(candidate)
		return True

	_EnumWindows(_WNDENUMPROC(callback), 0)
	for candidate in found:
		if not candidate or candidate == hwnd:
			continue
		processId = wintypes.DWORD()
		_GetWindowThreadProcessId(candidate, ctypes.byref(processId))
		if processId.value != pid or not _IsWindowVisible(candidate) or not _IsWindowEnabled(candidate):
			continue
		owners = _owners(candidate)
		if hwnd in owners:
			depth = owners.index(hwnd) + 1
			if depth > bestDepth:
				best, bestDepth = candidate, depth
	return best


def bringToFront(hwnd):
	"""Brings the window, or the window it waits for, back in front"""
	target = activeWindowOf(hwnd)
	if _IsIconic(target):
		_ShowWindow(target, SW_RESTORE)
	_BringWindowToTop(target)
	_SetForegroundWindow(target)
	return target


def modifiersDown():
	"""True while Shift, Control, Alt or a Windows key is held down"""
	return any(_GetAsyncKeyState(key) & 0x8000 for key in _MODIFIER_KEYS)


_SendMessageW = _declare(_user32, "SendMessageW", wintypes.LPARAM, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
EM_GETLANGOPTIONS = 0x0479
EM_SETLANGOPTIONS = 0x0478
IMF_AUTOFONT = 0x0002


def keepRichEditFont(hwnd):
	"""Stops a rich edit field from choosing another font by itself for each script. With the font that Clip
	Library gives it (Nirmala UI), Kannada and other Indian scripts are shown correctly and are laid out faster"""
	try:
		options = _SendMessageW(hwnd, EM_GETLANGOPTIONS, 0, 0)
		_SendMessageW(hwnd, EM_SETLANGOPTIONS, 0, options & ~IMF_AUTOFONT)
	except Exception:
		pass
