# What's new

## 2.1.3

- **90 more Bible stories**: 30 for the morning, the afternoon and the evening, so 360 in all and
  four months without a repeat. They take turns with the stories you haven't had yet.
- `build.bat` keeps its temporary files outside the project folder, so Google Drive can no longer
  lock them and stop the build.

## 2.1.2

- **90 new Bible stories**: 30 more for the morning, the afternoon and the evening, so 270 in all
  and three months without a repeat. The new ones come first.

## 2.1.1

- **Signed** with a code signing certificate (publisher: Nicky Van Oostveldt), so Windows shows
  who made the app. The installer, the app and the uninstaller are all signed.

## 2.1.0

- **The daily Bible story is back** (it was in Keep Engine 1.9 but missing from 2.0.0). If it was
  on, it carries on with the same note. A new story always starts at the top of the note.
- **Outlook.com and Microsoft 365** calendar sync, two-way. Also covers the new Outlook app.
- **Proton Calendar and other calendar links**, view only: paste the secret link and appointments
  come in as notes.
- **French and German**, next to English and Dutch.
- **Colour and reminder buttons** at the top of each note (on hover), with a quick colour grid.
- **First-start setup** on a new PC: language, calendar, Start with Windows, example notes.
  Tray > **Getting started…** shows the tips again.
- **Installer** (Inno Setup) and **automatic updates** from GitHub releases, checked against a
  checksum and, once the app is signed, the Windows signature.
- Code signing in `build.bat` once a certificate is set up.
- The About window now says exactly when the app goes online.

## 2.0.0

- Keep Engine is now **Underlay Notes**: one app instead of three exes. Notes and settings move
  over by themselves on the first start.
- Long notes reopen where you left them; at the end, they stay at the end when text is added.
  Hover for jump buttons to the top or the end.
