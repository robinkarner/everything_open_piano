# Everything Open Piano

![The player waits for the right keys and shows the finger numbers](docs/demo.gif)

**Turns any piano recording into falling notes with automatic finger numbers for both hands, and waits until you hit the right key.**

Runs on your own PC. No account, no subscription.

![License AGPL-3.0](https://img.shields.io/badge/License-AGPL--3.0-4db6e2) ![Python 3.12](https://img.shields.io/badge/Python-3.12-57c785) ![Status: early version](https://img.shields.io/badge/Status-early%20version-f6d860)

## How it works

![From song to piano practice: record a song or open a file, find the notes, separate the hands, plan the fingers, play along](docs/system.png)

## Start in three steps

You need Windows, Chrome and a MIDI keyboard with at least 61 keys. An NVIDIA card is optional.

1. [Download the ZIP](https://github.com/robinkarner/everything_open_piano/archive/refs/heads/main.zip) and unpack it.
2. Double-click `start.bat`. The first time it sets everything up, which takes a few minutes and several GB with an NVIDIA card. If Python is missing, it offers to install it.
3. Connect your keyboard, allow MIDI in the browser and press **Start**. A demo song is ready.

After that, `start.bat` simply starts the player. On Linux and macOS, use `./start.sh` instead.

**Your own songs:** click **Record song**, choose a browser tab and play the song there. Recording stops by itself at the end. Or drop in a file: MP3, WAV, M4A, FLAC, OGG or MIDI.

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
| Play along | stable | it checks the key, not rhythm or touch | also practice without the player |

**Where the numbers come from:** synthetic recordings with known notes, and sheet music editions of classical pieces. Expect real recordings to do somewhat worse.

**Tested on:** Windows 11 with Chrome, an RTX 4070 SUPER and an Arturia KeyLab 61. An earlier version also ran on Linux without a graphics card. macOS is untested. Does it work for you, or not? Please [open an issue](https://github.com/robinkarner/everything_open_piano/issues).

## What the player can do

- Wait for you: right hand, left hand or both. The other hand plays along.
- Tempo from 25 to 120%, loops, transposing, grand piano or soft sound
- Correct fingers and hands with a click
- Fix recordings that are out of tune, and move notes outside 61 keys by octaves
- Save everything as a MIDI file

## Questions

**Do I need a graphics card?** No. A three-minute recording took about 10 seconds on an RTX 4070 SUPER, and 84 seconds on a small machine without a graphics card (2 virtual cores, Intel Xeon, 2.3 GHz). Recording from a tab takes as long as the song itself.

**Can I paste a link?** Not out of the box. This project downloads nothing from music or video platforms. For your own sources, add a file `local_source.py` with a function `fetch(url, folder)` that returns an audio file and a title.

**Does it work without a MIDI keyboard?** Not for real practice. To try it out, use the keys A to K on your PC keyboard.

**Is it safe to put online?** No. It has no login and only listens on your own PC. Please keep it that way.

## Legal

Only use songs you are allowed to use for this, and do not share other people's pieces, or notes made from them, without permission. Whether you may record a song depends on the law in your country and on the platform's terms.

The code is licensed under [AGPL-3.0](LICENSE), © 2026 Robin Karner. It was made with the help of AI. The models and sounds come from others and have their own terms, some for non-commercial use only: [THIRD_PARTY.md](THIRD_PARTY.md).
