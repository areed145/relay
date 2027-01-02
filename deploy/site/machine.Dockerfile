# A new machine for trial_join.py: an empty one with Docker, and what join.sh would install. All from images that are made for it.
FROM curlimages/curl:latest AS curl
FROM python:3.13-alpine AS python
RUN pip install --no-cache-dir pyyaml nkeys tzdata
FROM tailscale/tailscale:stable AS tailscale
FROM docker:29-dind
COPY --from=python /usr/local/lib /usr/local/lib
COPY --from=python /usr/local/bin/python3.13 /usr/local/bin/python
COPY --from=python /usr/lib /opt/python
COPY --from=curl /usr/lib /opt/curl
COPY --from=curl /usr/bin/curl /opt/curl/bin
COPY --from=tailscale /usr/local/bin/tailscale /usr/local/bin/tailscaled /usr/local/bin/
# what the installer needs is there already, so uv only has to start it
RUN printf '#!/bin/sh\nexec env LD_LIBRARY_PATH=/opt/curl /opt/curl/bin "$@"\n' > /usr/local/bin/curl \
    && printf '#!/bin/sh\nshift\nexec env LD_LIBRARY_PATH=/opt/python python "$@"\n' > /usr/local/bin/uv \
    && chmod +x /usr/local/bin/curl /usr/local/bin/uv
