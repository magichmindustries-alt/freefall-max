<p align="center"><img src="docs/images/banner.png" alt="Freefall Max: say it, your PC does it" width="100%"></p>

Freefall Max is a voice assistant for Windows that uses your computer for you. You talk, or whisper, and it moves its own mouse and keyboard to do what you asked. The AI models run on your own PC.

It is built on [Freefall](https://github.com/walidboulanouar/freefall) (MIT licence), with a Windows app, instant voice commands and game controls added.

## What you can say

<p align="center"><img src="docs/images/say.png" alt="Examples of things to say, for apps, the web, email, files, Minecraft and questions" width="100%"></p>

## What it does

- **Always listening.** No button to hold. It also hears quiet speech and whispers, and reads its answers aloud.
- **Its own cursor.** A second, animated cursor flies to where it is working.
- **Fast.** Many everyday requests are handled by rules without asking an AI model.
- **Careful.** It asks before sending an email, paying, or deleting something for good. If what you ask for isn't on the screen, it says so.
- **Apps, web, email and files.** Open and close things, search, fill in text, sort out emails and files.
- **Long requests.** Say several things in one go: "open the email from Dana, reply that I'll come at five, then delete the one from the shop". It does them one after the other.
- **Checks its work.** After many steps it looks whether it really happened: the video is at 720p, the tab came to the front, the folder is there. If not, it tries once more, and then tells you honestly.
- **Slide shows.** "Make a five slide presentation about volcanoes" writes it in PowerPoint. Google Slides is there too, but not tried yet.
- **Terminal commands.** "Open PowerShell and go to my documents folder". Commands that change something wait until you say "run it", and deleting ones are never run.
- **Simple 3D models.** "Make a 3D model of a red house and two trees", then "make the house taller", "add a dog", "download it". It knows about 50 things and shows them in the OpenSCAD web page.
- **Dictation.** Say "start dictation" and talk. Say "stop" when you're done.
- **Minecraft and Roblox.** Walk, look around, mine, build and use your inventory by voice.
- **Private.** Speech and screenshots go to models running on your computer through Ollama. Web pages you ask it to open are ordinary web traffic.

<p align="center"><img src="docs/images/cursor.png" alt="The assistant's cursor flying out to a spot and clicking, on a light and a dark page" width="80%"></p>

## Setup

### 1. What you need

- Windows 11 (Windows 10 has not been tried)
- A graphics card with about 8 GB of free memory
- [Python](https://www.python.org/downloads/) 3.11 or newer
- [Rust](https://rustup.rs/), with the Visual Studio C++ Build Tools it asks for
- [Ollama](https://ollama.com/download)
- [Git](https://git-scm.com/download/win)
- A microphone (a headset works best)

### 2. Get the two models

```powershell
ollama pull qwen3.5:4b
ollama pull lfm3-omni:2b
```

`qwen3.5:4b` reads the screen and decides what to do. `lfm3-omni:2b` hears you and speaks.

### 3. Download and build

Run these one at a time in PowerShell:

```powershell
git clone https://github.com/magichmindustries-alt/freefall-max
cd freefall-max
python -m venv .venv
.venv\Scripts\pip install -e .
cd clients
cargo build --release --locked -p freefall-windows-gui
cd ..
```

### 4. Start it

```powershell
powershell -ExecutionPolicy Bypass -File clients\windows\scripts\freefall-app.ps1
```

The first start takes a minute or two while the models load. When the orb appears at the top of your screen, start talking.

### 5. Start it when you sign in (optional)

```powershell
powershell -ExecutionPolicy Bypass -File clients\windows\scripts\freefall-startup.ps1
```

To turn that off, run the same line with `-Remove` on the end.

## Using it

| To do this | Do this |
|---|---|
| Stop what it's doing | Say "stop", tap the orb, or press Esc twice |
| Quit | Right-click the orb, then **Quit Freefall** |
| Ask something | Just ask: "what is 12 times 7?" |
| Read a long page | "Scroll down slowly", then "faster", "slower" or "stop" |
| Pick one of several buttons | Say "click copy". When there are several it numbers them: say "two" |
| Play Minecraft | Have the game in front, then say "walk forward", "look left", "mine", "open inventory" |

## How it works

```mermaid
flowchart LR
    A[Your voice] --> B[Speech model<br>lfm3-omni]
    B --> C{Known request?}
    C -- yes --> E[Its mouse and keyboard]
    C -- no --> D[Vision model<br>qwen3.5 reads the screen]
    D --> E
    E --> F{Email, payment or<br>permanent delete?}
    F -- yes --> G[Asks you first]
    F -- no --> H[Done]
```

## Things it may never close

Put them in the file `.freefall/keep_open.json` in your user folder, and restart Freefall:

```json
[
  {"app": "chrome", "title": "live stream", "called": "the live stream tab"}
]
```

It then refuses to close that program, window or tab, or to leave that page, whatever is asked. `title` is optional.

## Good to know

- It can get things wrong, especially with new ways of wording a request. Watch it at first.
- The models use graphics memory while it runs, which can slow games.
- With loud speakers, talk louder than the video, or use headphones.
- Some games with anti-cheat block simulated input.
- The setup steps above have not yet been tried on a second computer.

## Licence

[MIT](LICENSE). Based on Freefall by the Freefall contributors. For the original project's macOS and Linux apps, see [their repository](https://github.com/walidboulanouar/freefall).
