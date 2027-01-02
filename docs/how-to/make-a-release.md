# Make a release

A release of Ops OS is all nine pieces, each at one commit, tested together, with an image of each. The **Release** workflow in Relay's
repo makes it, by hand and from `main`. [Decision 28](../explanation/decisions/0028-a-site-is-one-install.md) says why it is one release and not nine.

## Try it without publishing

```bash
gh workflow run release.yml --repo areed145/relay
```

It takes about half an hour, and the run's summary says what would be in the release. A pull request that changes the workflow or `tools/release.py` does the same.

| Step | What it does | It stops when |
|---|---|---|
| Plan | Names the release by its day, and takes each piece's commit on `main` | A piece has no `main` |
| Drills | Runs every drill on those commits, with the release's NATS, and has Dossier read the synthetic sites' documents | One fails |
| Images | Builds each image, with Relay's client at the release's own commit and the libraries that the drills ran with, and starts it | One doesn't answer within 90 seconds |

The drills run the pieces from their code, not from the images. Starting an image shows that it runs and answers, and no more. Two things in an image weren't in the
drills: libraries that only the image has, such as Sigint's for PI and Kusto, which are the newest at the time, and Sigint's Python, which is 3.12 there.

## Publish

```bash
gh workflow run release.yml --repo areed145/relay -f publish=true
```

After the same steps it pushes the images to `ghcr.io/areed145/ops-os-<piece>:<release>`, and makes a GitHub release `ops-os-<release>` in Relay's repo. Nothing
is pushed before all nine are built and tried. If a push fails halfway, no release is made, and the images that went up are in none, though anyone may already be able to fetch them.

!!! warning "Publishing makes the images public"

    GitHub gives an image that a workflow makes [the visibility of the workflow's repo](https://docs.github.com/en/packages/managing-github-packages-using-github-actions-workflows/publishing-and-installing-a-package-with-github-actions).
    Relay's is public, so expect that anyone can download them. The run warns about each image that a site has to sign in to fetch.
    [A public image can't be made private again](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility).

## What is in it

`release.json`, attached to the GitHub release, is all that a site needs to run what was tested:

```json
{
  "release": "2027.01.05",
  "nats": {"version": "2.14.11", "image": "nats@sha256:..."},
  "influxdb": {"version": "2.7.12", "image": "influxdb@sha256:..."},
  "pocket-id": {"version": "3.5.0", "image": "pocketid/pocket-id@sha256:..."},
  "pieces": {
    "relay": {"commit": "b8c6e80...", "version": "0.1.0", "image": "ghcr.io/areed145/ops-os-relay@sha256:..."}
  }
}
```

Use `image`, which names exactly what was tried. A second release on one day gets a number: `2027.01.05.2`. InfluxDB is for sites that work alone, and Pocket ID
for a hub with passkeys. No drill runs them: the [trials of such sites](install-a-site.md#try-it-first) do.

## A release with another commit of a piece

`tools/release.py plan --use conn=<commit>` takes a piece at a commit that isn't the newest on `main`. To run the steps on your own machine, give `fetch` an empty
folder: it writes Relay's commit into each piece's `pyproject.toml`.

```bash
mkdir /tmp/release && cd /tmp/release
python ~/src/relay/tools/release.py plan --use conn=<commit>
python ~/src/relay/tools/release.py fetch .
for p in lattice relay sigint dispatch helm seer dossier badge conn; do make -C $p install; done
python ~/src/relay/tools/release.py libraries .
python ~/src/relay/tools/release.py build .
python ~/src/relay/tools/release.py try .
```
