FROM debian:trixie-slim

RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        wine64 wine fonts-wine fonts-dejavu-core xvfb xdotool scrot openbox x11-utils \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home player && mkdir /home/player/game && chown player /home/player/game

USER player
WORKDIR /home/player/game
ENV HOME=/home/player DISPLAY=:99 WINEDEBUG=fixme-all
CMD ["Xvfb", ":99", "-screen", "0", "1280x800x24", "-nolisten", "tcp", "-noreset"]
