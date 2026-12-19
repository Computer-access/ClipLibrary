# Clip Library add-on for NVDA
# Copyright (C) 2026 Dr. Narayan B Raikar
# This file is covered by the GNU General Public License.
# See the file COPYING.txt for more details.

"""Changes made to the text when it is pasted: "Paste as" and the placeholders of saved items.

Placeholders work only in items saved in a group, so that copied text that happens to contain braces is never
changed:
	{date}    today's date, for example 25-11-2026
	{time}    the time, for example 14:05
	{cursor}  where the cursor is placed after pasting (only the first one counts)
"""

import re
import time
import unicodedata

import addonHandler

addonHandler.initTranslation()

CURSOR = "{cursor}"
_PLACEHOLDERS = re.compile(r"\{(date|time|cursor)\}")

# Translators: Items of the "Paste as" submenu
CHOICES = (
	("oneLine", _("One &line (line breaks become spaces)")),
	("trim", _("Without &extra spaces and empty lines")),
	("upper", _("&UPPER CASE")),
	("lower", _("&lower case")),
	("title", _("&Title Case")),
)


def apply(text, how):
	if how == "oneLine":
		return " ".join(text.split())
	if how == "trim":
		lines = (" ".join(line.split()) for line in text.splitlines())
		return "\n".join(line for line in lines if line)
	if how == "upper":
		return text.upper()
	if how == "lower":
		return text.lower()
	if how == "title":
		return text.title()
	return text


def hasPlaceholders(text):
	return bool(_PLACEHOLDERS.search(text))


def expandPlaceholders(text):
	"""Returns (text, number of characters after the cursor place, or None if there is no {cursor})"""
	text = text.replace("{date}", time.strftime("%d-%m-%Y")).replace("{time}", time.strftime("%H:%M"))
	position = text.find(CURSOR)
	if position < 0:
		return text, None
	text = text[:position] + text[position + len(CURSOR):].replace(CURSOR, "")
	return text, leftArrowSteps(text[position:])


# Joiners that keep the letters on both sides together
_JOINERS = ("\u200c", "\u200d")


def leftArrowSteps(text):
	"""How many presses of Left arrow move the cursor back over the text. The cursor moves over a whole letter, not
	over each character: in Kannada and other Indian scripts a vowel sign, a virama or another mark goes with the
	letter before it (ಕಿ is one step, not two). A line break is one step."""
	steps = 0
	previous = ""
	for char in text.replace("\r\n", "\n"):
		if previous and (unicodedata.category(char).startswith("M") or char in _JOINERS or previous in _JOINERS):
			# A mark, or a character joined to the one before: part of the same letter
			pass
		else:
			steps += 1
		previous = char
	return steps
