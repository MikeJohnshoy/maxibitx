"""help_view.py - the control panel's help: the user manual,
docs/01_user_manual.md, shown inside the panel's window.

rigctl_panel.py's ? button opens it. It reads the manual itself, so the
help is always the manual as it is in the repository; nothing is
copied. It renders the Markdown the manual uses: headings, paragraphs,
lists, **bold**, `code`, links within the manual, code blocks, tables
(one line per row, since a wide table doesn't fit 800 pixels) and the
screenshots, at half size. Notes marked [TO BE COMPLETED] are left out,
and so is a section with nothing else in it.

Layout: a top bar (Back, Contents, the section's name, Close), the
contents down the left (Contents hides them, giving the text the whole
width), the text with a scroll bar on the right. The text can't be
dragged, so a tap on a link is never taken for a scroll.
"""

import os
import re
import tkinter as tk
from tkinter import ttk

# The panel's colours (rigctl_panel.py).
GROUND, PANEL, TILE, TILE_HI = "#0E1315", "#172024", "#1F2A30", "#2A373E"
TEXT, MUTED, DIM, AMBER, TRACE = "#E8EEF0", "#8FA1A9", "#55656C", "#F4A93B", "#8FD3F4"

MONO = "DejaVu Sans Mono"
SCROLL_WIDTH = 26          # px: the manual means a lot of scrolling, by finger
CONTENTS_CHARS = 26        # the contents list's width, in characters
IMAGE_SUBSAMPLE = 2        # the screenshots are 800x480; half fits beside the contents

TODO_RE = re.compile(r"\*\*\[TO BE COMPLETED.*?\]\*\*", re.S)
INLINE_RE = re.compile(r"\*\*(.+?)\*\*|`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)")
LIST_RE = re.compile(r"(\s*)([-*]|\d+\.) (.*)")
BLOCK_START_RE = re.compile(r"(#|```|\||!\[|\s*[-*] |\s*\d+\. )")


def slug(heading):
    """A heading's anchor, as GitHub makes it: what the manual's links use."""
    h = re.sub(r"[`*]", "", heading).strip().lower()
    return re.sub(r"[^\w\- ]", "", h).replace(" ", "-")


def parse(md):
    """The manual as a list of blocks: ("h", level, text), ("p", text),
    ("li", depth, bullet, text), ("code", text), ("img", path) and
    ("table", header, rows). The title, the status note, the manual's own
    contents list, rules, [TO BE COMPLETED] notes and sections left empty
    by them are left out."""
    md = TODO_RE.sub("", md)
    lines = md.split("\n")
    blocks = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        if line.startswith("**Contents**"):     # the contents list, shown down the left instead
            while i < n and lines[i].strip() != "---":
                i += 1
            continue
        if line.startswith("**Status:") or line.startswith("# ") or line.strip() == "---":
            i += 1
            while line.startswith("**Status:") and i < n and lines[i].strip():
                i += 1
            continue
        if line.startswith("```"):
            body = []
            i += 1
            while i < n and not lines[i].startswith("```"):
                body.append(lines[i])
                i += 1
            blocks.append(("code", "\n".join(body)))
            i += 1
            continue
        m = re.match(r"(#{2,4}) (.*)", line)
        if m:
            blocks.append(("h", len(m.group(1)), m.group(2)))
            i += 1
            continue
        m = re.match(r"!\[[^\]]*\]\(([^)]+)\)", line.strip())
        if m:
            blocks.append(("img", m.group(1)))
            i += 1
            continue
        if line.lstrip().startswith("|"):
            rows = []
            while i < n and lines[i].lstrip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                blocks.append(("table", rows[0], rows[1:]))
            continue
        m = LIST_RE.match(line)
        if m:
            text = m.group(3)
            i += 1
            while (i < n and lines[i].strip() and not LIST_RE.match(lines[i])
                   and not lines[i].lstrip().startswith(("```", "|", "!["))):
                text += " " + lines[i].strip()
                i += 1
            if text.strip():
                bullet = "•" if m.group(2) in "-*" else m.group(2)
                blocks.append(("li", min(len(m.group(1)) // 2, 3), bullet, text.strip()))
            continue
        if not line.strip():
            i += 1
            continue
        text = line.strip()
        i += 1
        while i < n and lines[i].strip() and not BLOCK_START_RE.match(lines[i]):
            text += " " + lines[i].strip()
            i += 1
        blocks.append(("p", text))
    # A heading with nothing under it before the next heading of its level
    # or higher (its section was all [TO BE COMPLETED]) goes too.
    kept = []
    for k, b in enumerate(blocks):
        if b[0] == "h":
            rest = blocks[k + 1:]
            nxt = next((r for r in rest if r[0] != "h" or r[1] <= b[1]), None)
            if nxt is None or nxt[0] == "h":
                continue
        kept.append(b)
    return kept


class HelpView(tk.Frame):
    """The manual, over the whole of the panel's window. show() puts it
    up; Close hides it, keeping its place for next time."""

    def __init__(self, root, manual_path, ui, usz):
        super().__init__(root, bg=GROUND)
        self.ui, self.usz = ui, usz
        self.base = os.path.dirname(manual_path)
        self.images = []        # PhotoImages must be kept, or Tk drops them
        self.history = []       # where Back returns to
        self.headings = []      # (level, text, anchor), for the contents
        self.build()
        with open(manual_path, encoding="utf-8") as f:
            self.render(parse(f.read()))
        self.fill_contents()

    # ---- layout ----

    def build(self):
        bar = tk.Frame(self, bg=GROUND)
        bar.pack(fill="x", padx=6, pady=(6, 4))
        ttk.Button(bar, text="◀ Back", width=7, command=self.back).pack(side="left")
        self.contents_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="Contents", variable=self.contents_var, style="Toolbutton",
                        command=self.toggle_contents).pack(side="left", padx=6)
        self.title = ttk.Label(bar, text="maxibitx help", style="Muted.TLabel")
        self.title.pack(side="left", padx=12)
        ttk.Button(bar, text="Close", width=6, command=self.place_forget).pack(side="right")
        body = tk.Frame(self, bg=GROUND)
        body.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        body.rowconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        u, ui = self.usz, self.ui
        self.toc = tk.Text(body, width=CONTENTS_CHARS, bg=PANEL, fg=TEXT, relief="flat", bd=0,
                           highlightthickness=0, padx=8, pady=6, cursor="arrow", wrap="word",
                           font=(ui, u(11)), spacing1=3, spacing3=3, takefocus=0)
        self.toc.grid(row=0, column=0, sticky="ns", padx=(0, 6))
        self.text = tk.Text(body, bg=PANEL, fg=TEXT, relief="flat", bd=0, highlightthickness=0,
                            padx=12, pady=8, wrap="word", cursor="arrow", takefocus=0,
                            font=(ui, u(12)), spacing1=2, spacing3=2)
        self.text.grid(row=0, column=1, sticky="nsew")
        style = ttk.Style(self)
        style.configure("Help.Vertical.TScrollbar", background=TILE, troughcolor=PANEL,
                        bordercolor=PANEL, lightcolor=TILE, darkcolor=TILE, arrowcolor=MUTED,
                        arrowsize=SCROLL_WIDTH, gripcount=0)
        style.map("Help.Vertical.TScrollbar", background=[("active", TILE_HI)])
        bar = ttk.Scrollbar(body, orient="vertical", style="Help.Vertical.TScrollbar",
                            command=self.text.yview)
        bar.grid(row=0, column=2, sticky="ns")
        self.text.configure(yscrollcommand=bar.set)
        for w in (self.text, self.toc):
            for seq in ("<B1-Motion>", "<Double-Button-1>", "<Triple-Button-1>"):
                w.bind(seq, lambda e: "break")
        t = self.text
        t.tag_configure("h2", font=(ui, u(17), "bold"), foreground=AMBER, spacing1=14, spacing3=6)
        t.tag_configure("h3", font=(ui, u(14), "bold"), spacing1=10, spacing3=4)
        t.tag_configure("h4", font=(ui, u(12), "bold"), spacing1=6)
        t.tag_configure("bold", font=(ui, u(12), "bold"))
        t.tag_configure("code", font=(MONO, u(10)), foreground=TRACE)
        t.tag_configure("block", font=(MONO, u(10)), foreground=TRACE, background=GROUND,
                        lmargin1=18, lmargin2=18)
        t.tag_configure("link", foreground=TRACE, underline=True)
        t.tag_configure("name", foreground=DIM)
        t.tag_configure("row", lmargin1=14, lmargin2=28)
        for depth in range(4):
            t.tag_configure(f"li{depth}", lmargin1=14 + 18 * depth, lmargin2=30 + 18 * depth)
        t.tag_bind("link", "<Button-1>", self.follow_link)
        self.toc.tag_configure("chapter", font=(ui, u(11), "bold"), foreground=AMBER)
        self.toc.tag_configure("section", lmargin1=14, lmargin2=14, foreground=MUTED)
        self.toc.tag_configure("here", background=TILE_HI)

    # ---- rendering ----

    def inline(self, s, tags=()):
        """One run of text with its **bold**, `code` and [links](...). A link
        within the manual (#anchor) jumps there; others are shown as text."""
        t = self.text
        pos = 0
        for m in INLINE_RE.finditer(s):
            t.insert("end", s[pos:m.start()], tags)
            if m.group(1) is not None:
                self.inline(m.group(1), tags + ("bold",))
            elif m.group(2) is not None:
                t.insert("end", m.group(2), tags + ("code",))
            else:
                label, target = m.group(3).replace("`", ""), m.group(4)
                if target.startswith("#"):
                    t.insert("end", label, tags + ("link", "href:" + target[1:]))
                else:
                    t.insert("end", label, tags)
            pos = m.end()
        t.insert("end", s[pos:], tags)

    def render(self, blocks):
        t = self.text
        for b in blocks:
            kind = b[0]
            if kind == "h":
                level, text = b[1], b[2].replace("`", "")
                anchor = slug(b[2])
                t.mark_set("a:" + anchor, "end-1c")
                t.mark_gravity("a:" + anchor, "left")
                t.insert("end", text + "\n", (f"h{level}",))
                if level <= 3:
                    self.headings.append((level, text, anchor))
            elif kind == "p":
                self.inline(b[1])
                t.insert("end", "\n\n")
            elif kind == "li":
                tags = (f"li{b[1]}",)
                t.insert("end", b[2] + "  ", tags)
                self.inline(b[3], tags)
                t.insert("end", "\n", tags)
            elif kind == "code":
                t.insert("end", b[1] + "\n", ("block",))
                t.insert("end", "\n")
            elif kind == "img":
                try:
                    img = tk.PhotoImage(file=os.path.join(self.base, b[1]))
                    img = img.subsample(IMAGE_SUBSAMPLE)
                except tk.TclError:
                    continue
                self.images.append(img)
                t.image_create("end", image=img, padx=14, pady=6)
                t.insert("end", "\n")
            elif kind == "table":
                header, rows = b[1], b[2]
                for row in rows:
                    t.insert("end", "▪ ", ("row",))
                    self.inline(row[0], ("row", "bold"))
                    for k, cell in enumerate(row[1:], 1):
                        name = header[k] if k < len(header) and len(row) > 2 else ""
                        t.insert("end", "   " + (name + ": " if name else "— "),
                                 ("row", "name") if name else ("row",))
                        self.inline(cell, ("row",))
                    t.insert("end", "\n", ("row",))
                t.insert("end", "\n")
        t.configure(state="disabled")

    def fill_contents(self):
        for level, text, anchor in self.headings:
            tag = "go:" + anchor
            self.toc.insert("end", text + "\n", ("chapter" if level == 2 else "section", tag))
            self.toc.tag_bind(tag, "<Button-1>", lambda e, a=anchor: self.go(a))
        self.toc.configure(state="disabled")

    # ---- navigation ----

    def show(self):
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.lift()

    def go(self, anchor, remember=True):
        """Scroll to a heading, put its name in the top bar and mark it in
        the contents. remember: Back returns to where this left."""
        if "a:" + anchor not in self.text.mark_names():
            return
        if remember:
            self.history.append(self.text.index("@0,0"))
        self.text.yview("a:" + anchor)
        self.mark_here(anchor)

    def mark_here(self, anchor):
        for _level, text, a in self.headings:
            if a == anchor:
                self.title.configure(text=text)
        self.toc.tag_remove("here", "1.0", "end")
        ranges = self.toc.tag_ranges("go:" + anchor)
        if ranges:
            self.toc.tag_add("here", ranges[0], ranges[1])
            self.toc.see(ranges[0])

    def toggle_contents(self):
        if self.contents_var.get():
            self.toc.grid()
        else:
            self.toc.grid_remove()

    def back(self):
        if self.history:
            self.text.yview(self.history.pop())

    def follow_link(self, event):
        for tag in self.text.tag_names(f"@{event.x},{event.y}"):
            if tag.startswith("href:"):
                self.go(tag[5:])
        return "break"
