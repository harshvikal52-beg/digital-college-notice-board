"""Run:  python check_setup.py     (inside your project folder)
Tells you which files are missing or still OLD."""
import os
BASE = os.path.dirname(os.path.abspath(__file__))
print("\nChecking project in:", BASE, "\n")

# file -> text that MUST be inside it (proves it is the new version)
NEEDED = {
    "app.py": "cache_busting_url_for",
    "templates/base.html": "to-top",
    "templates/index.html": "dept-chips",
    "templates/notice.html": "carousel",
    "templates/form.html": "add-cat",
    "templates/dashboard.html": "charts",
    "templates/login.html": "register",
    "templates/register.html": "Student Sign up",
    "templates/faculty.html": "Add Faculty",
    "templates/404.html": "404",
    "static/css/style.css": "revealIn",
    "static/js/app.js": "IntersectionObserver",
}
bad = 0
for path, marker in NEEDED.items():
    full = os.path.join(BASE, *path.split("/"))
    if not os.path.exists(full):
        print(f"[MISSING] {path}   <-- create this file / put it in the right folder"); bad += 1; continue
    text = open(full, encoding="utf-8", errors="ignore").read()
    if marker not in text:
        print(f"[OLD]     {path}   <-- file exists but is the OLD version. Replace its full code."); bad += 1
    else:
        print(f"[OK]      {path}")

css = os.path.join(BASE, "static", "css", "style.css")
if os.path.exists(css) and ".reveal{opacity:0" in open(css, encoding="utf-8", errors="ignore").read():
    print("[PROBLEM] style.css still has the OLD '.reveal{opacity:0' rule -> cards stay invisible."); bad += 1
if not os.path.isdir(os.path.join(BASE, "static", "uploads")):
    print("[MISSING] static/uploads folder   <-- run: mkdir static\\uploads"); bad += 1

print("\nRESULT:", "ALL GOOD. Run: python app.py" if bad == 0 else f"{bad} problem(s) found. Fix the lines above, then run this again.")
