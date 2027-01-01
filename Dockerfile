FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir ".[all]" && useradd --system --home /var/lib/relay relay && mkdir -p /var/lib/relay /etc/relay \
    && chown relay /var/lib/relay
# The kinds that the bridges publish, for a site that has no checkout. One that mounts its own folder here has those in their place
COPY examples/kinds /etc/relay/kinds
USER relay
ENV RELAY_CONFIG=/etc/relay/relay.yaml PYTHONUNBUFFERED=1
EXPOSE 8096
VOLUME ["/var/lib/relay"]
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8096/healthz')"
CMD ["relay", "serve"]
