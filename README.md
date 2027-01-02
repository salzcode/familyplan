# Salzberg Weekly Plan

An 800×480 family plan for the reTerminal E1002 (6-color E Ink Spectra 6), shown through SenseCraft HMI.

**Display image:** https://raw.githubusercontent.com/salzcode/familyplan/display/plan.png

The page reads the family Google Sheet, **Salzberg Weekly Family Plan**, every time the display refreshes. To change what's shown, just edit the Sheet.

## How it reads the Sheet

- **Tab:** the first tab that has a `Child` header row. Put the current week's tab first, leftmost.
- **Days:** the day columns (`Monday` … `Friday`). Hidden columns and hidden rows are skipped.
- **Kids:** each kid's rows are the ones under their name in column A. The `Item` text (To school, Home + time, Afterschool) picks the little picture; the item name itself isn't shown. Blank, `—` and blacked-out cells are hidden.
- **Times:** a time in a cell (`6 pm`, `5:30-6`, `2:30ish`) moves to the column on the right.
- **Drivers:** the cell **color** is matched to the sheet's **Legend** row. If a cell's color isn't in the legend, the page looks for a name in the text instead (for example, "Navit"). A black cell means "not applicable". The "Needs to be figured out" color, or a `?` in the text, makes the row yellow. `NO SCHOOL` shows white text on black.
- **Family dinner** and the **Ori/Navit Night Activity** row appear in the green dinner bar.
- **Pictures:** the activity picture comes from keywords: soccer, music, guitar, dance, boxing, math, tutoring, drama/rehearsal, CLUE, swim, basketball. The dinner picture also comes from keywords: schnitzel, grill, sushi, salmon/fish, pizza, pasta, tacos, burger, Sukkot, Shabbat/holiday. Anything else gets a star or a plate.
- **Timing:** the page uses Eastern time. From 7 pm on it shows tomorrow, and on weekends it shows the next school day.

Settings are at the top of the script in `index.html`: `PEOPLE` (the badge color for each driver), `HELPERS` (other grown-ups who get a white badge), `KID_COLORS`, `TAB`, and `ROLLOVER_HOUR`.

The Sheet must stay shared as **Anyone with the link → Viewer**.

## Photos

The right side shows a photo from two shared Google Photos albums mixed together (Salz Frame Photos and a Panamobkin trip album), a different one every 5 minutes. Only photos with people in them are used (PEOPLE_ONLY in photo.py): each photo is checked once with a face finder, so someone facing away or far off may be missed. There is no preference for newer ones. Each photo is cropped around the faces in it (OpenCV face finder), keeping every face in frame with a little space above the tallest head; if no face is found it falls back to a centered crop that favors the top. To change the first album, edit ALBUM in photo.py. The second album's share link is private, so it's kept in the repository secret `PANAMOBKIN_ALBUM` (Settings → Secrets and variables → Actions); without it, only the first album is used. To show one album alone for a while, set ONLY_ALBUM and ONLY_UNTIL in photo.py (now: only Panamobkin through January 8, 2027). Videos are skipped. The render log shows how many photos each album gave.

## Shabbat

From Friday 4 pm Eastern until havdalah on Saturday, the display switches to a full-screen photo from the album (a new one every 5 minutes; landscape photos about 80% of the time because they fit the screen best, set by WIDE_SHARE_PCT in photo.py) with a "Shabbat Shalom" box: the parasha, candle lighting and havdalah. The times come from Hebcal for Atlanta; change HEBCAL_GEONAMEID in photo.py for another city, and SHABBAT_START_HOUR in index.html to change the start.

## SenseCraft HMI

The GitHub Action **Render display image** runs every 5 minutes (it restarts itself at each 5-minute mark, with a 15-minute schedule as a backup). It picks a photo, screenshots the page at 800×480, snaps it to the six colors, and publishes the result to: Overnight, from 10:30 pm to 6:30 am Eastern, it doesn't render, so the image stays the same to save the display's battery.

`https://raw.githubusercontent.com/salzcode/familyplan/display/plan.png`

In SenseCraft, the **New Canvas** design has a full-screen Image element that points at that URL. That design is assigned to Salzberg Display 1.

`week.html` is the older Tue–Fri grid. It isn't connected to the Sheet.

## Vacation mode
`mode.json` controls it. `{"vacation": true}` shows only a full-screen photo (wide photos favored, face-aware crop), with no schedule and no Shabbat box. Set it to `false` (or delete the file) to go back to the schedule. The overnight pause (10:30 pm to 6:30 am) still applies.
