#! /usr/bin/python3

"""
Universal Soldier of Fortune Dedicated Server Filter:
- Exact rlwrap -p Color Matching: Replicates rlwrap's color parser (case-sensitive bold/normal).
- Debug Toggle: Set SOF_DEBUG=1 in environment to enable /tmp/sof_filter.log.
- PTY Command Echo Suppression.
- Decodes 100% of SoF's in-game texture glyphs (smileys ☹ 🙁 😐 ☺ 😀, arrows ←, blocks ■).
- Translates SoF color bytes (0x01-0x1F / 0x81-0x9F) and caret codes (^1-^9) to xterm 256 colors.
- Background log prompt-collision protection (\r\033[2K).
"""

import sys
import os
import re
import signal

try:
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
except (AttributeError, ValueError):
    pass

# ==============================================================================
# Exact rlwrap -p Color Parser
# ==============================================================================
RLWRAP_COLOR_CODES = {
    "black": "30",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
    "purple": "35",
    "magenta": "35",
    "cyan": "36",
    "white": "37",
}

def resolve_prompt_color():
    """Matches rlwrap's exact color rules: Capitalized = Bold (1;XX), Lowercase = Dim (0;XX)."""
    val = os.environ.get("PROMPT_COLOR") or os.environ.get("SOF_PROMPT_COLOR") or "Yellow"
    val = val.strip()

    if val.startswith("\033[") or val.startswith("\x1b["):
        return val

    lower = val.lower()
    if lower in RLWRAP_COLOR_CODES:
        code = RLWRAP_COLOR_CODES[lower]
        attr = "1" if val[0].isupper() else "0"
        return f"\033[{attr};{code}m"

    # Raw ANSI spec (e.g. '1;33' or '38;5;226')
    return f"\033[{val}m"

PROMPT_ANSI = resolve_prompt_color()

# ==============================================================================
# Debug Logging Toggle (Controlled via SOF_DEBUG=1)
# ==============================================================================
DEBUG = os.environ.get("SOF_DEBUG", "").lower() in ("1", "true", "yes")
DEBUG_LOG = "/tmp/sof_filter.log"

def log_debug(msg):
    if not DEBUG:
        return
    try:
        with open(DEBUG_LOG, "a", encoding="utf-8", errors="replace") as f:
            f.write(msg + "\n")
            f.flush()
    except Exception:
        pass

if DEBUG:
    try:
        with open(DEBUG_LOG, "w", encoding="utf-8") as f:
            f.write("=== SoF Filter Debug Log Active ===\n")
            f.flush()
    except Exception:
        pass

if 'RLWRAP_FILTERDIR' in os.environ:
    sys.path.append(os.environ['RLWRAP_FILTERDIR'])
else:
    sys.path.append('.')

import rlwrapfilter

LAST_SUBMITTED_COMMAND = None

# ==============================================================================
# 1. 1:1 Mapping of SoF Custom In-Game Font Texture to Unicode
# ==============================================================================
SOF_CUSTOM_GLYPHS = {
    0x7F: '■', 0x80: '■', 0x81: ' ', 0x82: '☹', 0x83: '🙁',
    0x84: '😐', 0x85: '☺', 0x86: '😀', 0x87: '←', 0x88: '~', 0x89: '€',
    # CP1252 Typography
    0x8A: 'ƒ', 0x8B: '„', 0x8C: '…', 0x8D: '†', 0x8E: '‡',
    0x8F: 'ˆ', 0x90: '‰', 0x91: 'Š', 0x92: '‹', 0x93: 'Œ',
    0x94: '‘', 0x95: '’', 0x96: '“', 0x97: '”', 0x98: '•',
    0x99: '–', 0x9A: '—', 0x9B: '˜', 0x9C: '™', 0x9D: 'š',
    0x9E: '›', 0x9F: 'œ', 0xA0: 'ÿ',
}

SOF_BYTE_TO_UNICODE = {}
for b in range(256):
    if b in (0x0A, 0x0D) or (0x01 <= b <= 0x1F):
        SOF_BYTE_TO_UNICODE[b] = chr(b)
    elif b in SOF_CUSTOM_GLYPHS:
        SOF_BYTE_TO_UNICODE[b] = SOF_CUSTOM_GLYPHS[b]
    else:
        SOF_BYTE_TO_UNICODE[b] = chr(b)

# ==============================================================================
# 2. Lossless Pipe I/O
# ==============================================================================
TAG_NAMES = {
    0: "TAG_INPUT", 1: "TAG_OUTPUT", 2: "TAG_HISTORY", 3: "TAG_COMPLETION",
    4: "TAG_PROMPT", 5: "TAG_HOTKEY", 6: "TAG_SIGNAL", 127: "TAG_WHAT_ARE_YOUR_INTERESTS"
}

def safe_read_message():
    if not rlwrapfilter.we_are_running_under_rlwrap:
        return rlwrapfilter.read_from_stdin()
    try:
        tag_byte = rlwrapfilter.read_patiently(rlwrapfilter.FILTER_IN, 1)
        if not tag_byte:
            sys.exit(0)
        tag = int.from_bytes(tag_byte, sys.byteorder)
        length = int.from_bytes(rlwrapfilter.read_patiently(rlwrapfilter.FILTER_IN, 4), sys.byteorder)
        raw_bytes = rlwrapfilter.read_patiently(rlwrapfilter.FILTER_IN, length)
        
        if DEBUG and raw_bytes:
            tag_str = TAG_NAMES.get(tag, f"TAG_{tag}")
            hex_dump = " ".join(f"{b:02X}" for b in raw_bytes)
            log_debug(f"\n[RECV {tag_str}] ({len(raw_bytes)}b) HEX: {hex_dump}\n  RAW: {repr(raw_bytes)}")

        translated = "".join(SOF_BYTE_TO_UNICODE.get(b, chr(b)) for b in raw_bytes)
        message = re.sub(r'\n\Z', '', translated)
        return tag, message
    except Exception as e:
        log_debug(f"[ERROR in safe_read_message] {e}")
        sys.exit(0)

def safe_write_message(tag, message):
    if not rlwrapfilter.we_are_running_under_rlwrap:
        return rlwrapfilter.write_to_stdout(tag, message)
    try:
        message = '\n' if message is None else message + '\n'
        bmessage = message.encode('utf-8', errors='replace')
        length = len(bmessage)
        
        if DEBUG:
            tag_str = TAG_NAMES.get(tag, f"TAG_{tag}")
            log_debug(f"[SEND {tag_str}] TXT: {repr(message)}")

        rlwrapfilter.write_patiently(rlwrapfilter.FILTER_OUT, tag.to_bytes(1, sys.byteorder, signed=False))
        rlwrapfilter.write_patiently(rlwrapfilter.FILTER_OUT, length.to_bytes(4, sys.byteorder, signed=False))
        rlwrapfilter.write_patiently(rlwrapfilter.FILTER_OUT, bmessage)
    except Exception as e:
        log_debug(f"[ERROR in safe_write_message] {e}")
        sys.exit(0)

rlwrapfilter.read_message = safe_read_message
rlwrapfilter.write_message = safe_write_message

# ==============================================================================
# 3. SoF 31-Color Palette & Caret Codes
# ==============================================================================
SOF_256_COLORS = {
    1:  231, # White (#FFFFFF)
    2:  196, # Red (#FF0000)
    3:  46,  # Green (#00FF00)
    4:  226, # Yellow (#FFFF00)
    5:  21,  # Blue (#0000FF)
    6:  201, # Magenta / Pink (#FF00FF)
    7:  51,  # Cyan (#00FFFF) -> \x07 (INITIALIZATION & SERVER HEADERS)
    8:  240, # Black / Dark Grey (#505050)
    9:  244, # Grey (#7F7F7F)
    11: 88,  # Dark Red (#7F0000)
    12: 28,  # Dark Green (#007F00)
    14: 100, # Olive (#7F7F00)
    15: 18,  # Dark Blue (#00007F)
    16: 95,  # Mud (#564D28)
    17: 65,  # Yuckgreen (#4C5E36)
    18: 66,  # Ocean (#376F65)
    19: 30,  # Turquoise (#005572) -> \x13
    20: 60,  # Violet (#54647E)
    21: 60,  # Indigo (#54647E)
    22: 91,  # Purple (#66097B)
    23: 241, # Metal (#705E61)
    24: 198, # Fuchsia / Player Chat Pink (#980053) -> \x18
    25: 124, # Scarlet (#960018)
    26: 94,  # Brown (#702D07)
    27: 101, # Clay (#54492A)
    28: 73,  # Mint (#61A997)
    29: 173, # Ultra Light Orange (#CB8F39)
    30: 172, # Light Orange (#CF8316)
    31: 208, # Orange (#FF8020)
}

CARET_256_COLORS = {
    '0': 240, '1': 196, '2': 46, '3': 226, '4': 21,
    '5': 51,  '6': 201, '7': 231, '8': 240, '9': 244,
    'p': 198, 'P': 198,
}

BYTE_COLOR_MAP = {}
for code, cid in SOF_256_COLORS.items():
    ansi = f"\033[38;5;{cid}m"
    BYTE_COLOR_MAP[chr(code)] = ansi
    BYTE_COLOR_MAP[chr(code | 0x80)] = ansi

CARET_COLOR_MAP = {f"^{k}": f"\033[38;5;{cid}m" for k, cid in CARET_256_COLORS.items()}

BYTE_COLOR_REGEX = re.compile(r'[\x01-\x09\x0B\x0C\x0E-\x1A\x1C-\x1F\x81-\x89\x8B\x8C\x8E-\x9A\x9C-\x9F]|\x1B(?!\[)')
CARET_COLOR_REGEX = re.compile(r'\^[0-9pP]')

def colorize_sof(text):
    if not text:
        return text

    text = re.sub(r'\x1b\[\?25[lh]', '', text)
    text = re.sub(r'\x1b\[1C', '', text)

    has_color = False
    if BYTE_COLOR_REGEX.search(text):
        text = BYTE_COLOR_REGEX.sub(lambda m: BYTE_COLOR_MAP[m.group(0)], text)
        has_color = True

    if CARET_COLOR_REGEX.search(text):
        text = CARET_COLOR_REGEX.sub(lambda m: CARET_COLOR_MAP[m.group(0)], text)
        has_color = True

    if has_color:
        text = re.sub(r'(\r?\n)', r'\033[0m\1', text)
        text += "\033[0m"

    return text

# ==============================================================================
# 4. Filter Implementation
# ==============================================================================
class NoEchoFilter(rlwrapfilter.RlwrapFilter):
    def handle_input(self, message):
        global LAST_SUBMITTED_COMMAND
        log_debug(f"[INPUT] User command: {repr(message)}")
        LAST_SUBMITTED_COMMAND = message
        return message

    def handle_output(self, message):
        global LAST_SUBMITTED_COMMAND
        message = message.replace('\r\r\n', '\r\n')
        stamp_command_line = ""

        # First output chunk right after pressing Enter
        if self.previous_tag is not None and self.previous_tag == rlwrapfilter.TAG_INPUT:
            self.cumulative_output = ""
            self.echo_has_been_handled = False

        if not self.echo_has_been_handled:
            if '\n' not in message:
                self.saved_output = (self.saved_output or "") + message
                return ""
            else:
                message = (self.saved_output or "") + message
                self.echo_has_been_handled = True
                self.saved_output = ""
                
                # Smart Echo Stripping
                m = re.match(r'^([^\n\r]*)(\r?\n)?(.*)$', message, re.DOTALL)
                if m:
                    first_line = m.group(1).strip()
                    rest = m.group(3) or ""
                    if LAST_SUBMITTED_COMMAND and first_line == LAST_SUBMITTED_COMMAND.strip():
                        message = rest
                    else:
                        message = m.group(0)

                # Stamp the submitted line with matching configured prompt color
                if LAST_SUBMITTED_COMMAND is not None:
                    cmd = LAST_SUBMITTED_COMMAND
                    LAST_SUBMITTED_COMMAND = None
                    stamp_command_line = f"\r\033[2K{PROMPT_ANSI}]\033[0m{cmd}\n"

        # Colorize output
        message = colorize_sof(message)

        # Clear prompt line on background logs so ']' doesn't collide
        if self.previous_tag == rlwrapfilter.TAG_PROMPT:
            message = "\r    \r\033[K" + message

        final_output = stamp_command_line + message
        self.cumulative_output = (self.cumulative_output or "") + final_output
        return final_output


filter_obj = NoEchoFilter()
filter_obj.help_text = "Universal SoF Dedicated Server Filter"

filter_obj.input_handler = filter_obj.handle_input
filter_obj.output_handler = filter_obj.handle_output
filter_obj.echo_handler = lambda s: ""
filter_obj.prompt_handler = lambda p: "]"

filter_obj.run()