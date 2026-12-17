"""Prépare des notebooks pour une publication : supprime les sorties
(qui contiennent des extraits de données réelles) et signale les motifs sensibles.
Usage : python clean_notebooks.py entree.ipynb sortie.ipynb"""
import json, re, sys

src, dst = sys.argv[1:3]
nb = json.load(open(src, encoding="utf-8"))
for cell in nb["cells"]:
    if cell["cell_type"] == "code":
        cell["outputs"] = []
        cell["execution_count"] = None
nb["metadata"].pop("widgets", None)
json.dump(nb, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

text = "".join("".join(c["source"]) for c in nb["cells"])
for pat, why in [(r"[\w.+-]+@[\w-]+\.[\w.]+", "adresse e-mail"),
                 (r"(?i)(password|passwd|token|api[_-]?key|secret)\s*=", "secret possible"),
                 (r"/content/drive/[^\"'\s]+", "chemin Google Drive")]:
    found = sorted(set(re.findall(pat, text)))
    if found:
        print(f"  ! {why} : {found[:5]}")
print(f"OK {dst}")
