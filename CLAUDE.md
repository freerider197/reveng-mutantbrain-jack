@AGENTS.md

## Claude Code

- Use plan mode for anything that could touch hardware (firmware, flashing, sending SysEx to the module), and wait for approval.
- Keep the context small: `grep -n` first, read ~40 lines; never read `maps/*.syx` or big generated files whole.
- Learn once: if the owner corrects something every agent should know, propose a one-line addition to `AGENTS.md`.
