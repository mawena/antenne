PYTHON ?= python3

.PHONY: test deb clean

# Tests unitaires (partages, carte, hostapd, réseau, appareils, commande ; sans toucher à la carte)
test:
	$(PYTHON) -m unittest discover -s tests -t .

# Construit dist/antenne_<version>_all.deb avec SHA256SUMS et lintian
deb:
	scripts/build-deb.sh

clean:
	rm -rf dist build debian/antenne debian/.debhelper debian/files debian/*.substvars debian/*.debhelper debian/*.debhelper.log debian/debhelper-build-stamp
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
