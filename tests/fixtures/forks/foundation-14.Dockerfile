# OpenFOAM 14 (the OpenFOAM Foundation) for the ADP-2 fixture logs (T-FORK-FIX), built on the box.
#
# The Foundation publishes no OpenFOAM image after 11 on Docker Hub; it ships 14 as the Ubuntu
# package `openfoam14` from its own apt repository. The commands below are the ones
# openfoam.org/download/14-ubuntu gives (read 23 Nov 2026), unattended:
#
#   sudo sh -c "wget -O - https://dl.openfoam.org/gpg.key > /etc/apt/trusted.gpg.d/openfoam.asc"
#   sudo add-apt-repository "http://dl.openfoam.org/ubuntu main dev"
#   sudo apt -y install openfoam14
#
# Both inputs are pinned by the operator and recorded: BASE is Ubuntu 24.04 by digest
# (`ubuntu@sha256:...`, a supported release on that page), OPENFOAM14_VERSION the exact package
# version (`apt-cache policy openfoam14` on the box). No default for either, so a build cannot
# take whatever is current without saying so. The image is run by its local id; its labels carry
# both. Not under packaging/: scripts/images_lock.py requires every packaging Dockerfile's FROM to
# be a digest the lock already holds, and this base is pinned on the box, not here.
#
#   docker build --network default \
#     --build-arg BASE=ubuntu@sha256:<digest> --build-arg OPENFOAM14_VERSION=<version> \
#     -f tests/fixtures/forks/foundation-14.Dockerfile -t courant/openfoam-foundation-14:local .

ARG BASE
FROM ${BASE}

# An ARG declared before FROM is in scope only in FROM lines; declared again here, the stage can
# record it (the org.courant.base label below; empty otherwise).
ARG BASE
ARG OPENFOAM14_VERSION
ARG DEBIAN_FRONTEND=noninteractive

RUN test -n "${OPENFOAM14_VERSION}" \
 && apt-get update \
 && apt-get -y install --no-install-recommends ca-certificates wget gnupg software-properties-common \
 && sh -c "wget -O - https://dl.openfoam.org/gpg.key > /etc/apt/trusted.gpg.d/openfoam.asc" \
 && add-apt-repository -y "http://dl.openfoam.org/ubuntu main dev" \
 && apt-get update \
 && apt-get -y install "openfoam14=${OPENFOAM14_VERSION}" \
 && rm -rf /var/lib/apt/lists/*

# A non-root user, as every Courant solver container runs (OpenFOAM refuses coded dictionaries
# as root; scripts/rm39.py container_user): uid 1000, the uid fork_fixtures.py runs as on a root
# host or under Docker Desktop.
RUN (id -u 1000 >/dev/null 2>&1 || useradd -m -u 1000 openfoam) \
 && test -f /opt/openfoam14/etc/bashrc

LABEL org.courant.openfoam-package="openfoam14" \
      org.courant.openfoam-package-version="${OPENFOAM14_VERSION}" \
      org.courant.base="${BASE}"
