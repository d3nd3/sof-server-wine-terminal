# sof-server-wine-terminal

An rlwrap filter for the Soldier of Fortune dedicated server running under Wine: typed commands appear once instead of twice, silent commands still show up in scrollback, and the game's 31-colour text comes out as real terminal colour.

![sof-server-wine-terminal system overview](docs/system.svg)

Read it left to right:

- **The server echoes what you type, and the filter refuses to print that copy.** `echo_handler` returns an empty string and `handle_output` drops the first line when it matches the remembered command — then stamps that command back itself, in the prompt colour. You see one line per command, always in the same colour, and the server's echo can never collide with the `]` prompt.
- **Silent commands would otherwise vanish, so the prompt stamps them.** A `set`, an empty line, or any command that answers with nothing but a new prompt leaves no trace in rlwrap's history; `handle_prompt` flushes `LAST_SUBMITTED_COMMAND` first, which is what the header means by "Zero-Output Command Stamping".
- **It talks to rlwrap in its own frame format.** `read_message` / `write_message` are replaced with a 1-byte tag plus 4-byte length reader so bytes survive without re-encoding, and every failure path calls `sys.exit(0)` — a crashed filter therefore looks exactly like the server hanging up.
- **Colour is translated at the edge, from the game's palette bytes.** SoF emits palette indices (0x01–0x1F) and caret codes (`^1`–`^9`, `^p`); the filter maps 31 slots to xterm-256. Text is decoded through the glyph table first, and that table also owns 0x80–0x9F — so the high half of the colour range only survives where a byte isn't already a glyph. The two tables overlap by design and the header overstates the guarantee.
- **Two filters ship, one is live.** Both recipes run `no_echo.py`; `input_patch.py` is the earlier copy — it resolves the prompt colour once at import (default Yellow) and has no prompt handler, so no zero-output stamping. The recipes are the only place that says which file matters; note the ssh one passes `-p$PROMT_COLOR` (typo), leaving rlwrap's own `-p` empty, which is harmless only because the filter colours the prompt itself.

Diagram source: [`docs/system.d2`](docs/system.d2) · renderer: [`scripts/render-diagram.sh`](scripts/render-diagram.sh).
