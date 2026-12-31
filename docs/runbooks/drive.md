# T0-02: encrypted volumes on the archive drive

Plan §2d, "Two volumes, by who may read them" (A-072, A-084, A-088, A-096). You run this yourself, at the Mac, from your own
account. Agents never do.

**What it does.** Today everything lies on one unencrypted volume, `Expansion`, on which macOS ignores who owns a file. Afterwards
the same drive has these volumes, each encrypted with its own passphrase, each with file ownership on:

| Volume | Holds | Who can read it |
|---|---|---|
| `Strathe_Open` | your own and public data (the group `open` of your classes file) | every account on the Mac, also `strathe-agent` |
| `Strathe_Private` | the group `owner_private`: private records, move logs, run records | you |
| `Strathe_Partner_A`, `Strathe_Partner_B` | one partner each, so that one can be destroyed without the others | you |

**How to use it.** Run one command, compare what it prints with **Expect**, and only then go on. If it prints something else, stop
there; the **Undo** line of that step says how to go back. Until step 9 nothing on the old volume is changed, except by step 4b,
which you may not need. Words in capitals, such as `DISK`, are for you to replace. Never type a passphrase into a command: every
command here asks for it, and shows nothing while you paste it.

**Time.** Tens of GB in many small files: allow an evening. Steps 6, 7 and 8 run alone. Plug the Mac into power.

**What was tried.** The orchestrator ran the steps on made-up disk images on macOS 26.5.1, on 30 Dec 2026, never on the drive; the table
at the end has the results. **Not tried yet, because they need your password: steps 5c, 5d and 10.** Read their **Expect** lines with care.
Another version of macOS can word its answers differently.

---

## Before you start

- **T0-01 is done:** `archive_copy.py run` ended with `VERIFIED`. Step 3 checks that and stops otherwise.
- **No agent runs on the Mac** until step 9 is finished, whenever the drive is attached. The old volume is readable by every account
  until it is gone. This must print nothing:
  ```bash
  ps -U strathe-agent -o pid=
  ```
- **Make one new passphrase for each volume in your password manager,** at least 20 characters, generated, all different, and
  different from those of the cloud copy. Save each there **before** you use it. Check that the manager's recovery kit is printed and
  kept elsewhere (A-088). Without its passphrase a volume can't be read by anyone, ever.
- **Copy your classes file's path.** It is `~/strathe_private_pending/archive_classes.json` unless you chose another in T0-01.

---

## 1. Look at the drive (changes nothing)

**1a.** Plug the drive in.
```bash
diskutil info /Volumes/Expansion
```
**Expect** a list of facts. Write down four of them:

| Line | What it means |
|---|---|
| `Device Identifier` | such as `disk5s2`. Below it is called `OLD` |
| `File System Personality` | decides step 4 |
| `Device Location` | must say `External`. **If it says `Internal`, stop:** it is the wrong disk |
| `Container Free Space` (APFS), or `Volume Free Space` (HFS+) | must be more than `Volume Used Space`, because both copies are on the drive for a while |

**1b.** Which volumes does the drive have already?
```bash
diskutil list external
```
**Expect** the drive with `Expansion` on it. **Stop** if you see a volume named `Strathe_...` that you didn't make in an earlier try, or
other volumes that you don't know.

**1c.** Is the old volume sound? It can take some minutes. **The volume disappears from Finder while it is checked,** and comes back afterwards.
```bash
diskutil verifyVolume /Volumes/Expansion
```
**Expect** a last line such as `Finished file system verification`, and before it that the volume `appears to be OK`. **Stop** at any
error: a failing drive is no place for the only local copy. Tell the orchestrator.

`ls /Volumes/Expansion` must work again now. If it doesn't: `diskutil mount OLD`

**1d.** What lies on the old volume beside `Strathe_Data`? Step 9 deletes the **whole** volume, and the cloud copy holds only
`Strathe_Data`:
```bash
ls -lA /Volumes/Expansion
```
**Expect** `Strathe_Data`, and perhaps these, which are macOS's own and may go: `.Spotlight-V100`, `.fseventsd`, `.TemporaryItems`,
`.DocumentRevisions-V100`, `.apdisk`, `.DS_Store`. In `.Trashes` is what you have put in the trash: look there in Finder. **Everything else is
yours.** Step 6b copies it, and step 9 doesn't begin before each of these has a copy.

**Undo:** nothing to undo.

---

## 2. Save the helper (writes only into your home folder)

It checks, copies and verifies, by the same rules as T0-01's script, and prints group names and counts, never a file name. A list of
files with a problem goes into the folder below, which only you can read.

**2a.** Go to your own checkout of `main` (not an agent's), and bring it up to date. Stay in this folder and in this window for all later
steps:
```bash
cd YOUR_CHECKOUT && git switch main && git pull --ff-only
```
**2b.** Paste this whole block at once:
````bash
mkdir -p -m 700 ~/strathe_private_pending/t0-02 && cat > ~/strathe_private_pending/t0-02/drive.py <<'END_OF_HELPER'
"""T0-02's helper: see docs/runbooks/drive.md. Run from the root of a checkout of main."""
import argparse, glob, hashlib, json, os, plistlib, shutil, stat, subprocess, sys, unicodedata

sys.path.append(os.path.join(os.getcwd(), "scripts", "archive"))
import archive_copy as ac

VOLUMES = "/Volumes"
OLD_VOLUME, DATA = "Expansion", "Strathe_Data"
BESIDE = "Beside_Strathe_Data"                          # on a new volume: what lay on the old one beside its data folder
SYSTEM = {".Spotlight-V100", ".fseventsd", ".TemporaryItems", ".DocumentRevisions-V100", ".apdisk", ".DS_Store", ".Trashes"}      # macOS's own
RUNS = "04_cloud/archive_runs"                          # T0-01's run records: in no manifest, by design
PART = ".t0-02.part"
WORK = os.path.dirname(os.path.abspath(__file__))
KEEP_FREE = 5 * 10**9


def stop(text):
    raise ac.Refused(text)


def volume(group):
    return {"open": "Strathe_Open", "owner_private": "Strathe_Private"}.get(group) or "Strathe_" + group.title()


def problems(what, names):
    p = os.path.join(WORK, "problems.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(names) + "\n")
    stop(f"{len(names)} files {what}. Their names are in {p}; don't send that file to anyone")


def tree(root):
    """Every file and link below root, but for macOS's own."""
    out = []
    def failed(e):
        raise e
    for d, dirs, files in os.walk(root, onerror=failed):
        out += [os.path.relpath(os.path.join(d, x), root) for x in dirs if os.path.islink(os.path.join(d, x))]
        dirs[:] = [x for x in dirs if not ac.OS_FILES.fullmatch(x) and not os.path.islink(os.path.join(d, x))]
        out += [os.path.relpath(os.path.join(d, x), root) for x in files if not ac.OS_FILES.fullmatch(x)]
    return out


def is_run(rel):
    return rel.startswith(RUNS + "/")


def old(classes_path):
    """(root, manifest, {group: files}, the manifest's group), all checked."""
    root = os.path.join(VOLUMES, OLD_VOLUME, DATA)
    man = os.path.join(root, ac.MANIFEST_NAME)
    if not os.path.isfile(man):
        stop(f"no {ac.MANIFEST_NAME} in {root}: is the drive attached?")
    if ac.inside_git(classes_path):
        stop("the classes file is inside a Git working tree")
    with open(man, "rb") as f:
        raw = f.read()
    with open(classes_path, encoding="utf-8") as f:
        classes = ac.load_classes(f.read())
    manifest = ac.parse_manifest(raw.decode("utf-8"))
    groups = ac.classify([*manifest, ac.MANIFEST_NAME], classes)
    own = next(g for g, files in groups.items() if ac.MANIFEST_NAME in files)
    if own != "owner_private":
        stop(f"{ac.MANIFEST_NAME} must be in the group owner_private of the classes file")
    groups[own].remove(ac.MANIFEST_NAME)
    return root, hashlib.sha256(raw).hexdigest(), manifest, {g: f for g, f in groups.items() if f or g == own}, own


def beside():
    """{path: "file", "link", "folder" (an empty one) or "unreadable"}: all that step 9 would delete with the old volume and that isn't in its
    data folder. Only macOS's own names at the top are left out, and .DS_Store. What can't be read is never taken for nothing."""
    top, out = os.path.join(VOLUMES, OLD_VOLUME), {}

    def look(rel):
        p = os.path.join(top, rel)
        try:
            mode = os.lstat(p).st_mode
            if stat.S_ISLNK(mode):
                out[rel] = "link"
            elif stat.S_ISREG(mode):
                with open(p, "rb"):
                    out[rel] = "file"
            elif stat.S_ISDIR(mode):
                inside = [x for x in os.listdir(p) if x != ".DS_Store"]
                if not inside:
                    out[rel] = "folder"
                for x in inside:
                    look(os.path.join(rel, x))
            else:
                out[rel] = "unreadable"
        except OSError:
            out[rel] = "unreadable"
    for x in sorted(os.listdir(top)):
        if x != DATA and x not in SYSTEM:
            look(x)
    return out


def same(a, b, kind):
    try:
        if kind == "link":
            return os.path.islink(b) and os.readlink(a) == os.readlink(b)
        if kind == "folder":
            return os.path.isdir(b) and not os.path.islink(b)
        return kind == "file" and stat.S_ISREG(os.lstat(b).st_mode) and ac.sha256_file(a) == ac.sha256_file(b)
    except OSError:
        return False


def without_a_copy(found, groups):
    a = os.path.join(VOLUMES, OLD_VOLUME)
    return [r for r, kind in found.items() if not any(same(os.path.join(a, r), os.path.join(VOLUMES, volume(g), BESIDE, r), kind) for g in groups)]


def trash():
    """What the owner should know about the old volume's trash."""
    n, top = 0, os.path.join(VOLUMES, OLD_VOLUME, ".Trashes")
    if not os.path.lexists(top):
        return
    try:
        folders = os.listdir(top)
    except OSError:
        folders = [str(os.getuid())]                    # macOS lets nobody list it, but everybody open his own part
    try:
        for x in folders:
            p = os.path.join(top, x)
            if os.path.isdir(p):
                n += len([y for y in os.listdir(p) if y != ".DS_Store"])
    except FileNotFoundError:
        pass
    except OSError:
        print("NOTE: the old volume's trash can't be read. Look into it in Finder; step 9 deletes it too")
        return
    if n:
        print(f"NOTE: {n} things lie in the old volume's trash. They have no copy, and step 9 deletes them too")


def check(classes_path, room=True):
    root, digest, manifest, groups, _ = old(classes_path)
    records = []
    for p in glob.glob(os.path.join(root, RUNS, "t0-01_*.json")):
        with open(p, encoding="utf-8") as f:
            records.append(json.load(f))
    if not any(r.get("result") == "VERIFIED" and r.get("manifest_sha256") == digest for r in records):
        stop("no run of T0-01 is VERIFIED for the manifest as it is now. Finish T0-01 first; nothing may be moved before")
    have = tree(root)
    links = [r for r in have if os.path.islink(os.path.join(root, r))]
    if links:
        problems("on the old volume are links and not files", links)
    extra = [r for r in have if r not in manifest and r != ac.MANIFEST_NAME and not is_run(r)]
    if extra:
        problems("on the old volume aren't in the manifest, so they are in no copy either", extra)
    gone = sorted(set(manifest) - set(have))
    if gone:
        problems("in the manifest aren't on the old volume", gone)
    seen = {}
    for r in manifest:
        seen.setdefault(unicodedata.normalize("NFD", r).casefold(), []).append(r)
    same = [r for v in seen.values() if len(v) > 1 for r in v]
    if same:
        problems("have names that differ only in case, which the new volumes can't tell apart", same)
    found, top = beside(), os.path.join(VOLUMES, OLD_VOLUME)
    if found:
        with open(os.path.join(WORK, "beside.txt"), "w", encoding="utf-8") as f:
            f.write("".join(f"{kind}  {r}\n" for r, kind in found.items()))
        print(f"NOTE: {len(found)} things lie on the old volume beside {DATA}, {list(found.values()).count('unreadable')} of them unreadable. "
              f"They are in no copy, not in the cloud either. Their names are in {os.path.join(WORK, 'beside.txt')}. Step 6b copies them")
    trash()
    print(f"{'group':16} {'volume':20} {'files':>9} {'GB':>9}")
    total = 0
    for g, files in groups.items():
        size = sum(os.path.getsize(os.path.join(root, r)) for r in files)
        total += size
        print(f"{g:16} {volume(g):20} {len(files):9,} {size / 1e9:9.2f}")
    free = shutil.disk_usage(root).free
    total += sum(os.lstat(os.path.join(top, r)).st_size for r, kind in found.items() if kind == "file")
    print(f"together {total / 1e9:.2f} GB; free on the drive {free / 1e9:.2f} GB")
    if room and free * 10 < total * 11:
        stop("not enough room for a second copy on the drive, plus 10%")
    print("OK: T0-01's copy is verified for this manifest, and every file has one volume")


def ready(group):
    """The volume is attached, encrypted, with ownership on, and closed to others if it is restricted. Returns its data folder."""
    mount = os.path.join(VOLUMES, volume(group))
    if not os.path.ismount(mount):
        stop(f"{volume(group)} isn't attached")
    r = subprocess.run(["diskutil", "info", "-plist", mount], capture_output=True)
    d = plistlib.loads(r.stdout) if r.returncode == 0 else {}
    if d.get("Encryption") is not True or d.get("EncryptionThisVolumeProper") is not True or d.get("CryptoMigrationOn") is True:
        stop(f"{volume(group)} isn't (fully) encrypted")
    if d.get("GlobalPermissionsEnabled") is not True:
        stop(f"{volume(group)} ignores file ownership: do step 5c again")
    s = os.stat(mount)
    if s.st_uid != os.getuid() or stat.S_IMODE(s.st_mode) != (0o755 if group == "open" else 0o700):
        stop(f"{volume(group)} has another owner or other rights than step 5d sets")
    return os.path.join(mount, DATA), d.get("VolumeUUID")


def copy(group, classes_path):
    source, digest, manifest, groups, own = old(classes_path)
    if group not in groups:
        stop(f"the groups are {', '.join(groups)}")
    root, _ = ready(group)
    folder, plain = (0o755, 0o444) if group == "open" else (0o700, 0o400)
    os.umask(0o777 & ~folder)
    os.makedirs(root, exist_ok=True)
    files, bad = groups[group], []
    if group == own:
        files = files + [r for r in tree(source) if is_run(r)]
    size = sum(os.path.getsize(os.path.join(source, r)) for r in files)
    if shutil.disk_usage(root).free * 10 < size * 11:
        stop("not enough room for this group, plus 10%")
    part = os.path.join(root, PART)
    for n, r in enumerate(files, 1):
        a, b = os.path.join(source, r), os.path.join(root, r)
        want = manifest.get(r) or ac.sha256_file(a)     # a run record is in no manifest
        if not os.path.lexists(b) or os.path.islink(b) or ac.sha256_file(b) != want:
            os.makedirs(os.path.dirname(b), exist_ok=True)
            if os.path.lexists(part):
                os.remove(part)
            shutil.copyfile(a, part)
            if ac.sha256_file(part) != want:
                bad.append(r)
                continue
            s = os.stat(a)
            os.utime(part, ns=(s.st_atime_ns, s.st_mtime_ns))
            os.replace(part, b)
        os.chmod(b, plain)
        if n % 5000 == 0:
            print(f"{n:,} of {len(files):,}", flush=True)
    if os.path.lexists(part):
        os.remove(part)
    if bad:
        problems("on the old volume differ from the manifest or can't be read back", bad)
    text = "".join(f"{manifest[r]}  {r}\n" for r in sorted(groups[group]))
    with open(part, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(part, os.path.join(root, ac.MANIFEST_NAME))
    os.sync()
    print(f"COPIED {group}: {len(groups[group]):,} files. Not proved yet: eject, attach again, then verify")


def copy_beside(group, name, classes_path):
    """What lies beside the data folder, or one part of it, to this group's volume, outside its data folder, so that its manifest stays true."""
    _, _, _, groups, _ = old(classes_path)
    if group not in groups:
        stop(f"the groups are {', '.join(groups)}")
    root, _ = ready(group)
    top, to = os.path.join(VOLUMES, OLD_VOLUME), os.path.join(os.path.dirname(root), BESIDE)
    found = {r: kind for r, kind in beside().items() if name is None or r == name or r.startswith(name + "/")}
    if not found:
        stop("there is nothing of this name beside the data folder" if name else "there is nothing beside the data folder")
    unreadable = [r for r, kind in found.items() if kind == "unreadable"]
    if unreadable:
        problems("beside the data folder can't be read", unreadable)
    if shutil.disk_usage(root if os.path.isdir(root) else os.path.dirname(root)).free * 10 < 11 * sum(os.lstat(os.path.join(top, r)).st_size for r in found):
        stop("not enough room for them, plus 10%")
    folder = 0o755 if group == "open" else 0o700
    os.umask(0o777 & ~folder)
    os.makedirs(to, exist_ok=True)
    part, bad = os.path.join(to, PART), []
    for r, kind in found.items():
        a, b = os.path.join(top, r), os.path.join(to, r)
        if same(a, b, kind):
            continue
        os.makedirs(b if kind == "folder" else os.path.dirname(b), exist_ok=True)
        if kind == "folder":
            continue
        if os.path.lexists(part):
            os.remove(part)
        if kind == "link":
            os.symlink(os.readlink(a), part)
        else:
            shutil.copyfile(a, part)
            s = os.stat(a)
            os.utime(part, ns=(s.st_atime_ns, s.st_mtime_ns))
            os.chmod(part, (0o444 if group == "open" else 0o400) | (s.st_mode & 0o100))
        if same(a, part, kind):
            os.replace(part, b)
        else:
            bad.append(r)
    if os.path.lexists(part):
        os.remove(part)
    if bad:
        problems("beside the data folder can't be copied exactly", bad)
    os.sync()
    print(f"COPIED: {len(found)} things from beside the data folder to {volume(group)}/{BESIDE}. They have no cloud copy")


def verify(group):
    """Reads every file. Returns {path: hash}."""
    root, uuid = ready(group)
    with open(os.path.join(root, ac.MANIFEST_NAME), encoding="utf-8") as f:
        text = f.read()
    manifest = ac.parse_manifest(text) if text.strip() else {}
    have = {r for r in tree(root) if r != ac.MANIFEST_NAME and not is_run(r)}
    if set(manifest) - have:
        problems(f"are missing on {volume(group)}", sorted(set(manifest) - have))
    if have - set(manifest):
        problems(f"on {volume(group)} aren't in its manifest", sorted(have - set(manifest)))
    bad = []
    for n, (r, want) in enumerate(manifest.items(), 1):
        p = os.path.join(root, r)
        s = os.lstat(p)
        if not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & (0o022 if group == "open" else 0o077) \
                or ac.sha256_file(p) != want:
            bad.append(r)
        if n % 5000 == 0:
            print(f"{n:,} of {len(manifest):,}", flush=True)
    if bad:
        problems(f"on {volume(group)} are damaged, or have another owner or other rights than they should", bad)
    print(f"VERIFIED {group}: {len(manifest):,} files. Volume ID {uuid}")
    return manifest


def all_there(classes_path):
    """Before the old volume may go: every volume verified again, and together they are the old manifest, each file on its own volume."""
    source, _, manifest, groups, own = old(classes_path)
    check(classes_path, room=False)
    for g, files in groups.items():
        if verify(g) != {r: manifest[r] for r in files}:
            stop(f"the manifest of {volume(g)} isn't what the old one says for this group")
    new, _ = ready(own)
    for r in tree(source):
        if is_run(r) and not (os.path.isfile(os.path.join(new, r)) and
                              ac.sha256_file(os.path.join(new, r)) == ac.sha256_file(os.path.join(source, r))):
            stop(f"a run record of T0-01 isn't on {volume(own)}: copy that group again")
    found = beside()
    left = without_a_copy(found, groups)
    if left:
        problems(f"or other things beside {DATA} have no identical copy on a new volume (step 6b)", left)
    print(f"beside {DATA}: {len(found)} things, each with an identical copy")
    print(f"ALL THERE: {len(manifest):,} files on {len(groups)} volumes. The old volume may go, if you decide so")


def overwrite():
    """Fills the drive's free space, but for KEEP_FREE, through an encrypted volume, and frees it again."""
    if os.path.lexists(os.path.join(VOLUMES, OLD_VOLUME)):
        stop("the old volume is still there")
    root, _ = ready("owner_private")
    p, block, n = os.path.join(root, PART), os.urandom(1 << 24), 0
    try:
        with open(p, "wb") as f:
            while shutil.disk_usage(root).free > KEEP_FREE + len(block):
                f.write(block)
                n += 1
                if n % 64 == 0:
                    f.flush()
                    os.fsync(f.fileno())
                if n % 6000 == 0:
                    print(f"{n * len(block) / 1e9:,.0f} GB", flush=True)
    finally:
        if os.path.lexists(p):
            os.remove(p)
    print(f"OVERWRITTEN: {n * len(block) / 1e9:,.1f} GB. About {KEEP_FREE / 1e9:.0f} GB were left out")


def main():
    a = argparse.ArgumentParser()
    a.add_argument("command", choices=["check", "copy", "copy-beside", "verify", "all-there", "overwrite"])
    a.add_argument("group", nargs="?")
    a.add_argument("name", nargs="?", help="for copy-beside: only this file or folder")
    a.add_argument("--classes", default=os.path.expanduser("~/strathe_private_pending/archive_classes.json"))
    x = a.parse_args()
    if (x.command in ("copy", "copy-beside", "verify")) != bool(x.group) or x.name and x.command != "copy-beside":
        a.error("copy, copy-beside and verify need a group, the others none, and only copy-beside takes a name")
    try:
        ac._guard_agents()
        {"check": lambda: check(x.classes), "copy": lambda: copy(x.group, x.classes),
         "copy-beside": lambda: copy_beside(x.group, x.name, x.classes), "verify": lambda: verify(x.group),
         "all-there": lambda: all_there(x.classes), "overwrite": overwrite}[x.command]()
    except (ac.Refused, OSError, ValueError) as e:
        sys.exit(f"STOP: {e}")


if __name__ == "__main__":
    main()
END_OF_HELPER
````
**Expect** nothing. If your classes file has another place, add `--classes PATH` to every `check`, `copy` and `all-there` below.

**Undo:** `rm -r ~/strathe_private_pending/t0-02`

---

## 3. Is the cloud copy good, and does every file have a place? (changes nothing)

```bash
python3 ~/strathe_private_pending/t0-02/drive.py check
```
**Expect** a table of groups, volumes, files and GB, and as last line
`OK: T0-01's copy is verified for this manifest, and every file has one volume`. A line that begins with `NOTE` tells you what lies beside
`Strathe_Data` or in the trash. It doesn't stop you here.

**If it says `STOP`:**

| It says | Do |
|---|---|
| `no run of T0-01 is VERIFIED` | finish T0-01 first, or run it again if the manifest has changed since |
| files `aren't in the manifest` | they are in no copy. Look at the list. Add what you want to keep to the manifest and run T0-01 again, or delete it yourself |
| files in the manifest `aren't on the old volume` | bring them back with `archive_copy.py restore` (its README) |
| `names that differ only in case` | tell the orchestrator |
| `strathe-agent is running` | quit the orchestrator and leave that account's terminal |

**Undo:** nothing to undo.

---

## 4. Get a container for the new volumes

It depends on `File System Personality` in step 1a.

| It said | Do |
|---|---|
| `APFS` or `Case-sensitive APFS` | **4a** |
| `Journaled HFS+` | **4b, then 4a** |
| anything else, such as `ExFAT`, `NTFS` or `MS-DOS` | **Stop.** Such a volume can't be converted, and making room would mean erasing the drive while the cloud holds the only copy. That is a decision of its own. Tell the orchestrator |

**4a.** Find the container:
```bash
diskutil info /Volumes/Expansion | grep "APFS Container"
```
**Expect** one line that ends in a name such as `disk5`. Below it is called `CONTAINER`. Check that it is on the external drive:
```bash
diskutil info CONTAINER | grep "Device Location"
```
**Expect** `External`. **If it says `Internal`, stop.**

**4b. Only for `Journaled HFS+`.** This changes the old volume's format in place and keeps its files. It is the one step before 9 that
touches the old volume, and it can't be taken back. If it fails half-way, the data come back from the cloud copy; that is why step 3
had to pass. First a rehearsal, with `OLD` from step 1a:
```bash
diskutil apfs convert OLD -dryrun
```
**Expect** that it finishes without an error. **Stop** otherwise. `/Volumes/Expansion` is
normally still there. If it isn't, that does no harm: the next command takes the device and not the folder, and `diskutil mount OLD` brings
it back. Then, with the Mac on
power and nobody touching the cable:
```bash
diskutil apfs convert OLD
```
**Expect** that it finishes without an error, and that `/Volumes/Expansion` is there. **Its device can have another name now, so forget `OLD`;** step
9b looks it up again. Do step 3 again; it must still say `OK`. Then do 4a.

**Undo:** 4a has nothing to undo. 4b can't be undone, and needn't be.

---

## 5. Make the volumes, one at a time

Do 5a to 5f for **each** volume of the table that step 3 printed, with its name in place of `VOLUME`.

**5a.** Make it. It asks `Passphrase:` and then `Repeat passphrase:`; paste it from your password manager both times:
```bash
diskutil apfs addVolume CONTAINER APFS VOLUME -passprompt
```
**Expect** `Finished APFS operation` as last line, and a new volume in Finder. If a window offers to remember the password in your keychain,
don't let it for a restricted volume. **If the new volume is on another disk than `CONTAINER`, stop.**

**5b.** Does the saved passphrase really open it? Lock it; it says that the volume is `unmounted and locked`:
```bash
diskutil apfs lockVolume /Volumes/VOLUME
```
then find its device; it is the line with this name, for example `disk5s3`:
```bash
diskutil apfs list CONTAINER
```
and unlock it with the passphrase **pasted from the password manager**, not from the clipboard of before:
```bash
diskutil apfs unlockVolume DEVICE
```
**Expect** that it is unlocked and mounted. **If the passphrase is refused,** it was saved wrongly: undo this volume and begin again at 5a.
Nothing is lost, as the volume is empty.

**5c.** Turn file ownership on. It asks for your Mac login password:
```bash
sudo diskutil enableOwnership /Volumes/VOLUME
```
**Expect** that ownership is enabled. This Mac remembers it for this volume. Another Mac doesn't: there you do 5c again, first.

**5d.** Make it yours. **For `Strathe_Open`:**
```bash
sudo chown "$(id -un)":staff /Volumes/Strathe_Open && chmod 755 /Volumes/Strathe_Open
```
**For every other volume:**
```bash
sudo chown "$(id -un)":staff /Volumes/VOLUME && chmod 700 /Volumes/VOLUME
```
**Expect** nothing.

**5e.** Look at the result:
```bash
ls -lde /Volumes/VOLUME
```
**Expect** one line that begins with `drwx------` (for `Strathe_Open`: `drwxr-xr-x`), with your account's name in it. An `@` right after
that is harmless. **A `+` there, or a second line that begins with `0:`, is an extra rule that can let others in: stop.**

**5f.** Note the volume's name and its `Volume UUID` next to its passphrase in the password manager. `archive_pull.py` asks for it later:
```bash
diskutil info /Volumes/VOLUME | grep "Volume UUID"
```

**Undo one volume:** `diskutil apfs deleteVolume DEVICE`. **It asks nothing and deletes at once.** Check the device with
`diskutil info DEVICE` first: `Volume Name` must be the new one, never `Expansion`.

---

## 6. Copy, one group at a time

The groups are those of step 3's table: `open`, `owner_private`, and each partner's. The old volume is only read.
```bash
python3 ~/strathe_private_pending/t0-02/drive.py copy GROUP
```
**Expect** a line for every 5,000 files, and at the end `COPIED GROUP: ... files`. If it is interrupted, run it again: what is already good
stays. Each file is compared with the manifest while it is copied, and becomes read-only.

**It says `STOP: ... differ from the manifest`:** the old volume has a damaged file. Don't go on. Bring that file back from the cloud copy
(`archive_copy.py restore`), and tell the orchestrator: a drive that damages files may be failing.

**6b. Only if step 3 said that things lie beside `Strathe_Data`.** Their names are in `~/strathe_private_pending/t0-02/beside.txt`. For each, or
for all together, decide:
- **Keep it:** copy it. Without `NAME` this takes everything; with it, one file or folder of the old volume's top. **If something belongs to a
  partner, copy it by name to that partner's group,** and all the rest to `owner_private`:
  ```bash
  python3 ~/strathe_private_pending/t0-02/drive.py copy-beside owner_private "NAME"
  ```
  **Expect** `COPIED: ... things`. They are now in the folder `Beside_Strathe_Data` of that volume. **They have no cloud copy:** after step 9 the
  drive holds the only one. Contents, names and times are copied; Finder's tags and comments aren't.
- **You don't want it:** delete it yourself, in Finder.
- **It says that something `can't be read`:** look at it yourself. As long as it is there, step 8 doesn't pass.

**Undo:** run step 5's undo for that volume, or leave it: the old volume is as it was.

---

## 7. Eject, attach again, and read everything back

A file that was just written may come from the Mac's memory and not from the disk. So the drive goes off first.

**7a.** Eject **all** of its volumes:
```bash
diskutil eject /Volumes/Expansion
```
Look at `diskutil list external`: the drive must be gone. If not, eject it in Finder ("Eject All"). Pull the cable, wait ten seconds, plug
it in again. The Mac asks for each volume's passphrase; paste each, and don't let the keychain remember those of restricted volumes.

**7b.** For each group:
```bash
python3 ~/strathe_private_pending/t0-02/drive.py verify GROUP
```
**Expect** `VERIFIED GROUP: ... files`, with the number of step 3's table. If it says that a volume `ignores file ownership`, the Mac has
forgotten step 5c: do 5c again, and tell the orchestrator, because that must not happen at each plug-in.

**Undo:** nothing to undo.

---

## 8. Everything together, once more

All volumes attached, the old one too:
```bash
python3 ~/strathe_private_pending/t0-02/drive.py all-there
```
It reads every new file again, and checks that the volumes together hold exactly what the old manifest lists, each file on its own
volume, and that everything beside `Strathe_Data` has an identical copy. **Expect** as last line `ALL THERE: ... files on ... volumes`. If it stops
at things beside `Strathe_Data`, do step 6b, then 7a, then this again.

---

## 9. Your decision: remove the old volume

**This is the step that can't be taken back.** Until it is done, the partners' recordings are still on the drive unencrypted, and no agent
may run on the Mac while the drive is attached. After it, the data are in two places: the new volumes, and T0-01's cloud copy.

**9a.** Your old links `~/strathe_*` lead to the old volume. See where:
```bash
ls -ld ~/strathe_*
```
For each one that you still use, the same path on the new volume (this one is an example):
```bash
ls -d /Volumes/Strathe_Open/Strathe_Data/03_runs && ln -sfn /Volumes/Strathe_Open/Strathe_Data/03_runs ~/strathe_runs
```
**Expect** the folder's name. If it says `No such file`, that folder is on another volume, and the link wasn't changed.

**9b.** Which device is the old volume **now**? The numbers change each time you plug the drive in:
```bash
diskutil info /Volumes/Expansion | grep -E "Device Identifier|Volume Name|Device Location"
```
**Expect** the name `Expansion`, `External`, and a device. Below it is `OLD`.

**9c.** Decide. If you want to wait, wait: nothing is lost by it, but the rule about agents stays, and T0-02 isn't done. If yes, first once
more, because something may have changed since step 8:
```bash
python3 ~/strathe_private_pending/t0-02/drive.py all-there
```
**Stop unless its last line begins with `ALL THERE`.** Only then, and right after it, this deletes the old volume **at once and without
asking**:
```bash
diskutil apfs deleteVolume OLD
```
**Expect** that it finished. `diskutil list external` now shows only the `Strathe_...` volumes.

**9d. What the old volume left on the disk (overwriting takes about 5 hours for 2 TB at 100 MB a second).** Deleting an unencrypted volume removes its table
of contents, not the recordings: with a recovery program somebody who has the drive could read them. Overwriting fills the free space and frees
it again; `Strathe_Private` must be attached.

You decided on 30 Dec 2026 that the drive is never erased, and that its unused space is used. So this overwrites only the unused space:
```bash
python3 ~/strathe_private_pending/t0-02/drive.py overwrite
```
**Expect** `OVERWRITTEN: ... GB`. It leaves about 5 GB out, since a completely full APFS volume may refuse to delete. **So it isn't a proof that
nothing is left,** and on a solid-state drive even less so.
If it is interrupted: run it again. If `Strathe_Private` then holds a big file `.t0-02.part`, the next run removes it.

**Undo:** none. If something turns out to be missing, `scripts/archive/README.md`, "Restoring", brings it back from the cloud copy. It still
holds the old, whole `MANIFEST.sha256`, encrypted; the drive has only the parts, so that a partner's entries can leave with the partner's
volume (A-096).

---

## 10. The finish line

**10a. The agent account can't read a restricted volume, and can read the open one.** Both halves count: if the second fails, the first
proves nothing, because macOS may be blocking Terminal and not the account. All volumes attached:
```bash
sudo -u strathe-agent /usr/bin/head -c 64 /Volumes/Strathe_Open/Strathe_Data/MANIFEST.sha256
```
**Expect** 64 characters, `0` to `9` and `a` to `f`. **If it says `Operation not permitted`,** allow Terminal under System Settings, Privacy &
Security, Files and Folders, Removable Volumes, and try again.

Then for **each** restricted volume, two commands:
```bash
sudo -u strathe-agent /bin/ls /Volumes/VOLUME/
```
```bash
sudo -u strathe-agent /usr/bin/head -c 64 /Volumes/VOLUME/Strathe_Data/MANIFEST.sha256
```
**Expect** `Permission denied` from both. **If either prints anything else, stop:** eject the drive, and don't start an agent.

**10b. The agent can't change the open volume:**
```bash
sudo -u strathe-agent /usr/bin/touch /Volumes/Strathe_Open/Strathe_Data/agent_was_here
```
**Expect** `Permission denied`.

**10c. Every file still verifies.** Eject, pull the cable, attach again, and do step 7b for each group once more.

**10d.** Delete the helper's folder: `rm -r ~/strathe_private_pending/t0-02`

**Tell the orchestrator** only this: the date, that 10a to 10c passed, the number of volumes, and whether you did 9d. **No partner's
file names, counts, hashes or volume IDs** (A-082).

---

## Every day after that

- **Attach restricted volumes only while you export, check or use them.** When the Mac asks for the passphrase of one that you don't need,
  press Cancel. To lock one that is open: `diskutil apfs lockVolume /Volumes/VOLUME`
- An agent under **your** account can read whatever is attached. Only the separate account is kept out.
- **On another Mac** ownership is ignored until step 5c is done there. Do it before anyone else uses that Mac with the drive attached.
- **Eject before you pull the cable.**
- `archive_copy.py` (T0-01) reads one folder with everything, so it can't run on the new volumes. From now on `archive_pull.py` keeps
  the drive and the cloud copy in step (T0-14). It takes each volume's ID from step 5f.
- **To destroy one partner's data** on the drive, that partner's volume is deleted, as `scripts/archive/delete_partner.py` and plan §2d say.
  Never do it by hand outside that order.

---

## For the orchestrator: try it on a made-up disk image

Never on the drive, and with the real drive unplugged: the image has the same volume name. Under your own account you can't run `sudo`, so
**5c, 5d and 10 need the owner's account.** Make the image, `HFS+J` in place of `APFS` for the second round:
```bash
hdiutil create -size 8g -type SPARSE -fs APFS -volname Expansion /tmp/t002.sparseimage && hdiutil attach -owners off /tmp/t002.sparseimage
```
Fill `/Volumes/Expansion/Strathe_Data` with a few made-up files, a `MANIFEST.sha256` of them, a classes file with the groups `open`,
`owner_private`, `partner_a` and `partner_b`, and a run record `04_cloud/archive_runs/t0-01_test.json` that holds
`{"result": "VERIFIED", "manifest_sha256": "<the SHA-256 of that manifest>"}`. An image shows `Device Location` as it likes, so skip that one
check. In 7a, `hdiutil detach` and `attach` stand for the cable. **Add `-owners` to neither:** whether step 5c survives a second attach is one
of the things to find out. At the end detach the image and delete it.

Results: macOS 26.5.1, 30 Dec 2026, images of 2 GB (APFS) and 1 GB (HFS+), mounted in a folder of their own and not under `/Volumes`,
and for steps 1 and 4b also mounted normally (600 MB each).

| Step | Result |
|---|---|
| 1 | the lines are as named; `verifyVolume` detaches the volume while it checks, and attaches it again |
| 4a, 4b | `APFS Container` is there, also after a conversion. The rehearsal and the conversion end without an error; the files keep their SHA-256, also after detaching. After the rehearsal the volume is still attached if it was mounted normally; it was detached only in the trial with a folder of its own. The conversion attaches it under another device name; this was tried only with a folder of its own |
| 5a | asks twice, ends with `Finished APFS operation`; nothing of the passphrase is in the command |
| 5b | `lockVolume` takes the folder, `unlockVolume` asks, and a wrong passphrase is refused |
| 5c, 5d | **at the owner's run.** Without `sudo`, 5c is refused. Whether it survives a second attach is unknown; step 7b notices if not |
| 5e | one line, `drwx------@` |
| 6, 7, 8 | **of the helper before 6b existed; to be tried again.** It reads the real `diskutil`, and refused while ownership was off. With only that check and the one for agents switched off: 61 files on 3 volumes copied, detached, attached, verified, `ALL THERE`. A changed byte was noticed, and copying again repaired it |
| 7a | `eject` with one volume's folder takes the whole drive off |
| 9c | deletes at once without asking; the space is free afterwards |
| 9d | refuses while the old volume is there; then it filled and freed the space, and every file still verified (0.3 GB left out in place of 5) |
| 10 | **at the owner's run** |
