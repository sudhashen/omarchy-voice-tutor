#!/usr/bin/env python3
"""Which actions the voice tutor may take without asking (decided with the user, 2026-12-20).

The line is not "needs root" but "can it be undone, and does it leave this machine?":

  free  runs at once. A card shows what and why; files it would change are backed up first.
  ask   Allow / Deny (a key, a click, or a spoken yes/no): deletes, secrets, anything sent
        to another machine or service, things that end the session or reinstall software.
  key   Allow needs a key press or click, never voice: administrator rights (sudo) and the
        truly destructive (disk tools, recursive delete).

classify(tool, input) -> {"tier", "why", "title", "command", "backups": [paths]}
Pattern matching cannot be perfect (a script on disk can do anything), which is why free
actions are backed up and logged rather than trusted blindly.
"""
import os
import re
import shlex

HOME = os.path.expanduser("~")
SCRATCH = ("/tmp/", "/var/tmp/", os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/run/user/1000"), ""))
MAX_BACKUP = 5 * 1024 * 1024

SECRET = re.compile(r"(\.ssh\b|\.gnupg\b|\.env\b|\.netrc\b|credentials|id_(rsa|ed25519|ecdsa)|keyring|"
                    r"\.config/apify|\bpasswd\b|\bshadow\b|password-store|secret[-_]?tool|\btoken\b)", re.I)
SYSTEM_PATH = re.compile(r"^/(etc|usr|boot|var|opt|root|bin|sbin|lib\w*|sys|proc|dev)(/|$)")
PIPE_TO_SHELL = re.compile(r"\|\s*(sudo\s+)?(ba|z|da)?sh\b")
INLINE_RISK = re.compile(r"(\brm\b|rmtree|os\.remove|os\.unlink|\.unlink\(|shutil\.move|subprocess|os\.system|"
                         r"requests\.(post|put|delete|patch)|smtplib|urlopen\(.*data|child_process|fs\.(rm|unlink))")
SEPARATORS = {";", "&&", "||", "|", "&", "|&", "(", ")"}
WRAPPERS = {"time", "nohup", "env", "command", "exec", "nice", "ionice", "stdbuf", "setsid", "xargs", "builtin"}
ROOT = {"sudo", "pkexec", "su", "doas", "run0"}
DISK = {"shred", "dd", "fdisk", "sfdisk", "parted", "wipefs", "cryptsetup", "blkdiscard", "mkswap"}
NETWORK = {"ssh", "scp", "sftp", "mail", "mailx", "msmtp", "sendmail", "mutt", "neomutt", "ftp", "nc", "ncat", "telnet"}
SESSION = {"reboot", "shutdown", "poweroff", "halt"}
INTERPRETERS = {"python", "python3", "node", "perl", "ruby", "bash", "sh", "zsh", "php"}
WRITERS = {"sed", "perl", "tee", "mv", "cp", "install", "ln", "chmod", "chown", "truncate", "patch", "touch", "sort"}
RANK = {"free": 0, "ask": 1, "key": 2}


def _in_scratch(path):
    p = os.path.abspath(os.path.expanduser(path))
    return any((p + "/").startswith(s) for s in SCRATCH if s)


def _existing_file(tok):
    if not tok or tok.startswith("-") or len(tok) > 400:
        return None
    p = os.path.abspath(os.path.expanduser(tok))
    try:
        if os.path.isfile(p) and not os.path.islink(p) and os.path.getsize(p) <= MAX_BACKUP and not _in_scratch(p):
            return p
    except OSError:
        pass
    return None


def _segments(cmd):
    """Split a shell line into simple commands: [(tokens, [redirect targets])]. None if unparsable."""
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        toks = list(lex)
    except ValueError:
        return None
    segs, cur, red = [], [], []
    it = iter(toks)
    for t in it:
        if t in SEPARATORS or t == "\n":
            if cur or red:
                segs.append((cur, red))
            cur, red = [], []
        elif t in (">", ">>", ">|", "&>", "&>>") or re.fullmatch(r"\d*>>?", t):
            target = next(it, "")
            if target and not target.startswith("&") and target != "/dev/null":
                red.append(target)
        elif t in ("<", "<<", "<<<"):
            next(it, "")
        else:
            cur.append(t)
    if cur or red:
        segs.append((cur, red))
    return segs


def _strip(tokens):
    """Drop VAR=value prefixes and wrapper commands; return (verb, args)."""
    t = list(tokens)
    while t:
        head = os.path.basename(t[0])
        if re.fullmatch(r"[A-Za-z_]\w*=.*", t[0]):
            t.pop(0)
        elif head == "timeout":
            t = t[1:]
            while t and (t[0].startswith("-") or re.fullmatch(r"[\d.]+[smhd]?", t[0])):
                t.pop(0)
        elif head in WRAPPERS:
            t.pop(0)
            while t and t[0].startswith("-"):
                t.pop(0)
        else:
            return head, t[1:]
    return "", []


def _flags(args):
    short = "".join(a[1:] for a in args if re.fullmatch(r"-[A-Za-z]+", a))
    return short, {a.split("=")[0] for a in args if a.startswith("--")}


def _bash_segment(verb, args, raw_segment):
    """-> (tier, why) for one simple command."""
    short, long = _flags(args)
    words = [a for a in args if not a.startswith("-")]
    sub = words[0] if words else ""
    if verb in ROOT:
        return "key", "it needs administrator rights"
    if verb in DISK or verb.startswith("mkfs"):
        return "key", "it works directly on a disk"
    if verb == "rm":
        if words and all(_in_scratch(w) for w in words):
            return "free", ""
        if "r" in short or "R" in short or "--recursive" in long:
            return "key", "it deletes whole folders for good"
        return "ask", "it deletes files for good"
    if verb in ("rmdir", "unlink", "truncate"):
        return ("free", "") if words and all(_in_scratch(w) for w in words) else ("ask", "it removes or empties files")
    if verb == "find" and ("-delete" in args or ("-exec" in args and "rm" in args)):
        return "ask", "it deletes the files it finds"
    if verb in ("chmod", "chown") and ("R" in short or "--recursive" in long):
        return "key", "it changes permissions on whole folders"
    if verb == "git":
        if sub == "clean":
            return "key", "it deletes untracked files for good"
        if sub == "push":
            return "ask", "it sends changes to GitHub"
        if (sub == "reset" and "--hard" in long) or sub in ("rebase", "restore") \
                or (sub == "checkout" and ("--" in args or "." in words[1:])) \
                or (sub == "branch" and "D" in short) or (sub == "stash" and set(words[1:2]) & {"drop", "clear"}):
            return "ask", "it can throw away uncommitted work"
        return "free", ""
    if verb in NETWORK:
        return "ask", "it reaches another machine"
    if verb == "rsync" and any(re.match(r"^[\w.@-]+:", w) for w in words):
        return "ask", "it copies files to or from another machine"
    if verb in ("curl", "wget", "http", "https"):
        upload = set("dFT") & set(short) or long & {"--data", "--data-raw", "--data-binary", "--data-urlencode", "--form",
                                                    "--upload-file", "--post-data", "--post-file", "--json"}
        method = re.search(r"(-X|--request|--method)[ =]?\s*(POST|PUT|PATCH|DELETE)", raw_segment, re.I)
        if upload or method or (verb in ("http", "https") and sub.upper() in ("POST", "PUT", "PATCH", "DELETE")):
            return "ask", "it sends data to a website"
        return "free", ""
    if verb == "gh":
        if re.search(r"\b(create|comment|merge|close|delete|edit|review|reopen|upload|sync|fork|rename|transfer)\b", raw_segment) \
                or (sub == "api" and re.search(r"(-X|--method|-f\b|-F\b|--field|--raw-field|--input)", raw_segment)):
            return "ask", "it changes something on GitHub"
        return "free", ""
    if verb in SESSION or (verb == "systemctl" and set(words) & {"reboot", "poweroff", "halt", "suspend", "hibernate", "kexec"}) \
            or (verb == "loginctl" and sub.startswith(("terminate", "kill"))) \
            or (verb == "hyprctl" and "exit" in words):
        return "ask", "it ends or suspends your session"
    if verb in ("pacman", "yay", "paru") and re.search(r"-(S|R|U)", " ".join(a for a in args if a.startswith("-"))):
        return "ask", "it installs or removes software"
    if verb == "omarchy" and sub in ("pkg", "update", "reinstall", "refresh", "install", "remove", "restore", "migrate"):
        return "ask", "it changes installed software or resets a config to defaults"
    if verb == "crontab" and "r" in short:
        return "ask", "it removes your scheduled jobs"
    if verb in INTERPRETERS and ({"c", "e"} & set(short)) and INLINE_RISK.search(raw_segment):
        return "ask", "the inline script deletes, moves or sends something"
    return "free", ""


def classify(tool, inp):
    inp = inp or {}
    out = {"tier": "free", "why": "", "title": "", "command": "", "backups": []}

    def bump(tier, why):
        if RANK[tier] > RANK[out["tier"]]:
            out["tier"], out["why"] = tier, why

    if tool == "Bash":
        cmd = inp.get("command", "") or ""
        out["command"] = cmd
        out["title"] = (inp.get("description") or "").strip() or "Run a command"
        if PIPE_TO_SHELL.search(cmd):
            bump("key", "it runs a downloaded or generated script directly")
        if SECRET.search(cmd):
            bump("ask", "it touches passwords, keys or tokens")
        segs = _segments(cmd)
        if segs is None:   # unbalanced quotes etc: cannot read it, so ask
            bump("ask", "the command could not be read reliably")
            return out
        for tokens, redirects in segs:
            verb, args = _strip(tokens)
            if verb:
                bump(*_bash_segment(verb, args, " ".join(tokens)))
            for target in redirects:
                if SYSTEM_PATH.match(os.path.abspath(os.path.expanduser(target))):
                    bump("ask", "it writes to a system file")
                p = _existing_file(target)
                if p:
                    out["backups"].append(p)
            if verb in WRITERS and (verb not in ("sed", "perl", "sort") or re.search(r"(^|\s)-\w*[io]", " ".join(args))):
                for a in args:
                    p = _existing_file(a)
                    if p:
                        out["backups"].append(p)
        out["backups"] = list(dict.fromkeys(out["backups"]))[:20]
        return out

    if tool in ("Edit", "MultiEdit", "Write", "NotebookEdit"):
        path = inp.get("file_path") or inp.get("notebook_path") or ""
        full = os.path.abspath(os.path.expanduser(path))
        short = "~" + full[len(HOME):] if full.startswith(HOME) else full
        exists = os.path.exists(full)
        out["command"] = short
        out["title"] = (f"Replace the file {short}" if exists else f"Create the file {short}") if tool == "Write" \
            else f"Change the file {short}"
        if SYSTEM_PATH.match(full):
            bump("ask", "it changes a system file")
        if SECRET.search(full):
            bump("ask", "it changes a file that holds passwords, keys or tokens")
        p = _existing_file(full)
        if p:
            out["backups"].append(p)
        return out

    if tool in ("WebFetch", "WebSearch", "Read", "Grep", "Glob"):
        out["title"] = f"Open the web page {inp.get('url', '')}" if tool == "WebFetch" else f"Use {tool}"
        out["command"] = inp.get("url", "") or ""
        return out

    out.update(tier="key", why="it is a tool the tutor has no rule for", title=f"Use {tool}",
               command=str(inp)[:300])
    return out
