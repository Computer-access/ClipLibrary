# Clip Library

Version 1.2.0

Clip Library keeps the text you copy, lets you save the text you need again in named groups (for example "Addresses", "Replies" or "Code"), find any of it by typing a few words, and paste it straight back into the window where you were working.

## Credits

* Clip Library is made by **Dr. Narayan B Raikar**.
* The idea of a clipboard history window comes from the **Clip Manager** add-on by Abdalrahmen Maher (Diamond Star). Clip Library is written anew and does not need Clip Manager. It can import the history of Clip Manager.
* License: GNU General Public License (see the file COPYING.txt).

## Quick start

1. Copy text as usual with Control+C. Clip Library records it in the **history**.
2. In the program where you want to paste, press **NVDA+Alt+V**. The Clip Library window opens on the list of items, newest first.
3. Move to an item with the arrow keys, or just type a few letters: the search starts at once, and you hear how many items are found.
4. Press **Enter**. The window closes and the text is pasted where you were.
5. For everything else, press the **Applications key** (or Shift+F10) on an item: all actions are in that menu.

## The Clip Library window

The window has these parts, in Tab order:

1. **Search**: type one or more words. Only the items that contain all of them are shown (in the name, the text or the group name; capital letters do not matter). Press Down arrow to go to the list, or Enter to paste the first item found.
2. **Show**: All items, History, or one of your groups. Each one tells how many items it has.
3. **Items**: the list. Each item reads its name (if it has one), then the start of its text. In "All items", saved items also tell their group.
4. **Full text**: the whole text of the selected item, read-only. Read it with the arrow keys. A very long item shows its first 10,000 characters here; Space in the list reads all of it.
5. **Close** button. Escape also closes the window.

If you go to another program while the window is open, press **NVDA+Alt+V** there to come back. The window also has its own button on the taskbar and its place in Alt+Tab. If it was waiting for a question or another window of Clip Library (for example Edit item), that window comes back in front. Enter then pastes into the program where you pressed NVDA+Alt+V.

## The context menu

Press the Applications key or Shift+F10 in the list. Every action also has its own key, shown in the menu:

| Menu item | Key in the list | What it does |
| --- | --- | --- |
| Paste | Enter | Pastes the item where you were working |
| Paste as | | Pastes the item as one line, without extra spaces and empty lines, in UPPER CASE, lower case or Title Case. The item itself does not change |
| Copy | Control+C | Puts the item on the clipboard only |
| Add to the clipboard | Control+Shift+C | Adds the item to the end of the clipboard, on a new line |
| Read the full text | Space | Reads the whole text of the item |
| Details | Control+I | Tells the group, when and in which program the item was copied, how often it was pasted, and its length |
| Save to group | Control+S | Saves the item in a group, with a name if you like |
| Edit | F2 | Changes the name, group or text |
| Delete | Delete | Deletes the item |
| Delete all shown items | Shift+Delete | Deletes every item that the list shows now: the whole group, the history, or what the search found. Clip Library asks first |
| Undo delete | Control+Z | Brings back what was deleted last (one item, or all the shown items) |
| New item | Control+N | Type a new item |
| Manage groups | Control+G | Opens the list of groups. There, Enter shows the group in the library, Control+N adds a group, F2 renames and Delete deletes it. These are also in its context menu |
| Library | | Import, export, clear the history, pause recording, settings (see below) |

Also: **Control+F** goes to the search field, and typing any letter in the list starts a search with that letter (also letters typed with AltGr).

In the New item, Edit item and Save to group windows, Enter in the Text field starts a new line. **Control+Enter** is OK from any field.

## History and groups

* The **history** is automatic. When it is full (300 items at first), the oldest items are removed.
* **Groups** keep text for as long as you want. Nothing in a group is ever removed automatically.
* To save an item, select it and press **Control+S**. Type a name if you like, for example "Home address". Then choose a group, or type the name of a new group. The last group you used is offered next time.
* When a group is deleted, its items go back to the history, so nothing is lost by mistake.
* If you copy text that is already in the library, it is not added twice. It just becomes the newest.

## Placeholders in saved text

Items saved in a group can contain these words in braces. They are replaced when the item is pasted:

* **{date}**: today's date, for example 25-11-2026.
* **{time}**: the time, for example 14:05.
* **{cursor}**: after pasting, the cursor is put here. For example, save the text `Dear {cursor},` and after pasting you can type the name at once. Clip Library moves the cursor back letter by letter, so this works in Kannada and other Indian scripts too. In a very few programs that treat a whole conjunct as one letter, the cursor may stop a little early; it works best when {cursor} is near the end of the text.

Placeholders work only in items saved in a group. Text in the history is always pasted exactly as it was copied. Details (Control+I) tells you if an item has placeholders.

## Collecting several pieces

Select some text anywhere and press **NVDA+Alt+C**. It is added to the end of the clipboard, on a new line. Do this for every piece you need, then paste everything at once with Control+V. In the library, Control+Shift+C does the same with an item.

## The Library submenu

* **Import from a file**: adds the items of a Clip Library export, or of a Clip Manager history file. Text that is already in the same group is skipped, so importing twice does no harm.
* **Import the history of Clip Manager**: shown only if Clip Manager's history exists. Its pinned items go to the group "Pinned".
* **Export to a file**: saves the whole library as a JSON file, for a backup or another computer.
* **Clear the history**: deletes all history items. Saved items in groups stay.
* **Pause recording copied text** / **Resume recording**.
* **Settings**.

## Commands

| Command | Key |
| --- | --- |
| Open Clip Library | NVDA+Alt+V |
| Add the selected text to the clipboard | NVDA+Alt+C |
| Save the clipboard text in a group | none |
| Paste the text copied before the last one | none |
| Pause or resume recording of copied text | none |

To give keys to the other commands or to change these, open the NVDA menu, Preferences, **Input gestures**, category **Clip Library**. Clip Library is also in NVDA's **Tools** menu.

## Settings

NVDA menu, Preferences, Settings, **Clip Library**:

* **Record copied text in the history**: on by default.
* **Do not record text copied in these programs**: program names separated by commas. Password managers such as KeePass, Bitwarden and 1Password are in the list at first.
* **Number of items to keep in the history**: 300 by default. If you make it smaller, the oldest history items are removed at once.
* **Keep the history when NVDA restarts**: on by default. When it is off, only your groups are saved.
* **After pasting, put back the text that was on the clipboard before**: off by default. Turn it on if you do not want pasting from the library to replace what you copied last. Only text is put back, not pictures or files.
* **Ask before deleting an item**: off by default, because Control+Z brings a deleted item back.
* **Characters of each item shown in the list**: 150 by default. The full text is always in the Full text field.

## Privacy

* Text that password managers mark as private is never recorded, whatever the settings.
* Nothing is recorded on the Windows sign-in screen and other secure screens.
* Use the Pause command while you copy something you do not want to keep. Recording starts again when NVDA restarts.
* The library is the file clipLibrary\library.json in your NVDA user configuration folder. It never leaves your computer.

## If something goes wrong

* If the window you were in was closed, the text stays on the clipboard: paste it with Control+V where you want.
* If the library file is ever damaged, Clip Library tells you, keeps the damaged file as library.json.damaged and starts with an empty library.
* Text longer than 200,000 characters is not recorded in the history. You can still save it with New item.
* Open the NVDA log (NVDA+F1) and look for lines with "Clip Library".

## Changes

### 1.2.0

* The Clip Library window can no longer get lost behind other programs. It has its own taskbar button and place in Alt+Tab, and NVDA+Alt+V brings it back from any program. If it was waiting for another of its windows (a question, Edit item, Save to group, a file window), that window comes in front, so you are never left in a window that does not respond.
* When the window was left open and you press NVDA+Alt+V in another program, Enter now pastes into that program, not into the first one.
* Pressing the "Save the clipboard text in a group" command twice no longer opens two windows.
* NVDA no longer stops speaking while a program is slow to give the copied text (for example after copying many cells in a spreadsheet): the clipboard is read in the background. The library file is also written in the background, so a big library never makes NVDA wait.
* The list, the search and the "Show" list are much faster with many or very long items.
* {cursor} puts the cursor in the right place in Kannada and other Indian scripts: a vowel sign or a virama is no longer counted as a letter of its own.
* Kannada text is shown with the Nirmala UI font in the Full text and Text fields.
* Typing letters with AltGr in the list starts a search, like other letters.
* Paste waits until you have let go of Shift, Control, Alt and Windows, so that a program never gets, for example, Control+Alt+V.
* New: Delete all shown items (Shift+Delete), with undo. Control+Enter is OK in the item windows.
* "Paste the text copied before the last one" also counts text that is saved in a group.
* After renaming the group that the library shows, the library keeps showing it.
* "Add to the clipboard" has the menu letter B: A was used twice.
* The settings are in a clearer order: recording first, then pasting, then the window.
* Names and groups with line breaks in an imported file are made one line. Files with a byte order mark can be imported. Saving tries again when another program holds the file for a moment.
* The help is now also in Kannada.

### 1.1.1

* A very long item no longer makes NVDA silent for a while: the Full text field shows the first 10,000 characters of it. Space still reads the whole text.
* Items in an imported file that have an empty id are no longer lost.

### 1.1.0

* All actions moved from the rows of buttons into the context menu of the list, each with its own key. The groups window works the same way.
* New: Paste as (one line, without extra spaces, UPPER, lower and Title Case).
* New: Add to the clipboard, and NVDA+Alt+C to collect selected text from anywhere.
* New: placeholders {date}, {time} and {cursor} in saved items.
* New: Space reads the full text, Control+I tells the details, Control+Z brings back a deleted item.
* "Ask before deleting an item" is now off at first.

### 1.0.0

* First version.
