"""Build an installable VSIX using only Python's standard library."""
from pathlib import Path
import json
import zipfile

root = Path(__file__).resolve().parent
pkg = json.loads((root / "package.json").read_text())
version = pkg["version"]
manifest = f'''<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
<Metadata>
<Identity Language="en-US" Id="{pkg['name']}" Version="{version}" Publisher="{pkg['publisher']}"/>
<DisplayName>{pkg['displayName']}</DisplayName>
<Description xml:space="preserve">{pkg['description']}</Description>
<Categories>Programming Languages</Categories>
<Properties>
<Property Id="Microsoft.VisualStudio.Code.Engine" Value="{pkg['engines']['vscode']}"/>
<Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="workspace"/>
</Properties>
</Metadata>
<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
<Dependencies/>
<Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>'''
types = '''<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="json" ContentType="application/json"/>
<Default Extension="js" ContentType="application/javascript"/>
<Default Extension="md" ContentType="text/markdown"/>
<Default Extension="vsixmanifest" ContentType="text/xml"/>
</Types>'''
out = root / f"kivrenza-language-{version}.vsix"
with zipfile.ZipFile(out, "w") as archive:
    def add(name, data):
        archive.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)

    add("extension.vsixmanifest", manifest)
    add("[Content_Types].xml", types)
    add("extension/LICENSE", (root.parent/"LICENSE").read_bytes())
    for name in ("package.json", "language.json", "grammar.json", "extension.js",
                 "core.js", "server.js", "README.md"):
        add("extension/" + name, (root/name).read_bytes())
print(out)
