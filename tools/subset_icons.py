"""
Build the small Tabler icon font the site loads.

The full Tabler set is ~650 KB (5000+ icons); the site uses a few dozen. This keeps only
the icons named in templates/ and static/*.js (as `ti-name`, or as a quoted "name" in a
script, for icons built at run time) and writes:
    static/tabler-icons.css
    static/fonts/tabler-icons.woff2
The icons are vector glyphs copied unchanged, so they look exactly the same.

After using a new icon:  python tools/subset_icons.py   then bump VERSION below and the
?v= of tabler-icons.css in the templates. test_app.py fails if a used icon is missing.
"""
import glob
import os
import re
import sys

from fontTools import subset

VERSION = 2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FULL = os.path.join(ROOT, "tools", "tabler-icons")
ICON = re.compile(r'\.ti-([a-z0-9-]+):before\{content:"\\([0-9a-f]+)"\}')


def full_icons():
    css = open(os.path.join(FULL, "tabler-icons.full.css"), encoding="utf-8").read()
    return dict(ICON.findall(css))   # a later rule wins, as in the browser


def used_icons(names):
    used = set()
    files = glob.glob(os.path.join(ROOT, "templates", "*.html")) + glob.glob(os.path.join(ROOT, "static", "*.js")) \
        + [os.path.join(ROOT, "static", "style.css")]
    for path in files:
        text = open(path, encoding="utf-8").read()
        used |= set(re.findall(r"\bti-([a-z0-9-]+)", text))
        if path.endswith(".js"):
            used |= {s for s in re.findall(r"[\"'`]([a-z0-9-]+)[\"'`]", text) if s in names}
    return used


def main():
    names = full_icons()
    used = used_icons(names)
    missing = sorted(u for u in used if u not in names)
    if missing:
        sys.exit("not Tabler icons: " + ", ".join(missing))
    keep = sorted(used)
    codes = sorted({int(names[n], 16) for n in keep})

    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = []
    options.name_IDs = ["*"]
    options.notdef_outline = True
    font = subset.load_font(os.path.join(FULL, "tabler-icons.full.woff2"), options)
    sub = subset.Subsetter(options)
    sub.populate(unicodes=codes)
    sub.subset(font)
    out_font = os.path.join(ROOT, "static", "fonts", "tabler-icons.woff2")
    subset.save_font(font, out_font, options)

    rules = "".join('.ti-%s:before{content:"\\%s"}' % (n, names[n]) for n in keep)
    css = ("/*!\n * Tabler Icons 3.44.0 by tabler - https://tabler.io\n"
           " * License - https://github.com/tabler/tabler-icons/blob/master/LICENSE\n"
           " * Only the %d icons this site uses: built by tools/subset_icons.py\n */" % len(keep)
           + '@font-face{font-family:"tabler-icons";font-style:normal;font-weight:400;'
             'src:url("/static/fonts/tabler-icons.woff2?v=s%d") format("woff2")}' % VERSION
           + '.ti{font-family:"tabler-icons" !important;speak:none;font-style:normal;font-weight:normal;'
             'font-variant:normal;text-transform:none;line-height:1;-webkit-font-smoothing:antialiased;'
             '-moz-osx-font-smoothing:grayscale}'
           + rules + "\n")
    with open(os.path.join(ROOT, "static", "tabler-icons.css"), "w", encoding="utf-8", newline="\n") as f:
        f.write(css)
    print("%d icons: font %.1f KB, css %.1f KB" % (len(keep), os.path.getsize(out_font) / 1024, len(css) / 1024))


if __name__ == "__main__":
    main()
