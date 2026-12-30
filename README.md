# Everything Open Piano

![The player waits for the right keys and shows the finger numbers](docs/demo.gif)

**Turns any piano recording into falling notes and sheet music with automatic finger numbers for both hands, and waits until you hit the right key. On a MIDI keyboard, or on a real piano through the microphone.**

Runs on your own PC. No account, no subscription.

![License AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-4db6e2) ![Python 3.12](https://img.shields.io/badge/Python-3.12-57c785) ![Status: early version](https://img.shields.io/badge/Status-early%20version-f6d860)

## How it works

![From song to piano practice: record a song or open a file, find the notes, separate the hands, plan the fingers, play along](docs/system.png)

## Start in three steps

You need Windows, Chrome and either a MIDI keyboard or a piano and a microphone. An NVIDIA card is optional.

1. [Download the ZIP](https://github.com/robinkarner/everything_open_piano/archive/refs/heads/main.zip) and unpack it.
2. Double-click `start.bat`. The first time it sets everything up, which takes a few minutes and several GB with an NVIDIA card. If Python is missing, it offers to install it.
3. Connect your keyboard and allow MIDI in the browser, or click the button at the top right and choose **Microphone**. Then pick the demo song and press play.

After that, `start.bat` simply starts the player. On Linux and macOS, use `./start.sh` instead.

**Your own songs:** click **Record a song**, choose a browser tab and play the song there. Recording stops by itself at the end. Or drop in a file: MP3, WAV, M4A, FLAC, OGG, MIDI, or MusicXML from MuseScore and similar programs.

**How clear was it?** After each recording you get a short report: how much of the sound is really piano, whether there is noise, and what to do about it. If a file does not work, the player says why.
![The start page with your last song, pieces and exercises](docs/home.png)

**No song at hand?** The start page has 14 public domain pieces from Petzold to Joplin, and 30 exercises: scales, arpeggios, chord progressions and warm-ups, with the usual textbook finger numbers. It remembers your best result.

**New to sheet music?** **Read music** in the menu has ten small steps, each with something to play. In the player, the question mark next to the sheet explains every sign you click.

## Sheet music

![The sheet music view with finger numbers](docs/sheet.png)

**Notes**, **Sheet** and **Fingers** at the top switch each part on and off. The sheet runs sideways in one line or downwards line by line, fills the whole height if you like, and you can drag its edge and change its size. The notes light up as you play, and a click on a printed note corrects its finger or hand. **Save sheet music** in the settings gives you a MusicXML file for MuseScore and similar programs.

Pieces from the library and clean MIDI files have exact bars and rhythm. A recording has no bar lines, so there the sheet is a **draft** with estimated beats and key. If the bars look shifted, set the beats per bar in the settings.

## Smart repeat

The player listens to how a passage went and brings the hard ones back, without cutting you off in the middle.

- **Whole passages, never snippets.** It decides at the end of four bars or more, and repeats them with one bar of run-up.
- **Slips are fine.** Only several mistakes or real stops bring a passage back. Playing slowly or taking a break is not a mistake, and neither is brushing the key next to the right one.
- **Every repeat helps in a new way:** a little slower, then the weaker hand alone, then both hands together.
- **It always goes on.** After three repeats you move on, even if it was not perfect, and you can skip at any time.
- **Professionals are left alone.** If you play ahead of the tempo, the song follows you.

Strictness, passage length and number of repeats are in the settings, and you can switch it off. Press **R** to repeat a passage yourself, or drag across the timeline to loop any part.

This was tested with simulated players, from nearly flawless to someone who hits twelve wrong keys before every right one. With real beginners and professionals it is still untested, so [your experience](https://github.com/robinkarner/everything_open_piano/issues) helps. In recordings the bars are estimated, so passages may start in odd places.

## Playing with a microphone

Click the button at the top right, choose **Microphone** and allow it in the browser. The player listens for the keys it is waiting for. Nothing is recorded or sent anywhere.

The small bars in the button show how well it hears you. Click it for details: it says when the piano is too quiet, the room is too loud, or the sound is distorted.

| Measured with generated piano sound | Quiet room | People talking, fingers tapping | A piano sound it had never heard |
| --- | --- | --- | --- |
| Right key, chord or repeated key accepted | 126 of 128 | 126 of 128 | 122 of 128 |
| Wrong key ignored | 189 of 192 | 182 of 192 | 183 of 192 |
| Typical reaction | 0.07 s | 0.07 s | 0.08 s |

- **Not yet tested with a real piano in a real room.** Expect it to do worse there, and please [tell me](https://github.com/robinkarner/everything_open_piano/issues) how it goes.
- The most common mistake: it accepts a key when you play the same note one octave lower.
- It cannot count wrong keys, so there is no percentage at the end, and smart repeat only notices where you stop. A MIDI keyboard is more exact.
- The other hand stays silent so the microphone does not mistake it for you. With headphones, switch on **I use headphones** in the settings.

## Bring your own source

This project downloads nothing from music or video platforms. It has two open doors for audio that you already have or may use:

- **The folder `import/`.** Any program that can save an MP3, WAV or MIDI file can put it there. It shows up on the start page, and one click turns it into practice material.
- **A file `local_source.py`** next to `server.py` with a function `fetch(url, folder)` that returns an audio file and a title. The start page then shows a field for links. What happens inside is up to you.

Good places for music you may use: [Musopen](https://musopen.org), [IMSLP](https://imslp.org), the [Internet Archive](https://archive.org/details/audio) and [Mutopia](https://www.mutopiaproject.org). Check the license of each recording, and remember that an old piece can still have a protected recording.

## Which songs work?

Look for a **piano cover** of your song. The more other instruments play, the more wrong notes you get.

| | Song | Piano notes found | Wrong or extra notes |
| --- | --- | --- | --- |
| ✅ | Solo piano, even fast, with lots of reverb or out of tune | 98% | about 1% |
| ✅ | Piano with quiet strings | 98% | about 1% |
| ⚠️ | Piano with vocals or drums | 98% | about 1%, but the **vocal melody is missing** |
| ⚠️ | Full pop mix, piano in the background | 89% | about 4%, accompaniment only |
| ⚠️ | Piano and strings equally loud | 98% | 17% |
| ⚠️ | Piano and guitar equally loud | 87% | 30% |
| ❌ | Songs without piano | – | Nothing or nonsense |

It writes down the piano it hears. It does not turn a pop song into a new piano arrangement.

## How reliable is each step?

| Step | State | What can go wrong | What you can do |
| --- | --- | --- | --- |
| Record a song | stable in Chrome | ads or talking end up in the recording | start the song only when it really begins |
| Find the notes | stable for solo piano | other instruments cause wrong notes | use a pure piano cover |
| Separate the hands | mostly right: 97% in ballads, 89% in classical music, 76% in the worst piece | hands that play close together or cross | click a note and give it to the other hand, or set a fixed split key |
| Plan the fingers | useful suggestion, all 150 checked chords were playable | some transitions are awkward, no teacher has reviewed them | click a note and pin a finger, the rest is planned again |
| Engrave the sheet music | exact for the library and clean MIDI files, a draft for recordings | recordings: shifted bars, odd rhythm | set the beats per bar, or finish it in MuseScore |
| Play along | stable with MIDI, new with a microphone | it checks the key, not rhythm or touch | also practice without the player |

**Where the numbers come from:** synthetic recordings with known notes, and sheet music editions of classical pieces. Expect real recordings to do somewhat worse.

The percentage in the report after a recording is something else: it says how much of the sound the found notes explain, not how many notes are right. In a check, twelve real solo recordings got 89 to 98, generated piano with equally loud strings or singing 47 to 91, and sounds without a piano at most 11. So a high number is a good sign, but no proof.

**Tested on:** Windows 11 with Chrome, an RTX 4070 SUPER and an Arturia KeyLab 61. An earlier version also ran on Linux without a graphics card. macOS is untested. Does it work for you, or not? Please [open an issue](https://github.com/robinkarner/everything_open_piano/issues).

## What the player can do

- Wait for you: right hand, left hand or both. The other hand plays along.
- Falling notes, sheet music, or both together, with or without finger numbers
- Tempo from 25 to 120%, loops by dragging across the timeline, transposing, grand piano or soft sound
- Correct fingers and hands with a click
- Fix recordings that are out of tune, and move notes outside your keyboard by octaves
- Keyboards with 49, 61, 73, 76 or 88 keys, a choice of MIDI device, and an octave shift
- Your songs in one place: sort, rename, export, delete
- Save everything as a MIDI file or as sheet music (MusicXML)

**Shortcuts:** Space play, Home restart, 1 and 2 set a loop, 0 removes it, R repeat this passage, N move on, V change the view, X finger numbers, C keys, M listen or practice, arrows jump, / search, Esc back.

## Questions

**Do I need a graphics card?** No. A three-minute recording took about 10 seconds on an RTX 4070 SUPER, and 84 seconds on a small machine without a graphics card (2 virtual cores, Intel Xeon, 2.3 GHz). Recording from a tab takes as long as the song itself.

**Can I paste a link?** Not out of the box, see [Bring your own source](#bring-your-own-source).

**Does it work without a MIDI keyboard?** Yes, with a piano and a [microphone](#playing-with-a-microphone). Just to try it out, use the keys A to K on your PC keyboard.

**Is it safe to put online?** No. It has no login and only listens on your own PC. Please keep it that way.

## Legal

Only use songs you are allowed to use for this, and do not share other people's pieces, or notes made from them, without permission. Whether you may record a song depends on the law in your country and on the platform's terms.

The code is licensed under [AGPL-3.0](LICENSE), © 2026 Robin Karner. It was made with the help of AI. The models and sounds come from others and have their own terms, some for non-commercial use only: [THIRD_PARTY.md](THIRD_PARTY.md).
