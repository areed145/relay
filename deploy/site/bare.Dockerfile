# A new machine as it comes, for trial_join.py --installers: systemd, and somebody who isn't root. What the line needs it gets itself.
# The image's policy-rc.d goes, which keeps a package from starting its service, as it does on a machine.
FROM debian:13-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl dbus iproute2 iptables python3 python3-yaml sudo systemd systemd-sysv \
  && rm -rf /var/lib/apt/lists/* /usr/sbin/policy-rc.d \
  && useradd -m -s /bin/bash pat && echo 'pat ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/pat
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
