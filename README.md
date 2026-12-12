# REMAP

REMAP renumbers the notes in a drum MIDI file so it plays correctly in a different drum plugin.

A drum part exported from Guitar Pro or downloaded from the internet is usually written for
General MIDI or for one specific plugin. Load it into Superior Drummer or EZdrummer and the hi-hat
turns into a tom. REMAP moves every note to where your plugin expects it. Timing, tempo and all
other events stay as they were (see [Good to know](#good-to-know) for the few exceptions).

Windows only for now.

## Download

Get the latest build from [Releases](https://github.com/dmitrymdd/remap/releases), unzip it
anywhere and run `REMAP.exe`. No installation needed.

## How it works

REMAP has three tabs.

**Convert.** Drop one or more `.mid` files into the window (or paste them with Ctrl+V), pick a
profile and press **Convert**. Each result is saved as `<name>_remapped.mid` next to the source
file or in a folder you choose. Drag a result straight into your DAW, or copy it with Ctrl+C.
Under each file you get a short summary: how many hits moved, stayed or were deleted, plus any
warnings. **Details** shows the full report.

**Profiles.** A profile says where each note goes. Pick a source layout and a target layout,
then connect notes with cables: drag a note from the left onto a note on the right. Notes with
matching names are suggested for you. Several source notes can go to one target note, which is
the usual case for plugin articulations. A profile works both ways, so a GM → SD3 profile also
converts SD3 parts back to GM.

**Maps.** A map is a list of note names for one plugin or program. Built-in maps cover General
MIDI, Guitar Pro 8, Superior Drummer 3 and the EZdrummer 3 library as loaded in Superior Drummer 3.
You can make your own, or import and export REAPER note name files (`.txt`).

MIDI files do not say which layout they use, so you always choose the profile yourself.

## Good to know

- REMAP remaps every track and MIDI channel of a file with the same profile, so use drum-only
  MIDI files. A file with notes in several tracks or channels gets a warning.
- Notes without a rule in the profile keep their number. A profile can also delete notes.
- Hits that land on the same target note at the same tick (on one track and channel) become one
  hit with the highest velocity.
- An existing `<name>_remapped.mid` is overwritten.
- A file with a SysEx message split into parts is not converted: REMAP reports an error instead of
  changing that data.

## Shortcuts on the Convert tab

| Key     | Action                      |
|---------|-----------------------------|
| Enter   | Convert                     |
| Ctrl+V  | Add MIDI files copied in Explorer |
| Ctrl+C  | Copy the results            |
| Ctrl+A  | Select all                  |
| Delete  | Remove selected files       |
| Esc     | Clear the selection         |

On the Profiles tab, Ctrl+Z and Ctrl+Y undo and redo.

## Where your data is

Profiles, maps and window settings are stored in `%APPDATA%\REMAP`. On first run REMAP creates
one example profile, "GM → SD3 (legacy)". You can edit or delete it.

## Running from source

You need Python 3.10 or newer.

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pip install -e .
.venv\Scripts\python -m remap
```

Run the tests with `.venv\Scripts\python -m pytest`, or `-m "not ui"` for a quick run without
the interface tests. Build the Windows app with `.venv\Scripts\pyinstaller remap.spec --noconfirm`;
the result is in `dist\REMAP`.

## License

REMAP is free software under the [GNU GPL v3 or later](LICENSE). It uses Qt for Python (PySide6, LGPL-3.0)
and [mido](https://github.com/mido/mido) (MIT). The bundled fonts, Barlow Condensed and Martian Mono,
are under the SIL Open Font License; their license files are in `src/remap/assets/fonts`. The
Windows build includes these license texts in `_internal\licenses` and `_internal\remap\assets\fonts`.
