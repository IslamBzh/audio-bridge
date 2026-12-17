FROM ubuntu:24.04
RUN apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends pipewire pipewire-pulse wireplumber pulseaudio-utils dbus-daemon python3 && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1500 audio-test
USER audio-test
