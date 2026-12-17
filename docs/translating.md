# Translating

rclonefox's interface is written in English in the code. Every other language is one JSON file, a
*catalogue*, in `rclonefox/locale/`. Adding a language means adding one file; improving a language
means editing one. No tools are needed beyond a text editor, and no programming.

## Status of the languages

| Code | Language | Status |
|---|---|---|
| `en` | English | The source texts, in the code. |
| `fr` | French | Reviewed by a French speaker. The reference catalogue. |
| `es` | Spanish | Machine translation. Needs review by a native speaker. |
| `de` | German | Machine translation. Needs review by a native speaker. |
| `pt` | Portuguese (Brazil) | Machine translation. Needs review by a native speaker. |
| `it` | Italian | Machine translation. Needs review by a native speaker. |
| `zh` | Chinese (Simplified) | Machine translation. Needs review by a native speaker. |

Reviewing one of the machine translations is a good first contribution: read through the app in
your language, note what sounds wrong or is unclear, and correct those entries. You do not have to
review everything at once; a pull request that fixes twenty texts is welcome.

## The catalogue file

A catalogue is `rclonefox/locale/<code>.json`, where `<code>` is the two-letter language code,
in lower case. It is UTF-8 JSON with three sections:

```json
{
 "format": {
  "name": "Français",
  "decimal": ",",
  "thousands": "\u202f",
  "singular_upto": 1,
  "units": {"B": "o", "KiB": "Kio", "MiB": "Mio", "GiB": "Gio", "TiB": "Tio", "d": "j"},
  "months": ["janv.", "févr.", "mars", "avr.", "mai", "juin",
             "juil.", "août", "sept.", "oct.", "nov.", "déc."]
 },
 "plurals": {
  "file": ["fichier", "fichiers"],
  "folder": ["dossier", "dossiers"]
 },
 "texts": {
  "Upload first": "Envoyer en premier",
  "{0} is not responding": "{0} ne répond pas"
 }
}
```

### `texts`

Each entry maps an English text, exactly as it appears in the code, to its translation.

- The **key** is the English text. Never change a key: it is how the program finds the entry.
- The **value** is your translation.
- A missing entry, or an empty value, shows the English text. An incomplete catalogue therefore
  works in the program; untranslated texts simply stay in English. The checker reports missing
  and empty entries, and a catalogue has to pass the checker to be accepted (see
  [With the checker](#with-the-checker)).
- Entries whose key no longer exists in the code are ignored by the program. The checker reports
  them as "no longer used"; delete them.

### `plurals`

Counted nouns are translated separately, so that "1 file" and "3 files" both come out right. Each
entry maps the English singular to two forms, `[singular, plural]`:

```json
"held file": ["fichier retenu", "fichiers retenus"]
```

The words currently used are: `cached file`, `conflict`, `download`, `error`, `file`, `folder`,
`held file`, `item`, `mount`, `past error`, `priority rule`, `rule`, `uploaded file`. The checker
names any that a catalogue lacks.

The program always writes the number, a space, then the word: `3 fichiers`. By default the first
form is used for exactly 1 and the second for everything else, including 0. See `singular_upto`
below to change that.

For a language without plural forms, give the same text twice. A language that needs a counter
word can include it in the form, as the Chinese catalogue does (`"file": ["个文件", "个文件"]`,
giving `3 个文件`).

There are only two forms. Languages with more plural forms have to choose the two that read best;
this is a known limit.

### `format`

| Key | Type | Meaning |
|---|---|---|
| `name` | string | The language's own name, as shown in Preferences > General > Language. Without it the file's code is shown. |
| `decimal` | string | Decimal sign in sizes: `"."` or `","`. Default `"."`. |
| `thousands` | string | Separator between groups of three digits in counts: `","`, `"."`, a space, or `""` for none. French uses a narrow no-break space. Default `","`. |
| `singular_upto` | number, optional | The highest count that takes the singular form. Leave it out for the usual rule (only 1 is singular). French sets `1` so that 0 and 1 are both singular: `0 fichier`, `1 fichier`, `2 fichiers`. |
| `units` | object | Names of the size units `B`, `KiB`, `MiB`, `GiB`, `TiB`, and `d`, the abbreviation for "days" in durations such as `2 d 5 h`. A unit left out keeps its English name. |
| `months` | list of 12 strings | Abbreviated month names, January first, used wherever a date shows a month. If the list does not have exactly 12 entries it is ignored. |

## Rules for translating texts

These rules matter because a broken placeholder or tag can make a text unreadable, or make the
program fail when it tries to show it.

### Placeholders

`{0}`, `{1}`, `{2}` … are replaced by values when the program runs.

- Keep every placeholder that is in the English text. Do not add any.
- You may change their order: `"{0} of {1} connected"` can become `"{1} … {0} …"` if your language
  needs it.
- Copy them exactly, including anything after a colon. `{1:,}` and `{1:%H:%M}` carry formatting
  instructions; do not translate or alter what is between the braces.
- Do not use other braces `{` `}` in a translation.

```json
"{0} of {1} connected": "{0} sur {1} connectés"
"Priority rules on {0}: {1:,} to the front, {2:,} held": "Règles de priorité sur {0} : {1:,} en tête, {2:,} retenu(s)"
```

A value written by a placeholder may itself be a counted noun ("3 files"). Read the text with a
few different numbers in mind.

Numbers written by a placeholder of the form `{1:,}` always use a comma between thousands,
whatever `thousands` says. This is a known limit of the current code.

### HTML tags

Some texts contain markup: `<b>…</b>`, `<br>`, `<span style='color:{0}'>…</span>`,
`<a href='scan'>…</a>`.

- Keep all tags, with their attributes, exactly as they are. Translate only the words between
  them.
- Never translate what is inside a tag. `href='scan'`, `href='problems'` and `href='ack:{0}'`
  are commands the program acts on.
- Keep tags balanced and in a valid order.
- Some texts contain only half of a pair, because the program glues two texts together (see
  [How fragments are glued](#how-fragments-are-glued)). Keep exactly the tags the English has.

```json
" · <a href='problems'>Details</a> · <a href='ack:{0}'>Dismiss</a>":
" · <a href='problems'>Détails</a> · <a href='ack:{0}'>Ignorer</a>"
```

### Leading and trailing spaces

A space at the start or the end of a key is deliberate: the text is joined to something else.
Keep a space in the same place in your translation.

```json
"Limit: ": "Limite : "
" earlier": " plus tôt"
" of {0}": " sur {0}"
```

You may add a space of your own where your language needs one (French puts one before a colon),
but do not drop one: the checker reports a translation that lacks the leading or trailing space
of its key. The Chinese catalogue keeps these spaces too.

### Line breaks

`\n` in a key is a line break. Keep the same number of line breaks in the same places. In some
texts the break separates two lines of a list entry or two paragraphs of a dialog:

```json
"All mounts\nUp to date": "Tous les montages\nÀ jour"
"\nPaused": "\nEn pause"
```

Do not add line breaks to make a long text fit; dialogs wrap text by themselves.

### Menu accelerators

In the names of the six menus, `&` marks the letter that opens the menu with Alt:

```json
"&File": "&Fichier"
"&Queue": "File d'&attente"
"&Help": "Ai&de"
```

- Put exactly one `&` in each translation, before a letter of your choice.
- Choose a different letter for each of the six menus (`&File`, `&Queue`, `&Mount`, `&Cache`,
  `&Settings`, `&Help`).
- For scripts where the letter cannot be typed directly, append the Latin letter in parentheses,
  as the Chinese catalogue does: `"&File": "文件(&F)"`.

No other text uses `&` as an accelerator.

### Date formats

Three keys are date formats, not sentences:

| Key | Example in English |
|---|---|
| `%d %b %H:%M` | `17 Dec 14:05` |
| `%d %b at %H:%M` | `17 Dec at 14:05` |
| `%d %b %H:%M:%S` | `17 Dec 14:05:09` |

`%d` is the day of the month, `%b` the abbreviated month (taken from `months`), `%H`, `%M` and
`%S` hours, minutes and seconds. You may reorder the codes and change the words and punctuation
between them, but keep the `%` codes themselves and do not add others:

```json
"%d %b at %H:%M": "%d %b à %H:%M"
"%d %b %H:%M": "%b%d日 %H:%M"
```

If your language writes dates as in English, you can leave these keys out; the checker does not
ask for them and does not report them as unused.

### Things to leave alone

- Names: `rclonefox`, `rclone`, `Nextcloud`, `Dolphin`, `Thunar`, `Nautilus`, and service names.
- Flags, commands and file names: `--rc-addr`, `rclone config`, `thunar -q`, `.bak`.
- Examples of what to type, unless they are ordinary words. `*.pdf` stays; a sample folder name
  such as `Documents/Invoices/*` may be translated.
- The ellipsis character `…` at the end of menu entries (it means a dialog follows).

### Tone and terms

- Address the user directly and plainly. The English avoids jargon ("on this device", "waiting to
  upload"); the translation should too.
- Use the terms your desktop environment uses for upload, download, folder, tray, settings.
- Be consistent: choose one word each for *mount*, *remote*, *queue*, *hold*, *cache* and keep to
  it. The words in `plurals` are a good anchor.
- Keep texts for buttons, menu entries and table headers short. Their space is limited.

## How fragments are glued

Most texts are complete sentences. A number of them are pieces that the program joins. Knowing
the pattern helps to translate the pieces so that the whole reads well. These are the cases in
the code.

**A label followed by a value.**

| Pieces | Result |
|---|---|
| `"Limit: "` + `"paused"` / `"unlimited"` / `"mixed"` / a rate | `Limit: paused` |
| `"Last upload "` + date | `Last upload 17 Dec 14:05` |
| `"Last upload: {0}, "` + date | `Last upload: report.odt, 17 Dec at 14:05` |
| `"Starts in "` + duration | `Starts in 8 s` |
| `"Not responding: "` + names | `Not responding: Work, Archive` |
| `"Could not set the limit on "` + names | `Could not set the limit on Work (timed out)` |

**A count, then what happened to it.** The count comes from `plurals`, followed by a space and one
of these texts, which must read as a continuation:

| Pieces | Result |
|---|---|
| count + `"moved to the front of the upload queue"` + `.` | `3 files moved to the front of the upload queue.` |
| count + `"held back from uploading"` + `.` | `1 file held back from uploading.` |
| count + `"moved to the front"` / `"moved to the back"` / `"held"` / `"released"` / `"reordered"` | `3 files held` |
| count + `" in the last minutes"` / `" earlier"` | `2 errors in the last minutes` |

Where a past participle has to agree with the number, write a form that works for both, as the
French does (`placé(s) en tête de la file d'envoi`).

**A sentence with optional additions.** The first sentence is always shown; the others are
appended when they apply, each starting with its own space:

```
"Freed {0} from {1}."
" {0} still waiting to upload were kept."
" {0} could not be confirmed on the remote and were kept."
```

```
"New public link" | "Existing public link"
" copied to the clipboard: "
```

giving `New public link copied to the clipboard: https://…`. The same pattern is used for
`"Account {0} saved"` + `" and mounted"`, for `"Up to date"` + `" · cache {0}"`, and for the
status lines built with ` · ` separators.

**A text after a line break.** In the mount list, the second line of an entry is a separate text
starting with `\n`: `"\nPaused"`, `"\nStalled for {0}"`.

**Split markup.** One coloured note is built from an opening piece, a list of names, and a closing
piece:

```
"<span style='color:{0}'><b>Not uploaded and not queued: "
"</b></span> · <a href='scan'>Show them</a>"
```

The first has opening tags only, the second closes them. Keep each half as it is.

**Field labels reused in messages.** The labels of the wizard's fields end with a colon
(`"Server:"`). When a field is empty, the message `"Fill in: {0}"` is shown with the label, from
which a trailing colon and space are removed first. Keep the colon at the very end of such labels.

**Durations.** `s`, `min` and `h` in durations are not translated. `d` (days) comes from `units`.

## Adding a language

1. Copy the reference catalogue: `cp rclonefox/locale/fr.json rclonefox/locale/xx.json`, where
   `xx` is the two-letter code of your language. The code is matched against the first two
   letters of the session's language (`LANG=xx_YY.UTF-8`), so the file name must be those two
   letters for the language to be picked automatically.
2. Fill in `format`: the language's own `name`, separators, units, months. Remove
   `singular_upto` unless your language treats 0 like 1.
3. Translate `plurals`.
4. Translate the values in `texts`. The French values are there to show how each piece was
   handled; replace them.
5. Run the checker and test in the app (below).
6. Open a pull request with the one new file. Say whether you are a native speaker and how much
   of the app you looked at.

The language then appears in Preferences > General > Language under its `name`. Nothing else has
to be registered.

## Testing

### In the app

Quit a running rclonefox first (tray menu > Quit); a second start only raises the existing
window. Then either:

```
LANGUAGE=xx rclonefox
```

which works while Preferences > General > Language is "Same as the system", or choose the language
in Preferences and start rclonefox again. The language is fixed when the program starts.

When working from the source tree, run it without installing:

```
LANGUAGE=xx PYTHONPATH=. python3 -m rclonefox
```

After `sh install.sh` the installed copy is used, so run the install again after each change if
you test the installed program.

What to look at:

- every menu, and that Alt plus the marked letter opens each one;
- the three tabs with something in them, and the empty-queue page;
- Preferences (all three tabs), Queue > Priority rules, Mount > Mount options, the storage account
  wizard, Cache > Kept on this device, Cache > Free up local space;
- the tray menu and the compact panel;
- notifications, by running an action from a terminal: `rclonefox hold SOME/PATH/IN/A/MOUNT`;
- counts with 0, 1 and several items, and a size with a decimal (`1,5 Go`);
- texts that are cut off or that make a window much wider than in English.

The right-click menus in Dolphin and Nautilus take their texts from the running rclonefox.
Thunar's entries are written when they are installed: remove and install them again in
Preferences > File managers to see a new translation there.

The standard buttons (OK, Cancel, Yes, No) and the file chooser come from Qt's own translation of
your language, if it is installed on the system, not from the catalogue.

The command-line help (`rclonefox --help`) is not translated.

### With the checker

```
python3 tools/check_catalogue.py xx
```

compares `rclonefox/locale/xx.json` with the texts used in the code. Several codes can be given;
without any, every catalogue in `rclonefox/locale/` is checked:

```
python3 tools/check_catalogue.py
```

The checker reads the Python files of `rclonefox/` and collects every text passed to `tr("…")`
and every noun passed to `plural(n, "…")`. It does not compare a catalogue with another
catalogue. It prints one line per catalogue, followed by one indented line per problem:

```
fr: OK (544 texts)
xx: 3 problems
  missing: 'Upload first'
  placeholders differ: '{0} is not responding' -> 'ne répond pas'
  plural forms missing for 'folder'
```

The number after OK is the number of texts in the code, the same for every language. The command
ends with status 0 when every catalogue checked is OK and with 1 otherwise.

| Report | Meaning | What to do |
|---|---|---|
| `missing: '…'` | The code uses this text and `texts` has no entry for it. | Add the entry. |
| `no longer used: '…'` | `texts` has an entry the code does not use any more. Date-format keys (starting with `%`) are never reported. | Delete the entry. |
| `empty: '…'` | The translation is empty or not a string. | Translate it. |
| `placeholders differ: '…' -> '…'` | The `{…}` placeholders of the translation, including what follows a colon, are not the same as in the English text, or the braces are broken. | See [Placeholders](#placeholders). |
| `HTML tags differ: '…'` | The translation does not have the same tags the same number of times. | See [HTML tags](#html-tags). |
| `line breaks differ: '…'` | Not the same number of `\n`. | See [Line breaks](#line-breaks). |
| `leading or trailing space differs: '…'` | The English text starts or ends with a space and the translation does not. | Put the space back. |
| `menu accelerator (&) missing or doubled: '…'` | The English text has one `&` and the translation does not have exactly one. | See [Menu accelerators](#menu-accelerators). |
| `plural forms missing for '…'` | `plurals` has no entry for this noun, or the entry is not a list of two non-empty texts. | Add `[singular, plural]`. |
| `format.name missing` (also `thousands`, `decimal`, `units`, `months`) | A required key of `format` is absent. | Add it. |
| `format.months needs 12 entries` | `months` is absent or does not have twelve entries. | Give all twelve. |
| `cannot read xx.json: …` | The file does not exist or is not valid JSON. | Check the name and the syntax. |

What the checker cannot see: whether a translation is right, whether two menus use the same
accelerator letter, and whether a text fits its window. That is what testing in the app is for.

Run it from anywhere; it finds the catalogues from its own location. A catalogue must be reported
as OK before a pull request: the test suite and the project's automatic checks run the checker on
every catalogue, so one missing text makes them fail.

A catalogue that is not valid JSON is ignored as a whole and the interface stays in English. If
nothing is translated after an edit, check the file's syntax first:

```
python3 -m json.tool rclonefox/locale/xx.json > /dev/null
```

## Improving an existing language

Edit the values in `rclonefox/locale/<code>.json`. Do not reorder or reformat the file beyond your
changes, so that the difference stays readable. When the same wording problem appears in several
entries, fix all of them. Run the checker, test in the app, and describe in the pull request what
kind of changes you made (terminology, grammar, tone, mistakes).

When English texts change in the code, the old keys stop matching and the new texts show in
English until they are translated. The checker then reports the new text as `missing` and the old
key as `no longer used`.

## See also

- [Architecture: the i18n layer](architecture.md#the-i18n-layer) for the code side
- [Configuration: language](reference/configuration.md#language)
