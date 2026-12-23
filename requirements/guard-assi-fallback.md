# guard-assi-fallback

Bug found in the 2026-12-23 flow audit: bin/agent_guard.py ceo_command_block (about line 1480). When the brace expansion gives up, the fallback ("autopipel" in n and "assi" in n) blocks any Bash command that holds the plugin path and the letters "assi", e.g. one that reads last_assistant_message.

## Change
- The fallback blocks only a command that can really run the CEO assign script (its name, as the exact match already does), never a command that merely holds the plugin path and the letters "assi".
- Fail closed stays for a command whose expansion gives up and that names the assign script.

## Examples
- A timing command over the plugin path that greps last_assistant_message: allowed.
- A command that runs the CEO assign script by path: blocked, as today.
- A brace-hidden assign-script name that expansion cannot resolve: blocked.
