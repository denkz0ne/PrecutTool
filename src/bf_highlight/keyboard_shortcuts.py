"""Validate physical-key bindings without changing existing profile schemas."""
import re

COMMANDS = frozenset("play seekLeft seekRight secondLeft secondRight frameLeft frameRight fullscreen mute volumeUp volumeDown clipStart clipEnd addClip selectClip saveSelection saveClip deleteClip candidate draft playClip exportClip addTag changeMatch nextClip previousClip nextVideo previousVideo projects review export settings library inspector search done detectCurrent detectBatch cancelDetection acceptProposal clearDetection deleteVideo pauseQueue scan renders matches saveProject createProject archiveProject deleteProject exportSelected selectFiltered clearExport exportHistory saveSettings backup diagnostics restoreBackup clearCache notices scaleUp scaleDown scaleReset".split())
CHORD = re.compile(r"^(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:Key[A-Z]|Digit[0-9]|ArrowLeft|ArrowRight|ArrowUp|ArrowDown|Space|Enter|Delete|Backspace|Home|End|PageUp|PageDown|Equal|Minus|BracketLeft|BracketRight|Semicolon|Quote|Comma|Period|Slash|Backslash|Backquote|F[1-9]|F1[0-2])$")
RESERVED = frozenset("Ctrl+KeyW Ctrl+KeyQ Ctrl+KeyC Ctrl+KeyV Ctrl+KeyX Ctrl+KeyA Ctrl+KeyZ Ctrl+KeyY Alt+F4 F11 F12 Ctrl+Shift+KeyI".split())
COMMANDS = COMMANDS | frozenset("workflowSave workflowReset presetSave settingsSearch exportPreset publishingSave publishingCopy publishingMetadata publishingCover publishingClose".split())
DEFAULT_BINDINGS = dict(zip("play seekLeft seekRight secondLeft secondRight frameLeft frameRight clipStart clipEnd addClip selectClip saveSelection deleteClip scaleUp scaleDown scaleReset".split(), "Space ArrowLeft ArrowRight KeyA KeyS KeyQ KeyW KeyX KeyC KeyN KeyP Enter Delete Ctrl+Equal Ctrl+Minus Ctrl+Digit0".split()))

def validate_shortcuts(value):
    if not isinstance(value, dict) or not set(value).issubset(COMMANDS):
        raise ValueError("Unknown keyboard command or invalid shortcut settings")
    used = set()
    for chord in {**DEFAULT_BINDINGS, **value}.values():
        if not isinstance(chord, str) or (chord and not CHORD.fullmatch(chord)):
            raise ValueError("Invalid keyboard shortcut")
        if chord in RESERVED:
            raise ValueError("This shortcut is reserved for Windows or native editing")
        if chord and chord in used:
            raise ValueError("Keyboard shortcuts must be unique")
        if chord:
            used.add(chord)
    return dict(value)
