"""Commands in a terminal, said in plain words: "go to my documents folder and
list the files". Only when the user asked for a terminal, or has one in front.

What is asked for often has its command here; a command they say themselves is
written the way it is typed; for the rest the model writes one. A command that
only looks, goes somewhere or makes something new runs at once. Any other one
is typed and waits for "run it": it can be read on the screen before."""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import plans, restraint

NAMES = {
    "terminal": "terminal", "windows terminal": "terminal", "command line": "terminal", "console": "terminal", "powershell": "powershell",
    "windows powershell": "powershell", "power shell": "powershell", "command prompt": "command prompt", "cmd": "command prompt",
}  # fmt: skip
_APPS = frozenset("windowsterminal wt powershell pwsh cmd conhost openconsole mintty alacritty wezterm-gui".split())
_A = rf"(?:(?:the|a|my|an)\s+)?(?:new\s+)?(?P<app>{'|'.join(sorted(map(re.escape, NAMES), key=len, reverse=True))})(?:\s+(?:window|app))?"
_RUN = r"(?:(?:run|execute|enter|use|do|type(?:\s+in)?|put\s+in|give\s+it|launch)\s+)?(?:(?:the|this|a)\s+command\s+)?"
_IN_IT = re.compile(rf"(?P<what>\S.*?)\s+(?:in|on|using|with|into|from)\s+{_A}", re.I)
_IT_FIRST = re.compile(rf"(?:in|on|using|with|use)\s+{_A}(?:\s*,\s*|\s+(?:to\s+)?)(?P<what>\S.*)", re.I)
_SAID = re.compile(r"(?:(?:run|execute|do)\s+(?:(?:the|this)\s+command\s+)?|(?:type|enter|put\s+in)\s+(?:(?:the|this)\s+command\s+)?(?=.*\s(?:and|then)\s+(?:press|hit)\s+(?:enter|return)$))", re.I)
_RETURN = re.compile(r"\s*,?\s+(?:and|then)(?:\s+then)?\s+(?:press|hit)\s+(?:enter|return)$", re.I)
OPENS_AND = re.compile(rf"(?:open(?:\s+up)?|start|launch|bring\s+up|go\s+to)\s+{_A}(?:\s+(?:up))?(?:\s*,\s*|\s+)(?:(?:and|then)\s+)*(?P<what>\S.*)", re.I)
# Command names nobody says for anything else.
_COMMANDS = (
    "git npm npx pnpm yarn node python python3 py pip pip3 uv cargo rustc docker ollama winget choco scoop ipconfig ping tracert nslookup netstat systeminfo "
    "whoami hostname tasklist mkdir cd ls dir cls echo curl ssh scp code dotnet java javac go gcc make cmake ffmpeg tree chkdsk sfc wsl adb flutter deno bun gh"
).split()
_COMMAND = re.compile(rf"(?:{'|'.join(_COMMANDS)})(?=\s|$)", re.I)
_SPEECH = re.compile(r"\b(?:the|a|an|my|with|called|named|message|for|to|from|of|and|all|every|into|please|that|which|this)\b", re.I)


@dataclass(frozen=True)
class Ask:
    what: str
    app: str = ""  # the one they named


def is_one(app: str) -> bool:
    return (app or "").lower().removesuffix(".exe") in _APPS


def shell(app: str, title: str) -> str:
    title = (title or "").lower()
    if re.search(r"mingw|msys|git bash|ubuntu|debian|\bwsl\b|^\S+@\S+:", title):
        return "bash"
    return "cmd" if (app or "").lower().startswith("cmd") or re.search(r"command prompt|\bcmd(?:\.exe)?\b", title) else "powershell"


def asks(task: str) -> Ask | None:
    """A command wanted in a terminal, by the words alone."""
    said = restraint.bare(task).rstrip(" .!?")
    m = _IT_FIRST.fullmatch(said) or _IN_IT.fullmatch(said)
    if m and not re.fullmatch(r"(?i)(?:please\s+)?(?:open|start|launch|type|write|click|look|go|what|show)", m["what"].strip()):
        return Ask(_SAID.sub("", _RETURN.sub("", m["what"])).strip(), NAMES[m["app"].lower()])
    if (m := re.match(r"(?i)(?:run|execute)\s+(?:the\s+command\s+)?", said)) and (_COMMAND.match(as_typed(said[m.end() :])) and len(said.split()) <= 12 or "command" in m[0].lower()):
        return Ask(said[m.end() :].strip())
    return None


_NOT_FOR_IT = re.compile(
    r"(?:close|quit|exit|minimi[sz]e|maximi[sz]e|restore|switch|scroll|click|double|right|press|hit|zoom|select|copy|paste|undo|type|write|drag|move|resize|snap|"
    r"mute|unmute|play|pause|google|search\s+(?:for|google|youtube|the\s+web)|bigger|smaller|full\s*screen|new\s+tab|close\s+(?:it|this|the)|thank|never\s*mind|hey|hello|stop)\b", re.I
)  # fmt: skip


def for_it(task: str) -> str:
    """What a request means while a terminal is in front: the words of the
    command, or "" when it is about something else."""
    if want := asks(task):
        return re.sub(r"(?i)^the\s+command\s+", "", want.what)
    said = restraint.bare(task).rstrip(" .!?")
    if m := _SAID.match(said):
        return _RETURN.sub("", said[m.end() :]).strip()
    if not said.isascii() or not said or _NOT_FOR_IT.match(said) or plans.address_of(said):
        return ""
    m = re.fullmatch(r"(?:open(?:\s+up)?|launch|start)\s+(.+)", said, re.I)
    if m and (plans._named(m[1])[1] in plans.APPS or plans._named(m[1])[1] in plans.SITES or m[1].lower() in NAMES):
        return ""
    return said


RUN_IT = re.compile(r"(?:(?:yes|yeah|yep|ok|okay|sure|please|go\s+ahead)[\s,]*)*(?:(?:(?:and|then)\s+)?run(?:\s+(?:it|that|this|the\s+command))?|do\s+it|go\s+ahead|execute(?:\s+it)?|yes|yep|yeah)(?:\s+(?:please|now))*", re.I)
STOP_IT = re.compile(r"(?:stop|cancel|kill|end|quit|abort|interrupt)\s+(?:it|(?:that|this|the)(?:\s+(?:command|program|script|server|process|ping|thing))?|what(?:'s|\s+is)\s+running)", re.I)

_FOLDERS = {
    "documents": "Documents", "document": "Documents", "downloads": "Downloads", "download": "Downloads", "desktop": "Desktop", "pictures": "Pictures", "photos": "Pictures",
    "music": "Music", "videos": "Videos", "home": "", "user": "",
}  # fmt: skip
_GO = r"(?:go(?:\s+(?:in)?to)?|change(?:\s+(?:directory|folder))?(?:\s+to)?|c\s?d(?:\s+(?:in)?to)?|navigate\s+to|move\s+(?:in)?to|switch\s+to|open|enter)"
# In PowerShell, in cmd. bash gets the model's.
_COMMON: tuple[tuple[str, str, str], ...] = (
    (r"(?:list|show(?:\s+me)?|see|what\s+are|display)\s+(?:all\s+)?(?:of\s+)?(?:the\s+|my\s+)?(?:files|folders|files\s+and\s+folders|contents?|everything|what(?:'s|\s+is)\s+in\s+here)(?:\s+(?:in\s+)?(?:here|(?:in\s+)?(?:this|the)\s+(?:folder|directory)|there))?|what(?:'s|\s+is)\s+in\s+(?:here|this\s+folder|the\s+folder)|what\s+files\s+are\s+(?:in\s+)?(?:here|there)|l\s?s|dir(?:ectory)?", "ls", "dir"),
    (r"(?:clear|clean|wipe)(?:\s+(?:the|this))?(?:\s+(?:screen|terminal|window|console|everything))?|c\s?l\s?s", "cls", "cls"),
    (r"(?:go\s+)?(?:up|back)(?:\s+(?:a|one))?(?:\s+(?:folder|directory|level))?|go\s+to\s+the\s+(?:folder\s+above|parent(?:\s+folder)?)|c\s?d\s+(?:dot\s+dot|\.\.)", "cd ..", "cd .."),
    (r"(?:what(?:'s|\s+is)|show(?:\s+me)?|get|find|tell\s+me|check)\s+(?:my|the|this\s+computer's)\s+(?:local\s+)?(?:i\s?p|ip)(?:\s+address)?|(?:i\s?p|ip)[\s-]*config(?:uration)?", "ipconfig", "ipconfig"),
    (r"(?:how\s+much|what|show(?:\s+me)?|check|see)\s+.*\b(?:space|storage)\b.*|.*\bdisk\s+(?:space|usage)|.*\bfree\s+space.*", "Get-Volume", "fsutil volume diskfree c:"),
    (r"(?:which|what|show(?:\s+me)?|list)\s+.*\b(?:programs?|process(?:es)?|apps?)\b.*\b(?:memory|ram)\b.*", "Get-Process | Sort-Object WorkingSet -Descending | Select-Object -First 15", "tasklist"),
    (r"(?:which|what|show(?:\s+me)?|list)\s+.*\b(?:programs?|process(?:es)?|apps?)\b.*\b(?:c\s?p\s?u|processor)\b.*", "Get-Process | Sort-Object CPU -Descending | Select-Object -First 15", "tasklist"),
    (r"(?:list|show(?:\s+me)?|see|what)\s+(?:all\s+)?(?:the\s+|are\s+the\s+)?(?:running\s+)?(?:programs|processes|apps)(?:\s+(?:that\s+are\s+)?(?:running|open))?", "Get-Process", "tasklist"),
    (r"(?:where\s+am\s+i|what\s+folder\s+(?:am\s+i\s+in|is\s+this)|which\s+folder\s+(?:am\s+i\s+in|is\s+this)|p\s?w\s?d)", "pwd", "cd"),
    (r"who\s+am\s+i|whoami", "whoami", "whoami"),
    (r"(?:check|test|see)\s+(?:if\s+)?(?:my\s+|the\s+)?(?:internet|connection|network|wi-?fi)(?:\s+(?:connection|works|is\s+working|is\s+on))?|am\s+i\s+online", "ping google.com", "ping google.com"),
    (r"(?:show(?:\s+me)?|list|what\s+are|see)\s+(?:my\s+|the\s+)?(?:system|computer|p\s?c)\s*(?:info(?:rmation)?|specs|details)|system\s*info", "systeminfo", "systeminfo"),
    (r"(?:what(?:'s|\s+is)\s+the\s+|show\s+(?:me\s+)?the\s+)?(?:date|time)(?:\s+and\s+time)?(?:\s+is\s+it)?", "Get-Date", "echo %date% %time%"),
    (r"(?:check|show|what(?:'s|\s+is))\s+(?:the\s+|my\s+)?git\s+(?:status|changes)|git\s+status|what\s+(?:did\s+i\s+change|has\s+changed)", "git status", "git status"),
)
_MAKE = re.compile(r"(?:make|create|add)\s+(?:a\s+|me\s+a\s+)?(?:new\s+)?(?:folder|directory)\s+(?:called|named|with\s+the\s+name)\s+(?P<name>[\w .-]+)", re.I)
_CD = re.compile(rf"{_GO}\s+(?:(?:the|my|a)\s+)?(?P<name>[\w .-]+?)(?P<kind>\s+(?:folder|directory))?", re.I)


def common(said: str, sh: str) -> str:
    """The command for what is asked for every day, "" for the rest."""
    if sh == "bash":
        return ""
    for pattern, ps, cmd in _COMMON:
        if re.fullmatch(pattern, said, re.I):
            return cmd if sh == "cmd" else ps
    if m := _MAKE.fullmatch(said):
        return f"mkdir {_quoted(m['name'].strip(' .'))}"
    if m := _CD.fullmatch(said):
        name = m["name"].strip(" .")
        if (to := _FOLDERS.get(name.lower())) is not None:
            home = "%USERPROFILE%" if sh == "cmd" else "~"
            return f"cd {home}\\{to}" if to else f"cd {home}"
        if m["kind"] or re.match(r"(?i)c\s?d\b|change", said):
            return f"cd {_quoted(name)}"
    return ""


def _quoted(name: str) -> str:
    return f'"{name}"' if " " in name else name


_SOUNDS = (
    (r"\bi\s*p\s*config\b", "ipconfig"), (r"\bpie\s*thon\b", "python"), (r"\bn\s?p\s?m\b", "npm"), (r"\b(?:get|git|gits)\s+(?=(?:status|commit|push|pull|add|log|clone|branch|checkout|diff|init|merge|stash|fetch)\b)", "git "),
    (r"\b(pip|python)\s*three\b", r"\g<1>3"), (r"\b(?:make|m\s?k)\s*dir\b", "mkdir"), (r"\bc\s?d\b", "cd"), (r"\bl\s?s\b", "ls"),
    (r"\s*\b(?:dash|minus|hyphen)\s+(?:dash|minus|hyphen)\s+", " --"), (r"\s+(?:dash|minus|hyphen)\s+(?=\w)", " -"), (r"\bdot\s+dot\b", ".."), (r"(?<=\w)\s+dot\s+(?=\w)", "."), (r"\bdot\s+(?=(?:env|git|\w+rc)\b)", "."),
    (r"\s+dot$", " ."), (r"\s*\bback\s*slash\s+", r"\\"), (r"\s*\b(?:forward\s+)?slash\s+", "/"), (r"\s+colon\s+(?=\w)", ":"), (r"\s+underscore\s+", "_"), (r"\s+equals\s+", "="), (r"\s+at\s+sign\s+", "@"),
)  # fmt: skip


def as_typed(said: str) -> str:
    """"python dash dash version" the way it is typed."""
    for pattern, typed in _SOUNDS:
        said = re.sub(pattern, typed, said, flags=re.I)
    return " ".join(said.split())


def dictated(said: str) -> str:
    """They say the command itself: nothing to work out."""
    typed = as_typed(said)
    m = _COMMAND.match(typed)
    if m is None or _SPEECH.search(typed) or len(typed.split()) > 8:
        return ""
    return m[0].lower() + typed[m.end() :]


def question(said: str, sh: str, title: str = "") -> list[tuple[str, str]]:
    name = {"powershell": "Windows PowerShell", "cmd": "Windows Command Prompt (cmd.exe, not PowerShell)", "bash": "bash"}[sh]
    system = (
        f"You turn what a person says into one {name} command. Reply with the command only, on one line, no explanation, no code fence. If they said the command itself, "
        'write that command the way it is typed ("I P config" is ipconfig, "dash dash" is --, "dot" is ., "slash" is /). Never delete or change anything they did not ask to. '
        "When it is no request for a terminal (small talk, a question about the world, something to click), reply NONE."
    )
    shots = [("find all the pdf files in here", {"powershell": "Get-ChildItem -Recurse -Filter *.pdf", "cmd": "dir /s /b *.pdf", "bash": "find . -name '*.pdf'"}[sh]), ("who was the first man on the moon", "NONE")]
    shots += [("git commit with the message fixed the login", 'git commit -m "fixed the login"'), ("click the second one", "NONE")]
    return [("system", system), *(x for a, b in shots for x in (("user", a), ("assistant", b))), ("user", said)]


def command_of(reply: str) -> str:
    """The one line of the reply; "" when there is none."""
    lines = [line.strip().strip("`").strip() for line in reply.strip().splitlines() if line.strip() and not line.strip().startswith("```")]
    if not lines or lines[0].upper().startswith("NONE") or len(lines[0]) > 300 or not lines[0].isprintable():
        return ""
    return re.sub(r"^(?:PS\s*)?[$>]\s+", "", lines[0])


_LOOKS = re.compile(
    r"(?:get-\w+|test-(?:connection|path|netconnection)|measure-object|select-(?:object|string)|sort-object|where-object|format-\w+|out-host|resolve-\w+|set-location|push-location|pop-location|"
    r"ls|dir|cd|chdir|cls|clear|clear-host|pwd|echo|write-(?:output|host)|cat|type|more|find|findstr|grep|head|tail|wc|sort|select|where|tree|date|ver|whoami|hostname|ipconfig|ping|tracert|nslookup|netstat|systeminfo|tasklist|"
    r"mkdir|md|explorer|start|ii|invoke-item|code|notepad|ps|"
    r"git\s+(?:status|log|diff|branch(?!\s+-d)|show|add|commit|fetch|pull|clone|init|remote(?:\s+-v)?|stash\s+list|push(?!.*(?:-f\b|--force|--delete|--mirror|\s:)))|"
    r"npm\s+(?:run|start|test|install|i|init|list|ls|version|view)|npx|pnpm|yarn|node|python3?|py|pip3?\s+(?:install|list|show|freeze)|uv|cargo|rustc|dotnet|java|javac|go|deno|bun|"
    r"docker\s+(?:ps|images|logs|version|info)|ollama\s+(?:list|ps|run|show|pull)|winget\s+(?:search|list|show)|ffmpeg|gh\s+(?:\w+\s+)?(?:list|view|status)|\S+\s+(?:--version|-v|--help))(?=\s|$)", re.I
)  # fmt: skip


def runs_at_once(command: str) -> bool:
    """It only looks, goes somewhere or makes something new. The rest waits
    for "run it"."""
    bare = re.sub(r"\"[^\"]*\"|'[^']*'", "x", command)
    if re.search(r">|\$\(|\$\{|%\w+%.*=|`|&(?!&)|\biex\b|\binvoke-expression\b|\s-(?:enc|force|recurse\s+-force)\b", bare, re.I):
        return re.fullmatch(r"echo %date% %time%", command) is not None
    return all(_LOOKS.match(part.strip()) for part in re.split(r"\|\||&&|[|;]", bare) if not re.match(r"\s*(?:%|foreach)", part, re.I) or "x" == part)
