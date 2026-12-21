#!/bin/bash
# Finder may start Terminal without the usual Homebrew and Docker CLI paths.
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.docker/bin"
exec /bin/bash "$(dirname "$0")/agent.sh" watch
