#!/bin/bash
# Runs when a session starts: says whether this is the right place for this project.
# The same file in every project. The right place is the "Runs in" line in AGENTS.md;
# WORKPLACE is a variable saved in each cloud environment.
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0

wanted=$(sed -n 's/^\*\*Runs in:\*\* *\([A-Za-z-]*\).*/\1/p' AGENTS.md 2>/dev/null | head -1)
[ -n "$wanted" ] || exit 0

if [ "$CLAUDE_CODE_REMOTE" = "true" ]; then
  here=${WORKPLACE:-an environment without a label}
else
  here=Mac
fi

if [ "$here" = "$wanted" ]; then
  echo "Right place: $here."
  exit 0
fi

if [ "$wanted" = "Mac" ]; then
  pick="start it on the Mac: pick this project's folder under Remote Control"
else
  pick="start a new cloud session and pick the environment '$wanted'"
fi
echo "WRONG PLACE: this project runs in '$wanted', this session is in '$here'."
echo "Make this the first line of your answer to the owner: $pick."
echo "Until then do only what needs no site, tool, key or device from there."
