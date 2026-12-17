# Prompts I used, in order

These are close to what I typed to Claude Code while building the frame over a weekend, cleaned up so you can copy them. Replace the `<...>` parts with your own. Change the numbers (60 photos, 11:30 pm, 8 am) to suit you. Each prompt built on the one before it, so try them in order in one Claude Code session.

## 1. Photos on the TV

> I have a Raspberry Pi 3 on my network. Log in over SSH (set up key-based login), find the photos in `<folder on my external drive>`, and show them as a slideshow on the Samsung TV connected to the Pi by HDMI. Every photo must fill the full 16:9 screen, with no black bars.

## 2. Pick the best photos

> Go through this folder of photos. Drop near-duplicates (keep the sharpest of each burst) and dark or blurry shots. Make contact sheets, look at them, and pick the best 60, landscape preferred. Run a sharpness check and swap in a better photo for any weak one.

## 3. Captions and a slow zoom

> Add a caption to each photo: a short title, one plain sentence about what is in it, the place and the date. Put it bottom-left on a soft dark fade so it is easy to read. Identify the animal. Add a slow zoom on the photo while the caption stays still.

Read the captions yourself. Claude writes confident captions even when it is wrong.

## 4. Photos with no GPS

> These photos have no GPS tag. Read my trip itinerary, match each day of the trip to its place, and use that in the caption. Check the camera's clock against the real time zone, and correct the timestamps if they are shifted.

## 5. A clock that stays readable

> Add a small clock in the top-right corner of the TV: date, hour and minute only, in bold white text with no shadow or dark box. When you prepare each photo, work out whether the area behind the clock is light or dark and save that, so the Pi can switch the clock between white and black text.

## 6. A title card for each album

> When an album starts, show a black screen with the album title, the date range right below it, and a thin line that draws itself. Keep it easy to read, then start the photos.

## 7. A phone remote (a web app on your home Wi-Fi)

> Build a small web app that the Pi serves on my home Wi-Fi, usable from my phone and protected by a PIN. It should list albums with cover and name, and have skip, pause, volume and TV on/off. When I open the album list, show a full-screen gallery on the TV that follows the album I scroll to.

Keep it on your home network. Do not put it on the internet. See `SECURITY.md`.

## 8. Sleep at night, wake in the morning

> Can the Pi put the TV to sleep at 11:30 pm and wake it at 8 am over HDMI (CEC)? Try turning it off now, then back on. If that works, add a schedule and an on/off button to the web app.

## 9. Add a new album later

Resume the old Claude Code session, so it still remembers how everything works, and say:

> Here are my photos from `<trip folder>`. Sort them, find the best, write the titles, create an album and add it to the Pi. The Pi may be asleep, so wake it first.

## 10. When something stutters

> 1080p stutters on the Pi. Read its logs and tell me what you see. I have swapped in a thicker cable and a different power adapter. Try 720p and tell me which plays better.

In my case 720p played smoothly, so it is my default.
