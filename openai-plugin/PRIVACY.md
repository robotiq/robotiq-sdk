# Privacy policy: Robotiq Gripper Connector plugin

Last updated: 14 December 2026

This policy covers the Robotiq Gripper Connector plugin and the program it starts on your computer.

## Who it is for

The plugin drives equipment that can pinch and crush. It is for adults who operate robot equipment. It is not intended for people under 18.

## What Robotiq collects

Nothing. The plugin and its program have no account, no analytics and no telemetry. They send nothing to Robotiq, and Robotiq stores no data about you.

## What leaves your computer

- **The result of each tool call goes to the AI agent that runs your session**, because that is how the agent reads the gripper: its opening, its status, how a move ended and, when no USB port can be chosen, the names of the USB serial ports your computer lists. The model provider that your Codex uses handles it under its own terms; with OpenAI, that is [its privacy policy](https://openai.com/policies/privacy-policy/).
- **Downloads.** The plugin's files, the program and the libraries it needs, and sometimes a Python build and the `uv` tool, are downloaded from github.com, files.pythonhosted.org, releases.astral.sh, astral.sh and release-assets.githubusercontent.com. Those hosts see the download requests like any download. Robotiq does not run them. The plugin's README lists what is fetched, from where and when.

## How long data is kept

Robotiq keeps nothing, so there is nothing for Robotiq to delete. The model provider keeps what it receives for as long as its own terms say. On your computer, the files that `uv` downloaded stay until you remove them, and the program keeps nothing after it stops.

## What the program sees

Only the arguments of the tool calls the agent makes, such as the opening to move to, and the name and version of the app that starts it. It never receives your conversation or your files.

## What is stored on your computer

- The files `uv` downloads, in its own folders: the packages in its cache, and a Python build if none was installed. `uv` itself, if you installed it.
- A log that the program writes to its error output, which the app may keep. The program keeps nothing after it stops.

## Your choices

- You decide in Codex which tool calls need your approval before they run. The plugin's README says which choices to make for the gripper.
- You can remove the plugin with `codex plugin remove robotiq-connector@robotiq-plugins-openai`, and its marketplace with `codex plugin marketplace remove robotiq-plugins-openai`.
- You can empty the cache of `uv` with `uv cache clean`.

## Contact

Questions about this policy: github@robotiq.com. A change to it is published here with a new date.
