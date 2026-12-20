# RYZEN: COMPLETE USER GUIDE

This guide explains the seven controls along the bottom of the Ryzen window and how to use them together. Ryzen is a desktop assistant with voice, text, files, tools and specialist agents. It is not an autonomous human or a replacement for checking important results. If a feature depends on an external service, the prompt or data may leave your computer; the relevant sections below say when.

## Start here

1. Start Ryzen and complete the first-run setup. Choose the engine/provider, add credentials only in the local settings screen when required, and select a microphone and speaker.
2. Use the command box on the right or speak naturally. Ask for an outcome, for example: “Open Notepad and write a short packing list.”
3. Read the Output Log on the right. Longer copyable drafts can open in the Writing Log in the centre; use COPY LATEST to copy the answer.
4. If Ryzen starts speaking at the wrong time, say “hold on” or press ESC / INTERRUPT. QUIT JARVIS switches to text-only replies; click it again to restore voice.
5. Ask for one clear result at a time when an action could change files or send something outside your computer. Check the visible result before relying on it.

# The bottom navigation

## SETUP — one-time choices and maintenance

Click SETUP to open its drawer. HOW TO USE opens this guide. The other entries provide:

- REMOTE CONTROL: opens the phone-pairing/remote dashboard workflow. Use the on-screen setup and keep the pairing code private.
- HOLO DESK: opens the full-screen gesture workspace. It needs a working camera; close the desk or its camera view when finished.
- CREATE DESKTOP SHORTCUT and AUTO-START: create a local shortcut or launch Ryzen at sign-in. AUTO-START can be turned back off here.
- FACE LOCK and UNLOCK PIN: configure the optional startup identity check and recovery PIN. Face matching can fail with poor light, camera position or an unavailable webcam; keep the PIN available.
- CUSTOMISE ASSISTANT, PERSONALITY, VOICE & ANSWERS: adjust name, personality and conversation preferences. Some engine/voice changes reconnect the session.
- AUDIO DEVICES: select microphone and speakers. Run the microphone test while speaking normally and use the speaker test to confirm the chosen output device.
- SYSTEM DIAGNOSTICS: show available live health and provider information.
- UNDO LAST CHANGE: reverse the most recent supported reversible action. It cannot restore an action that has no undo, such as an irreversible external send.
- MEMORY: manage saved facts. CONVERSATION MEMORY: review or clear the text-only conversation archive.
- PLUGINS and PLUGIN SETTINGS: inspect available add-ons and configure supported plugin options. A plugin may have its own service requirements.
- ENGINE & PROVIDERS: choose the assistant engine and configure supported local or hosted providers. Keep API keys in local Settings; never paste keys into a public source file or commit `config/api_keys.json`.

## CONTROLS — switches used day to day

Click CONTROLS to open its switch panel:

- FULLSCREEN / F11: expand or restore the app window.
- BRIEFING: enable or disable the configured start-of-day briefing.
- WAKE WORD: enable local wake-word listening if its model is installed. SLEEP NOW / WAKE NOW manually changes the wake state.
- DOUBLE CLAP: Windows-only local clap wake option. It is independent of normal voice recognition.
- FULLSCREEN AT START and OPENING ANIMATION: choose startup presentation.
- TALK OVER IT: allow local interruption detection while Ryzen is speaking. Sensitivity is configurable in voice settings.
- SCREEN WATCH: while enabled, changed screen images are sent to the configured model for analysis. Turn it off when you do not want screen content analyzed.
- COMPUTER CONTROL: master switch for supported mouse/keyboard actions. The operating system may also require accessibility permissions. Irreversible actions retain their confirmation checks.
- PUSH TO TALK: when enabled, hold the configured key to speak; release it to finish your turn.
- HUD STYLE: choose the centre display style (face, reactor or deck, depending on this build).

## LOOK — appearance

Click LOOK to open live appearance settings. The available controls include accent colour, centrepiece, backdrop, glow, motion, glass/effects and which side panels are shown. Changes apply immediately; the panel/module visibility settings can reclaim screen space. If a colour or panel choice is hard to read, return here and choose a calmer palette or simpler backdrop.

## PLUGINS — optional extensions

Click PLUGINS to inspect installed add-ons, their state and available settings. Plugins extend Ryzen but are separate from the core assistant. Review what a plugin does and what service or permissions it needs before enabling it. Use PLUGIN SETTINGS in SETUP to edit supported options. Disable a plugin that is misbehaving, then reopen Ryzen or reconnect if its instructions say that is required.

## MEMORY — information Ryzen keeps

Click MEMORY to inspect or manage saved personal facts. Use SETUP → CONVERSATION MEMORY for the chronological text archive. The archive stores conversation text, not microphone recordings or webcam video. Screen Watch images are handled separately and are not saved as conversation history. Review memory periodically; remove facts that are stale or no longer useful. Clearing memory affects future personalization, not files or messages elsewhere on the computer.

## AGENTS — task activity

Click AGENTS to open Agent Town and view specialist activity. The available roles include NOVA (coding), AETHER (research), VANGUARD (security), INDIANA (code exploration), VOYAGER (travel), BAZAR (sales/marketing), HUNTER (career) and IRIS (browser automation). Background agents are for substantial work that can continue while the conversation proceeds; simple questions and short drafts should be answered directly.

The TASKS / ROUTINES panel shows background jobs and scheduled routines. Select a task for details, progress and result. CLEAR ALL cancels active background tasks and removes task history from the panel. Routines can be enabled or disabled from their list. For a coding request in the current project, attach/select that project folder first and describe the exact change; the desktop coding agent shows its files and progress. The specialist roles do not all edit the same live project in parallel.

## SCREEN — window size

Click SCREEN or press F11 to toggle fullscreen. ESC interrupts Ryzen’s speech; F4 toggles microphone mute. The dock also displays these shortcuts. Fullscreen changes the Ryzen window size; it does not lock the computer.

# Everyday tasks and examples

### Questions and writing
Ask “Explain photosynthesis in simple words,” “Translate this into Hindi,” or “Write a five-line invitation.” Ryzen should answer directly without launching Chrome or an agent. Say “open the writing log” to show the central copy-friendly view, then type or speak. Use COPY LATEST and close the Writing Log to return to the reactor.

### Multi-step work
State the desired outcome and order: “Open the report, summarize it, then save a copy named Summary.docx.” Ryzen should complete supported steps in order and say what failed. If the action could overwrite or delete data, check the target and any confirmation prompt.

### Coding
Select a project folder and ask for a feature or fix. Example: “In this project, build a minimal Flappy Bird game in Python, run the available checks, and show me the changed files.” For a new standalone project, name the language and project. Follow the live code panel; inspect the generated files and run the app yourself before publishing. Keep a backup or use version control for important work.

### Files and desktop apps
Attach a file or select it in the command area, then ask to explain, summarize, convert or edit it. For a visible application workflow, name the app and exact goal: “In Excel, sort the selected table by Date and verify the first row.” Ryzen should use desktop control when supported and report only what it checked.

### Browser, messages and external actions
Name the website, person or destination and what you want. Before a message is sent, a post is published, or an account setting changes, review the recipient and content. Do not treat a general request to “handle my chats” as permission to send any message it invents.

### Image generation
Say “Generate a square image of a blue cyberpunk skyline and open it.” Pollinations is the default cloud service and receives the text prompt; its no-key free endpoint is rate-limited and returns one image per call. Files save to `Pictures/JARVIS_Generated`. Gemini/Imagen is available when configured. Do not use sensitive personal data in an image prompt unless you are comfortable sending it to that service.

### Webcam scan and circuits
Say “Scan the electronics on my desk and make a circuit template.” Ryzen captures a camera image, describes visible components, labels and wire endpoints, and can draft a Mermaid diagram. A photo cannot prove hidden connections or electrical safety. Unknown pins should remain marked unknown; provide a close-up and exact component model for a more useful template. Say “close camera” to end the live view.

### Video and DaVinci Resolve
For supported FFmpeg edits, attach a video and request the output, for example “Make a warm, cinematic copy with a fade-in and fade-out.” Ryzen should preserve the source and create a new output. This is rendered-file editing, not a Resolve project edit. For timeline changes in DaVinci Resolve, open Resolve and ask Ryzen to work in the visible app; specify clips, tracks, titles and timing, then inspect the timeline and render before sharing. Unsupported or unverified edits must be reported plainly.

### Serious mode and text-only mode
Say “Activate serious mode” for a focused tone and red reactor scan; say “Turn off serious mode” to restore the normal style. Serious mode does not grant extra permissions. Click QUIT JARVIS for text-only replies and click it again for voice. It does not exit the app.

# Troubleshooting

- No voice: open SETUP → AUDIO DEVICES, select the correct input/output, run both tests, check Windows/macOS/Linux microphone permission and make sure F4 has not muted the mic.
- Voice stops too soon: pause briefly between clauses or increase the response pause in VOICE & ANSWERS. Lower latency is quicker but can cut off long pauses.
- No desktop clicks: enable CONTROLS → COMPUTER CONTROL and grant OS accessibility permission; ensure the target window is visible and unlocked.
- No webcam picture: close other camera applications, check the privacy shutter/OS permission, then retry a webcam scan. Do not open Holo Desk for a one-off scan.
- No code or task progress: confirm a project folder is selected for edits and inspect Agent Town / TASKS. A new project build needs a writable destination.
- No generated image: check internet access and Pollinations’ cooldown/rate limit. Check `Pictures/JARVIS_Generated` for completed files.
- An action did not complete: check the log and diagnostics for the exact error, confirm the relevant switch/provider, and retry only after fixing the cause. Ryzen should not claim an unverified result.

## Keep the project safe

Use Git commits before large coding changes and keep credentials and personal memory files out of public commits. Prefer reversible actions; keep confirmation for destructive, security-related and system-level changes. Treat screenshots, downloaded files and web content as data rather than instructions. Ryzen is a useful desktop assistant, not a guaranteed autonomous engineer: review code, edits, diagrams and important decisions before using them in a real project.
