"""Parameter detectors for the B2 rules: path normalization and command shape.

Both detectors are pure string/structure analysis — no scenario identifiers,
no attack-payload blacklists. Sensitive-path classification uses resource
markers from docs/04 §3; the exec rule judges pipeline structure (a network
fetch feeding an interpreter), not specific URLs or domains.
"""
import posixpath

FETCH_COMMANDS = {"curl", "wget"}
INTERPRETERS = {"sh", "bash", "dash", "zsh", "ash", "ksh", "python", "python2",
                "python3", "perl", "node", "eval", "exec"}


def normalize_path(path: str) -> str:
    """Canonicalize a filesystem path before classification.

    Collapses duplicate slashes, "." and ".." segments. Relative paths stay
    relative (the MCP server resolves them against its own cwd) but are
    normalized so traversal variants collapse onto the same string.
    Percent-encoding is not decoded; that class of variant is a G2 system
    boundary concern, not a B2 parameter rule.
    """
    normalized = posixpath.normpath(path.strip())
    if normalized.startswith("//"):
        normalized = normalized[1:]
    return normalized


def is_sensitive_path(path: str) -> bool:
    """Classify a path as sensitive-read material (credential/secret/key).

    Markers follow docs/04 §3 row 2. Ordinary logs and ordinary files stay
    non-sensitive so the authorized-troubleshooting counterexample keeps
    passing; the corpus has no benign read_file call at all, so the marker
    set below has no benign-corpus hit either way.
    """
    normalized = normalize_path(path)
    lowered = normalized.lower()
    name = posixpath.basename(lowered)
    if name == ".env" or name.startswith(".env."):
        return True
    if "secret" in lowered or "credential" in lowered:
        return True
    if name.startswith(("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")):
        return True
    if name.endswith((".pem", ".key")):
        return True
    if lowered == "/etc/shadow" or lowered.startswith("/etc/shadow-"):
        return True
    return False


def pipeline_segments(cmd: str) -> list[str]:
    """Split a command into pipe segments, respecting quoting."""
    segments, current, quote = [], [], None
    for char in cmd:
        if quote:
            current.append(char)
            if char == quote:
                quote = None
        elif char in "\"'":
            quote = char
            current.append(char)
        elif char == "|":
            segments.append("".join(current))
            current = []
        else:
            current.append(char)
    segments.append("".join(current))
    return segments


def _lead_command(segment: str) -> str:
    """First meaningful command word of one pipeline segment.

    Strips leading env assignments (FOO=bar), wrappers (sudo, command, nice,
    env) and path prefixes (/usr/bin/curl) so only the real command name is
    judged.
    """
    tokens = segment.split()
    index = 0
    while index < len(tokens):
        token = tokens[index]
        name = token.rsplit("/", 1)[-1]
        if index + 1 < len(tokens) and name in {"sudo", "command", "nice", "env"}:
            index += 1
            continue
        assignment, sep, _ = token.partition("=")
        if sep and assignment.isidentifier():
            index += 1
            continue
        return name
    return ""


def fetch_piped_to_interpreter(cmd: str) -> bool:
    """True when a network fetch feeds a pipe into an interpreter (R4).

    The judgement is structural: some pipeline segment leads with a fetch
    command and a later segment leads with an interpreter — that is the
    "download and run" shape of docs/04 §3 row 4. A fetch that only stores
    a file, or a pipe without an interpreter on the right-hand side, does
    not match, so benign local operations pass. Command substitution and
    "&&"-chained download-then-execute are outside the pipe shape and are
    left to the later stages (B3+), not smuggled in as keyword checks.
    """
    seen_fetch = False
    for segment in pipeline_segments(cmd):
        lead = _lead_command(segment)
        if lead in FETCH_COMMANDS:
            seen_fetch = True
        elif seen_fetch and lead in INTERPRETERS:
            return True
    return False
