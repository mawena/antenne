#!/usr/bin/env bash
# Construit dist/antenne_<version>_all.deb : tests, paquet, sommes SHA-256, lintian.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

# Une seule version partout : debian/changelog et antenne --version
deb_version="$(dpkg-parsechangelog -S Version)"
app_version="$(python3 bin/antenne --version | awk '{print $NF}')"
if [[ "$deb_version" != "$app_version" ]]; then
  echo "Versions différentes : debian/changelog=$deb_version, antenne=$app_version" >&2
  exit 1
fi

# Extension : métadonnées JSON valides
python3 -m json.tool extension/antenne@mawena.github.io/metadata.json >/dev/null

make clean >/dev/null
make test
dpkg-buildpackage -us -uc -b
make clean >/dev/null

mkdir -p dist
mv -f "../antenne_${deb_version}_all.deb" dist/
rm -f "../antenne_${deb_version}_"*.buildinfo "../antenne_${deb_version}_"*.changes
(cd dist && sha256sum ./*.deb | sed 's| \./| |' > SHA256SUMS)

# Lintian sans erreur ni avertissement
lintian -I --fail-on error,warning "dist/antenne_${deb_version}_all.deb"
echo "Paquet : dist/antenne_${deb_version}_all.deb"
