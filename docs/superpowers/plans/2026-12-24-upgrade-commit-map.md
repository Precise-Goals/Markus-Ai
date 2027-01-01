# Upgrade commit map: 140 commits

This is the order of work for the upgrade on branch `upgrade/live-avatar`. It
replaces the task order in
[the first plan](2026-12-24-markus-apps-models-voice-ui.md); that plan's design
rules and safety limits still apply unless this page says otherwise.

**Goal:** a talking anime-style companion that feels alive in the window and in
the terminal, whose name, gender, persona and memory the user controls, and who
can open apps, search, and look at the screen.

## Rules for every commit

- One change a reader can describe in one line. No filler commits.
- The project still imports and its tests pass after each commit.
- A fix comes with the test that would have caught it.
- No personal data, model weights or avatar files in git.
- Check progress with `git log --oneline main..HEAD`.

## Decisions, with the measurement behind each

Measured 2026-12-24 on a GTX 1650 (4096 MiB) with Qwen 2.5 1.5B.

| Topic | Decision | Measured |
| :--- | :--- | :--- |
| Face | Real Live2D avatars through `live2d-py`, not drawings | 2.4 ms per frame, on the integrated GPU |
| ASCII mode | Made from the live avatar frames | Readable at 20 to 46 rows when dark areas get the ink |
| Avatars | A fixed set: Haru, Mao, Ren, Wanko. Downloaded from Live2D, never committed | Loading any avatar would need a special Live2D contract |
| Mood | The model picks one of six moods, enforced by a grammar | Sensible on most of 24 test sentences |
| Tools | A separate, tiny "which tool?" request before the answer | 57 of 64 correct in 0.12 s; one combined request got 37 of 64 |
| Vision | Qwen3-VL 2B, loaded only when needed | 5 of 5 questions right, 2.8 GB peak, 4.5 s to load |

## The map

**A. Ground**

1. docs: describe what Markus can do today
2. docs: list known defects and future risks
3. docs: record measured baselines and targets
4. docs: add the roadmap
5. docs: add the documentation index
6. docs: plan apps, models, voice and packaging
7. docs: map the upgrade to 140 commits
8. chore: keep personal files out of git
9. chore: fix line endings of launch scripts
10. build: pin Python 3.12
11. build: drop packages nothing uses
12. build: add the Live2D avatar renderer
13. test: add fake audio devices for tests

**B. Fix what breaks**

14. fix: give the voice detector its own copy of the audio
15. fix: reopen the microphone after a failed transcription
16. fix: print safely when there is no console
17. fix: stop the playback thread after a failed answer
18. fix: end the session only on a whole goodbye phrase
19. fix: read microphone tuning from config.py only
20. fix: report real GPU memory use
21. fix: drop the hardcoded graphics card from system status
22. fix: say so when a web search fails

**C. Settings**

23. feat: add one settings file for window and terminal
24. feat: reject invalid settings with a clear message
25. feat: save settings without risking the old file
26. feat: recover from a damaged settings file
27. feat: read setting values typed as text
28. feat: keep user data in the Windows app data folder
29. feat: copy existing data to the new folder once
30. refactor: share one set of paths between window and core
31. feat: choose where models are stored
32. feat: store the user's name in settings
33. test: cover two programs saving settings in turn

**D. Persona and memory**

34. feat: add five personas
35. feat: give the assistant a name and a gender
36. feat: use the right Hindi verb forms for the gender
37. feat: let the user add persona notes
38. feat: put remembered facts into the prompt
39. feat: build the brain's prompt from settings
40. feat: define the moods the avatar can show
41. feat: save and forget facts
42. feat: turn memory off
43. feat: count and list past conversations
44. feat: erase all past conversations
45. fix: replace outdated self-knowledge instead of adding to it
46. perf: limit how much memory text reaches the model
47. refactor: greet by persona and time of day

**E. Brain**

48. feat: find the engine and models
49. feat: write the engine's model list
50. feat: start the engine on a free port with a secret key
51. feat: share one engine between window and terminal
52. feat: report why the engine did not start
53. feat: stop only the engine this program started
54. refactor: run the brain on the shared engine
55. fix: raise an error when no answer arrives
56. feat: restart the engine once if it disappears
57. feat: let the model choose a mood for each answer
58. feat: read the mood from the start of an answer
59. feat: remember the last few turns of a conversation
60. feat: trim the conversation to fit the model
61. feat: let the model choose a tool
62. test: add 64 phrases that measure tool choice
63. feat: measure tool choice with one command

**F. Downloads and models**

64. feat: download files that survive interruptions
65. feat: verify downloads before using them
66. feat: check free disk space first
67. feat: unpack the engine safely
68. feat: list what Markus needs to run
69. feat: add the optional vision model
70. feat: register downloaded models in settings
71. feat: add your own GGUF models

**G. Avatar and ASCII**

72. feat: list the available avatars
73. feat: download an avatar from its maker
74. feat: draw an avatar off screen
75. feat: frame the avatar's face automatically
76. feat: blink, breathe and move while idle
77. feat: move the mouth with the voice
78. feat: show moods as expressions
79. feat: gesture when an answer starts
80. feat: look towards the pointer
81. feat: pick the avatar from the gender
82. feat: turn a picture into ASCII
83. feat: keep eyes and mouth readable in ASCII
84. feat: color the ASCII face
85. feat: print the ASCII face in a terminal
86. feat: draw the ASCII face as a picture

**H. Voice**

87. feat: report how loud each moment of speech is
88. feat: choose a voice that fits the gender
89. feat: match the Hindi voice to the gender
90. feat: fall back to a Windows voice without internet
91. feat: add an offline voice setting
92. fix: stop speaking at once when asked

**I. Tools**

93. feat: list installed apps
94. feat: match spoken app names
95. feat: open apps without running free text
96. feat: ask which app when two match
97. feat: block or add apps
98. feat: open an app by voice
99. feat: read system status as a tool
100. feat: search the web as a tool
101. feat: capture the screen in memory only
102. feat: answer questions about the screen
103. refactor: remove the old keyword router

**J. Core**

104. refactor: report core events through one callback
105. refactor: answer through one shared path
106. feat: support typed conversations
107. feat: show each state of an answer
108. feat: say when something goes wrong
109. feat: remember facts on request
110. feat: end the session on goodbye

**K. Terminal**

111. feat: add the markus-ai command
112. feat: read and change settings from the terminal
113. feat: manage memory from the terminal
114. feat: manage models from the terminal
115. feat: manage apps from the terminal
116. feat: download what is missing from the terminal
117. feat: check the installation with doctor
118. feat: chat in the terminal with a live ASCII face
119. feat: talk by voice in the terminal
120. feat: point the launchers at the new command

**L. Window**

121. refactor: move the ring animation to its own file
122. feat: drive the ring from real sound
123. feat: show the avatar in the window
124. feat: add the minimal ASCII view
125. feat: open settings from the title bar
126. feat: edit look and persona in the window
127. feat: edit voice and memory in the window
128. feat: choose models and apps in the window
129. feat: apply terminal changes to the open window
130. fix: show errors in the window
131. feat: type to Markus in the window

**M. Clean up and package**

132. feat: use the safe downloader in the window
133. refactor: remove the old second pipeline
134. build: stop bundling private data
135. build: ship the window and the command together
136. test: check the package for private files

**N. README**

137. feat: make README animations from the live avatar
138. docs: add the pixel animations
139. docs: rewrite the README
140. docs: close fixed risks and record new results

## Repository metadata

Kept current with the `gh` command: description, topics and, once the branch is
published, a pull request that lists what changed. The description must not
claim "100% offline" while online voices and web search exist.
