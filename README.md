# Underlay Notes

[![Buy me a coffee on Ko-fi](https://img.shields.io/badge/%E2%98%95_Buy_me_a_coffee-Ko--fi-FFDD00?style=for-the-badge&logo=ko-fi&logoColor=black)](https://ko-fi.com/entropical86)

**Website:** https://entropical86.github.io/underlay-notes/

(Formerly Keep Engine.) Sticky notes that live on your desktop like the old Windows 7 gadgets. They sit on the
bottom layer (behind every app, above the wallpaper) and work together with Wallpaper Engine.
Notes can have reminders with a popup and a sound, and can sync with one calendar: classic
Outlook, Outlook.com / Microsoft 365, Google Calendar (all two-way), or Proton and other calendar
links (view only). Old Google Keep notes come in through a one-time Takeout import. Available in
English, Dutch, French and German. Notes stay on the PC, encrypted; the app only goes online for
the calendar you connect and for update checks.

Website: `docs/` (landing page, privacy policy, terms), published with GitHub Pages.

## Build the exe (once)

1. Install Python 3.12 or 3.13 from python.org (tick "Add python.exe to PATH").
2. Unzip this folder somewhere, for example `Documents\keep-engine`.
3. Double-click **build.bat**. It installs the pinned dependencies into a private `.venv`
   folder, runs `pip-audit` (the build stops if a known vulnerability is found), runs the
   tests, and builds one exe: `dist\UnderlayNotes.exe`. It replaces the three Keep Engine exes
   (and removes them from `dist`). With Inno Setup 6 installed it also builds the installer
   `dist\UnderlayNotes-Setup-<version>.exe` (see **Installer, updates and signing**).
4. Hand out the installer, or move the exe wherever you like and start it. The language can be
   changed any time in the tray menu under **Language**; the calendar under **Calendar sync**.

A new PC gets a short setup on the first start: language, calendar, Start with Windows, a few
example notes. **Getting started…** in the tray shows the tips again.

### Coming from Keep Engine

The first start of Underlay Notes moves everything over by itself:

- If Keep Engine is still running, it asks you to quit Keep Engine first (so they never both
  write notes), then to start Underlay Notes again.
- `%APPDATA%\KeepEngine` is **copied** to `%APPDATA%\UnderlayNotes`: notes, images, backups and
  settings, including the Outlook or Google sign-in. Nothing is decrypted for this. The old
  folder stays as a safety copy, with a short text file in it saying where the notes went.
- Keep Engine's "Start with Windows" entry is removed; if it was on, Underlay Notes starts
  with Windows instead.
- Language and calendar follow the Keep Engine exe that was in use: the Dutch exe gives Dutch,
  the Google exe (or a working Google sign-in) gives Google Calendar. Settings you had chosen
  yourself are kept. If it can't tell the language and Windows isn't Dutch, it asks once.
- Daily XML backups are now called `UnderlayNotes-backup-YYYY-MM-DD.xml`. Old
  `KeepEngine-backup-…` files still restore, and count towards the 30 that are kept.

After that, delete the old Keep Engine exes so they aren't started by accident (they would
show the old copy of your notes).

Want to try it before building? Double-click **run_dev.bat**.

Windows SmartScreen may warn the first time because the exe is not signed. Click
"More info" then "Run anyway".

## Using it

- **Type** straight into a note. **Drag** the top bar to move it (the title too: press and move
  to drag, a plain click starts typing in it), or the empty strip at the bottom. The
  bottom-right corner resizes.
- **Long notes** reopen where you left them, also after a restart. Scrolled all the way down,
  a note stays at the end: it reopens there and keeps following when text is added (handy for
  a log). Hover over a long note for **↑** / **↓** to jump to the top or the end
  (Ctrl+Home / Ctrl+End do the same while typing).
- **Search in a note**: press **Ctrl+F** in a note (or ⋯ > Search in note). Every match lights
  up while you type and the note scrolls to it; a counter shows where you are (3/17). **Enter**,
  **F3** or ▼ goes to the next match, **Shift+Enter**, **Shift+F3** or ▲ to the previous one.
  Case doesn't matter. **Esc** closes the bar and leaves the cursor on the last match. Works in
  checklists too (matching items light up).
- **+** on a note makes a new note next to it. **⋯** opens colours, checklist mode, hide, delete.
- **Tray icon**: new note, All notes, Appearance, import, Start with Windows, Quit.
  Left-click the tray icon to open **All notes**.
- **All notes** lists everything, including notes that aren't on the desktop. Tick a note to
  put it on the desktop, untick to hide it. Search works on titles, text, checklist items and labels.
- **Win+D / Show Desktop**: the notes stay visible on top of the desktop, and go back to the
  bottom layer as soon as you switch to an app.
- Notes never show in the taskbar or Alt+Tab, and Alt+F4 on a note does nothing (use ⋯ instead).
- **Monitors going to sleep**: notes remember the spot *you* put them in. When a monitor
  sleeps, Windows may shove its notes onto another screen; they go back to their own spot a
  moment after it wakes up. Only your own drags and resizes change where a note belongs.
- **Snapping**: while you drag or resize a note, it jumps into line with nearby notes and the
  screen edges, leaving an even gap. Next to a note the tops or bottoms line up; above or
  below one the left or right sides line up. Hold **Alt** while dragging to place a note
  freely. Switch it on or off in the tray menu ("Snap to other notes and screen edges"), and
  set the gap and how close a note must come before it snaps under Appearance > Snapping.
- **Lock note positions** (tray menu, or ⋯ on a note): notes can't be dragged or resized, and
  Windows can't move them either. Untick it to rearrange.
- **Bring notes back on screen** (tray menu) lines all notes up neatly if some got lost after
  a monitor change.

## Appearance

Tray icon (or ⋯ on a note) > **Appearance…**. Changes show on your notes right away, with a
preview on a sample wallpaper.

- **Styles**: Lamplight (the standard: each note lit from above in its own colour), Google Keep colours, Context
  menu dark / light / follow Windows, Context menu glass (acrylic, like the Windows 11 right-click menu), Aero glass (Windows 7) with or without a frosted
  writing area. Picking a style loads its recommended settings; everything stays adjustable.
- **Transparency**: *Background* makes only the card see-through (text stays solid);
  *Whole note* fades everything.
- **Glass**: Aero blur or Acrylic behind the note, glass colour from the note, your Windows accent
  colour, or a custom colour.
- **Shape**: corner radius, soft shadow, thin border.
- **Text**: font, size, bold titles, automatic or custom text colour.
- **Note colour shows as**: tinted background, stripe on the left (with a **Stripe width** slider,
  2 to 24 px), dot in the title bar, or not at all.
- **Title bar buttons**: always, or only when the mouse is over the note (cleaner look).

Blur needs Windows 10 or 11 and a partly transparent background. On Windows 11 the blurred
corners are rounded by Windows itself, small or normal.

## Reminders

⋯ on a note > **Remind me…** (or the ⏰ button in All notes).

- Pick a date and time, or use a quick button (in 1 hour, this evening, tomorrow, next Monday).
- Repeat: every day, every weekday, every week, every month or every year.
- Alert at the time itself or a while before (5 minutes up to a day).
- Sound: 7 built-in sounds, the Windows sounds already on the PC, or your own WAV file.
  Volume slider, a play button to listen, and "keep ringing until I respond" (max 2 minutes).
- When it's due, a popup appears in the bottom-right corner, on top of everything, until you
  respond: **Done**, **Snooze** (5 minutes to tomorrow) or **Open note**.
- If the PC was off, missed reminders pop up at the next start, marked as missed.
- A note with a reminder shows its date and time in the title bar (16/11/2026 09:00, or just
  the date for all-day appointments); the note's own title moves to the first line above the
  text, where you can still edit it. Remove the reminder and the title goes back up.
- The note shows the reminder at the bottom; click it to change it. The tray menu has
  **Upcoming reminders**.

## Outlook sync (classic Outlook)

Tray menu > **Calendar sync** > **Outlook (the Office program)**, then **Sync with Outlook**. Works with classic Outlook (the Office
program). Underlay Notes talks to Outlook on the same PC; it does not go online itself, and
Outlook keeps syncing with the Microsoft account as always (so phone and webmail see it too).

- Reminders made in Underlay Notes become appointments in Outlook's main calendar (category
  "Underlay Notes"; older ones keep "Keep Engine"). By default Outlook doesn't remind for those, to avoid double popups; that
  can be switched on in **Outlook settings…** (handy for reminders on the phone).
- Every appointment in **all** Outlook calendars (every account and data file, including
  iCloud calendars added by iCloud for Windows) in the coming
  60 days (adjustable) becomes a note with a reminder, labelled #Outlook, in All notes (or on
  the desktop, if you choose). In **Outlook settings… > Find my calendars** you can untick
  calendars you don't want, such as holidays or birthdays. New reminders made in Underlay Notes
  go to Outlook's main calendar (or the first calendar you kept). The popup comes at the
  time Outlook's own reminder is set for.
- Changes go both ways: title, text, time and repeat. If both sides changed, the newest wins.
- Deleted in Outlook: the reminder disappears from the note (Outlook-made notes are removed).
- Deleted in Underlay Notes: it asks whether to delete the appointment in Outlook too. Deleted
  appointments go to Outlook's Deleted Items, so they can be recovered.
- Meetings with other people are never changed from Underlay Notes.
- Syncs at start, every 5 minutes, a few seconds after a change, and with **Sync now**.
- Outlook doesn't have to be open. If it's closed, Underlay Notes starts it in the background (no
  window) and gives it time to start up. The 5-minute sync does that at most every 30 minutes;
  **Sync now** and changes made in Underlay Notes always go straight away. Add-ins such as iCloud
  only bring in changes from the phone while Outlook runs, so open Outlook now and then.
- If Outlook doesn't answer, the automatic sync tries again quietly and only shows a message after
  three failures in a row. **Sync now** always says what went wrong, with Outlook's error code.
- Only appointments still to come are brought in; repeating ones show their next occurrence.
  Once an Outlook appointment is over, its note disappears (only in Underlay Notes, never in
  Outlook), unless you kept it: on the desktop, pinned, or changed in Underlay Notes.

The new Outlook app and Outlook.com aren't supported yet (they would need a Microsoft
sign-in from Underlay Notes).

## Google Calendar sync (tray > Calendar sync > Google Calendar)

Works like the Outlook sync, with Google Calendar on the other side. Tray menu > **Calendar sync** >
**Google Calendar**, then **Google Calendar settings…**.

- Reminders made in Underlay Notes become events in the calendar you pick under **New reminders
  go to** (your main calendar unless you choose another one you can edit). Google doesn't remind
  for those by default, to avoid double popups; tick **Let Google Calendar remind me too** to
  also get them on your phone.
- Events in the calendars you tick under **Find my calendars** (only your main calendar until you
  pick others) in the coming 60 days (adjustable) become notes with a reminder, labelled
  #Google Calendar, in All notes. Tick **Put new Google appointments on the desktop** to get
  them on the desktop instead. The popup comes at the time of the event's own Google reminder.
- Changes go both ways: title, text, time and repeat. If both sides changed, the newest wins.
- Repeating events show up once, at their next occurrence. Changing the time in Underlay Notes moves
  the whole series. Repeats Underlay Notes doesn't have (every 2 weeks, ending after 5 times) still
  come in; the note just doesn't repeat by itself.
- Deleted in Google: the reminder disappears from the note (Google-made notes are removed).
- Deleted in Underlay Notes: it asks whether to delete the event in Google too. Deleted events go
  to Google Calendar's bin for 30 days.
- Events with guests, events someone else organised, and read-only calendars (like holidays)
  are never changed from Underlay Notes.
- Syncs at start, every 5 minutes, a few seconds after a change, and with **Sync now**.
- Notes linked to another calendar (after switching) are left alone, and switching back picks them up again.

### Without a built-in key: your own Google key

A build with `client_google.json` next to `build.bat` (see **Sign-in keys** below) signs in
right away. Without it, Google only lets the app in with your own OAuth client. Making one is free,
takes about 10 minutes, and is only for you:

1. Go to [console.cloud.google.com](https://console.cloud.google.com) and sign in.
2. Make a new project (any name, for example "Underlay Notes").
3. **APIs & Services > Library**: search **Google Calendar API** and click **Enable**.
4. **Google Auth Platform** (the OAuth consent screen): **Get started**. App name "Underlay Notes",
   your own address as support and contact address, audience **External**.
5. **Audience**: click **Publish app**, so the status is **In production**. If it stays on
   "Testing", Google signs Underlay Notes out every 7 days. For your own use you don't need
   Google's verification.
6. **Clients > Create client**: type **Desktop app**, name "Underlay Notes". Download the JSON file.
7. In Underlay Notes: **Google Calendar settings… > Choose client file…**, pick that JSON file, then
   **Sign in with Google**. The browser opens Google's page.
8. Google shows "Google hasn't verified this app". That's expected for your own app: click
   **Advanced > Go to Underlay Notes (unsafe)** and allow both calendar permissions.
9. Back in Underlay Notes, click **Find my calendars**, tick the ones you want, pick where new
   reminders go, and close the window. The first sync starts right away.

What Underlay Notes asks Google for: "see and edit events on all your calendars" and "see the list
of your calendars". Nothing else: no mail, no contacts, no Drive.

## Outlook.com / Microsoft 365 sync (tray > Calendar sync > Outlook.com / Microsoft 365)

For Outlook.com accounts, Microsoft 365 (work or school), and the new Outlook app, which keeps
its calendar online. Same rules as the Google sync: two-way, calendars to choose with **Find my
calendars**, **New reminders go to**, meetings with guests and read-only calendars are never
changed. **Calendar settings… > Sign in with Microsoft** opens Microsoft's page in the browser.

- Needs the app's Microsoft key in the build (`client_microsoft.txt`, see **Sign-in keys**).
- Connects only to login.microsoftonline.com and graph.microsoft.com, only while the sync is on.
  Asks for "read and write your calendars", "sign you in" and "keep access" (so it keeps
  syncing without asking every hour). Nothing else: no mail, no files.
- Times are sent in the PC's Windows time zone, so repeating appointments keep their time
  across summer and winter time.
- Deleted appointments go to Deleted Items in Outlook.

## Proton and other calendar links (view only)

Proton Calendar doesn't let other apps change the calendar, but it can share it as a secret
link. Tray > **Calendar sync** > **Proton or another calendar link**, then **Calendar settings…**:
paste the link (in Proton: ⋮ next to the calendar > Share > Share with anyone > Full view >
Create link) and tick **Bring in the appointments from this link**.

- Appointments come in as notes and follow changes made in Proton (Proton refreshes the link
  every few hours, so changes can take that long).
- One way only: reminders made in Underlay Notes stay in Underlay Notes, and deleting a note
  never touches the calendar.
- Works with any secret iCal (.ics) link: iCloud, Outlook.com, Google, Nextcloud…
- Only https links (webcal:// is read as https://). The link is stored encrypted like your notes.

## Importing Google Keep

1. Go to takeout.google.com, click "Deselect all", tick only **Keep**, and export.
2. Download the zip.
3. In Underlay Notes: tray icon > **Import from Google Keep…** > pick the zip (or the unzipped `Keep` folder).

What happens:
- Titles, text, checklists (with ticks), colours, pinned state, labels, dates and images come in.
- Trashed notes are skipped. If there are archived notes, it asks whether to import them.
- Pinned notes are laid out on the desktop; all others go into **All notes**.
- Importing the same export again adds nothing (no duplicates).
- A summary shows what was imported and what was skipped and why, plus a Windows notification.

The app never connects to Google. It only reads the file you pick.

## Where your data lives

- `%APPDATA%\UnderlayNotes\notes.dat`: all notes, encrypted with Windows DPAPI.
- `%APPDATA%\UnderlayNotes\images\`: imported images, each encrypted.
- `%APPDATA%\UnderlayNotes\backups\`: automatic backups (one per hour while running, last 30 kept).
  If `notes.dat` is ever damaged, the newest readable backup is loaded automatically.
- `%LOCALAPPDATA%\UnderlayNotes\errors.log`: errors only, never note contents.

Only your Windows user account can decrypt the files. Copying them to another PC or user
account will not work (that is the point). The XML backups below are what you take to a new PC.

## XML backups (e.g. to a Google Drive folder)

Tray icon > **Backup**:

- **Automatic daily backup**: once a day, and again when you quit Keep Engine, it writes
  `UnderlayNotes-backup-YYYY-MM-DD.xml` to the backup folder. The newest 30 are kept; older
  `UnderlayNotes-backup-…` (and old `KeepEngine-backup-…`) files are removed. Nothing else in the folder is ever touched.
- The default folder is **Archief** on your desktop. On a PC that has that folder, automatic
  backups are on by themselves; on a PC without it (your dad's) they stay off until switched on.
  **Choose backup folder…** picks another folder and makes a backup there straight away.
- **Written safely**: the backup is built in memory and read back to check every note comes out
  the same, then written under a temporary name (`~UnderlayNotes-backup-….xml.tmp`), flushed to disk,
  read back and compared, and only then renamed to its real name. A synced folder never gets a
  half or broken backup, and a failed backup never changes the last good one.
- If the folder can't be reached, you get one message, the menu shows "Last backup failed", and
  it tries again every half hour.
- Each file holds every note (title, text, checklist, colour, labels, position, reminder), the
  images, and the settings **without** sign-in tokens or secrets. It is plain readable XML, so
  anyone who can open the folder can read your notes.
- **Restore backup…** replaces all notes with the ones in a backup (plus appearance and snapping).
  First it saves your current notes as `UnderlayNotes-before-restore-….xml` in the same folder, so
  you can always go back. Calendar sign-ins and settings stay as they are.

## Daily Bible story

Tray icon > **Bible story**. One blue note on the desktop gets a new uplifting Bible story three
times a day: in the morning (08:00), the afternoon (13:00) and the evening (19:00).

- Morning stories are about hope and new beginnings, afternoon stories about strength and
  kindness, evening stories about rest and trust. 90 of each, retold in plain Dutch, with the
  Bible reference at the bottom. They are built into the app, so no internet is needed.
- Every day moves one story further, so you get four months without a repeat.
- **Another story** (also in the note's ⋯ menu) gives a different one right away.
- **Times and notification…** changes the three times and turns the small notification off.
- Off until you switch it on. If it was on in Keep Engine 1.9, it stays on with the same note.
- Delete the note and it comes back with the next story. Hide it (⋯ > Hide from desktop) and
  it stays hidden, but **Show the story** brings it back. Turn the feature off and the note stays,
  it just doesn't change any more.
- Anything you type in that note is replaced by the next story. A new story always starts at the top.

## Installer, updates and signing

### Sign-in keys (Google and Microsoft)

So people don't need their own Google or Microsoft key, the app ships with yours. Put these
files next to `build.bat`; the build bundles them (they are not in the code):

- `client_google.json`: your Google OAuth client file (type **Desktop app**), the one you
  already use. In Google Cloud Console, also set the app name on the consent screen to
  "Underlay Notes", and the homepage, privacy and terms links to the new website. For the public
  (more than 100 people, and no "unverified app" warning) Google wants a verification review of
  the calendar permission: Google Auth Platform > Verification centre. They ask for the website,
  the privacy policy (it already contains the "Limited Use" text Google requires) and a short
  video of the sign-in and of what the app does with the calendar.
- `client_microsoft.txt`: one line with the **Application (client) ID** of an app registered at
  [entra.microsoft.com](https://entra.microsoft.com) (free, with any Microsoft account):
  App registrations > New registration. Name "Underlay Notes". Supported account types:
  **Accounts in any organizational directory and personal Microsoft accounts**. Redirect URI:
  platform **Public client/native (mobile & desktop)**, address `http://localhost`. Then:
  Authentication > **Allow public client flows: Yes**. API permissions: Microsoft Graph,
  delegated: `Calendars.ReadWrite`, `User.Read`, `offline_access`. No secret is needed. For
  work and school accounts, Microsoft prefers a verified publisher (Branding & properties).

For desktop apps neither key is a secret (both companies say so): it only says which app asks.
Every person still signs in and approves access themselves.

### Code signing

Without a signature Windows SmartScreen and Smart App Control warn or block the download. With
a code signing certificate (from a certificate authority; it comes on a hardware key or as cloud
signing that shows up in Windows' certificate store):

1. Optional: install the Windows SDK's **Signing Tools for Desktop Apps** (for `signtool.exe`).
   Without it, `build.bat` uses `sign.ps1`, which signs with Windows PowerShell's built-in signer.
2. Find the certificate's thumbprint (certmgr.msc > Personal > Certificates > the certificate >
   Details > Thumbprint).
3. Put it in `signing-thumbprint.txt` next to `build.bat` (or the environment variable
   `UNDERLAY_SIGN_THUMBPRINT`). `UNDERLAY_SIGN_TIMESTAMP` changes the timestamp server
   (default DigiCert's).

`build.bat` then signs the exe, the installer and the uninstaller. If only the installer step
fails (antivirus can briefly lock the new setup file), run `make-installer.bat`: it rebuilds just
the installer from the signed exe and retries. Once copies are signed, the
updater only runs an update that carries a valid Windows signature as well.

### Installer

Install [Inno Setup 6](https://jrsoftware.org/isinfo.php) and run `build.bat`. The script is
`installer\UnderlayNotes.iss`. The installer:

- installs for the current user only, without administrator rights, in
  `%LOCALAPPDATA%\Programs\Underlay Notes`, with a Start menu entry (desktop icon optional);
- speaks English, Dutch, French and German;
- never touches notes (they're in `%APPDATA%\UnderlayNotes`). Uninstalling asks whether to
  delete them too; the default is No;
- refuses to replace the app while it runs, and asks to close it first.

### Updates

The app looks once a day at the newest release on GitHub (`entropical86/underlay-notes`,
set in `keep_engine/updater.py`). A newer version shows a notification and **Update to …** in
the tray. **Update now** downloads the installer, checks it against the `.sha256` file of the
release (and its signature, once you sign), starts it quietly and quits; the installer waits,
updates, and starts the app again. Copies not installed with the installer only open the
release page. Tray > **Updates** has **Check for updates now** and the on/off switch.

To publish an update: raise `__version__` in `keep_engine/__init__.py`, run `build.bat`, and
make a GitHub release with tag `v<version>` (for example `v2.0.1`). Attach
`UnderlayNotes-Setup-<version>.exe` and `UnderlayNotes-Setup-<version>.exe.sha256` from `dist`.
The release text is shown in the update window.

### Website

`docs/` is a static site. In the repository settings choose Pages >
Deploy from a branch > main > /docs. It appears at https://entropical86.github.io/underlay-notes/.

## Security summary

- No accounts, no telemetry. Classic Outlook sync talks only to the Outlook program on the same
  PC. The app goes online only for what is switched on, always over HTTPS:
  - Google Calendar sync: accounts.google.com, oauth2.googleapis.com, www.googleapis.com.
  - Microsoft sync: login.microsoftonline.com, graph.microsoft.com.
  - A calendar link: the address in the link (https only).
  - Update checks: api.github.com and GitHub's download addresses (redirects elsewhere are
    refused). Downloads are checked against the release's SHA-256 and, for signed copies, the
    Windows signature before anything runs.
- Google and Microsoft sign-in use the standard flow for desktop apps (PKCE, a one-time listener
  on 127.0.0.1 that checks a random state value). Sign-in tokens and calendar links are stored in
  notes.dat, encrypted with DPAPI like your notes. The error log never contains tokens, links or
  event texts.
- DPAPI encryption bound to your Windows user, with app-specific entropy.
- The Takeout zip is never extracted to disk. Files are read in memory with size caps, names
  with `..`, drive letters or symlinks are rejected, and only real images (checked by their
  first bytes, not the extension) are kept.
- Note text is always plain text. Imported HTML is stripped, never rendered.
- Runs as a normal user. "Start with Windows" uses the per-user Run key, no admin needed.
- Dependencies pinned (PySide6, pywin32 for Outlook, icalendar and its helpers for calendar links,
  tzdata for time zones); build tools pinned too, and all checked by pip-audit.

## Checklist for the first run on Windows

The layering code was tested against a simulated window manager, not a real desktop, so
please check these once:

1. Open a few apps over the notes: the apps must cover the notes.
2. Click into a note and type: the note must not jump over the apps.
3. Press Win+D: notes stay visible. Click an app on the taskbar: notes go back behind it.
4. With a Wallpaper Engine wallpaper running: notes sit on top of the wallpaper. Switch
   wallpapers, then quit and restart Wallpaper Engine: notes stay visible.
5. Restart Explorer (Task Manager > Windows Explorer > Restart): notes and tray icon come back.
6. Sleep the PC and wake it, and plug a monitor in or out.
7. Notes don't appear in Alt+Tab or the taskbar.
8. Appearance > Aero glass and Context menu glass: the wallpaper should look blurred behind the
   note. Drag a glass note around to see if it feels smooth.
9. Reminders: set one for 2 minutes from now with a sound. The popup and sound should come,
   and Snooze / Done should work. Quit Keep Engine, wait past a reminder, start it again: it
   should pop up as missed.
10. Outlook (on the PC with classic Outlook): turn on sync, make a reminder in Keep Engine for
    tomorrow 14:30 and press Sync now. **Check that Outlook shows it at exactly 14:30** (not an
    hour or two off). Then move it in Outlook to 15:00, Sync now, and check the note follows.
    Also check that an existing Outlook appointment shows up in All notes with the right time.
    Outlook may ask once whether Keep Engine may access it; allow it.
    If nothing shows up: Outlook settings > **Copy diagnosis**, paste the report in a message.

If something misbehaves, note which step and what you saw. `errors.log` may help too.

## Project layout

```
keep_engine/
  app.py           controller: tray, saving, desktop layer timer, import flow
  note_window.py   one note window
  library.py       All notes window
  appearance.py    Appearance window with live preview
  theme.py         themes, presets, palette and card painting
  reminders.py     reminder times, repeats, snooze (no Qt widgets, tested)
  reminder_ui.py   reminder window, alert popup, Outlook settings window
  google_sync.py   Google sign-in and Calendar API (stdlib HTTPS); reuses the sync rules
  google_ui.py     Google Calendar settings window
  graph_sync.py    Outlook.com / Microsoft 365: sign-in and Microsoft Graph (stdlib HTTPS)
  ics_sync.py      Proton and other calendar links, view only (icalendar)
  web_ui.py        settings windows for Microsoft and calendar links
  oauth_clients.py the app's own Google / Microsoft keys, bundled by build.bat
  setup_ui.py      first-start setup and Getting started tips
  updater.py       update check, download, checksum and signature check, installer start
  migrate.py       first start after Keep Engine: copy data, move Start with Windows
  sounds.py        built-in sounds (made in code), Windows sounds, volume
  outlook_sync.py  two-way sync rules (tested with a fake Outlook) + the Outlook connection
  i18n.py          translations; i18n_nl.py, i18n_fr.py, i18n_de.py hold Dutch, French, German
  winlayer.py      Win32 bottom-layer and Show Desktop handling (ctypes)
  keep_import.py   Google Keep Takeout import (no Qt, fully tested)
  storage.py       encrypted store, atomic writes, backups
  xml_backup.py    readable XML backups: build, verify, safe write, restore
  bible.py         daily Bible story: which story when; bible_morning/afternoon/evening.py hold them
  dpapi.py         Windows DPAPI via ctypes
  model.py         note data and colours
tests/             pytest tests (import, storage, themes, reminders, Outlook sync rules,
                   Google and Microsoft sync against fakes, calendar links, updater against a
                   fake GitHub, setup, translations, simulated window layering and glass,
                   note positions, scroll memory, moving over from Keep Engine, Quit)
installer/         UnderlayNotes.iss, the Inno Setup script
docs/              the product website (GitHub Pages)
```
