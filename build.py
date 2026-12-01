#!/usr/bin/env python3
"""Uso: python build.py [--url https://.../latest.json]

Gera dist/: latest.json (manifesto de atualização), csm.pyz (executável portátil), csm-install.sh (instalador de 1 arquivo)
e c-simple-mobile.zip (tudo junto, fácil de mandar para o celular)."""
import base64, hashlib, json, pathlib, re, shutil, sys, tempfile, textwrap, zipapp, zipfile

root = pathlib.Path(__file__).resolve().parent
dist = root / "dist"
shutil.rmtree(dist, ignore_errors=True); dist.mkdir()

with tempfile.TemporaryDirectory() as t:
    t = pathlib.Path(t)
    code = (root / "csm.py").read_text(encoding="utf-8")
    if "--url" in sys.argv:      # embute o endereço de atualização padrão
        url = sys.argv[sys.argv.index("--url") + 1]
        code = code.replace('DEFAULT_UPDATE_URL = ""', f'DEFAULT_UPDATE_URL = "{url}"', 1)
    (t / "csm.py").write_text(code, encoding="utf-8")
    (t / "__main__.py").write_text("import sys\nimport csm\nsys.exit(csm.main())\n")
    zipapp.create_archive(t, dist / "csm.pyz", interpreter="/usr/bin/env python3", compressed=True)

(dist / "csm.pyz").chmod(0o755)
version = re.search(r'VERSION = "([^"]+)"', (root / "csm.py").read_text(encoding="utf-8")).group(1)
sha = hashlib.sha256((dist / "csm.pyz").read_bytes()).hexdigest()
(dist / "latest.json").write_text(json.dumps({"version": version, "url": "csm.pyz", "sha256": sha}, indent=2) + "\n")
payload = base64.b64encode((dist / "csm.pyz").read_bytes()).decode()
inst = dist / "csm-install.sh"
inst.write_text((root / "install.sh").read_text() + "__PAYLOAD__\n" + "\n".join(textwrap.wrap(payload, 76)) + "\n", newline="\n")
inst.chmod(0o755)
shutil.copy(root / "csm.bat", dist / "csm.bat")

with zipfile.ZipFile(dist / "c-simple-mobile.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for f in ("csm-install.sh", "csm.pyz", "csm.bat"): z.write(dist / f, f)
    for f in (root / "exemplos").glob("*.csm"): z.write(f, f"exemplos/{f.name}")
print("gerado em", dist)
for f in sorted(dist.iterdir()): print(f"  {f.name:22} {f.stat().st_size/1024:6.1f} KB")
