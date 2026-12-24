#!/bin/sh

###########################################################################
# Health probe for the UniVerse container.                                #
# The container is kept alive by sshd -D (see start_uv.sh) and UniVerse   #
# is healthy when its background daemons are running.  Exit 0 = healthy.  #
###########################################################################

# sshd must be running, otherwise we cannot log in
pgrep -x sshd >/dev/null 2>&1 || exit 1

# UniVerse is installed?
[ -x "${UVHOME}/bin/uv" ] || exit 1

# UniVerse daemons (shared memory manager / semaphore manager) must be up
pgrep -x uvsmm >/dev/null 2>&1 || exit 1
pgrep -x uvsm >/dev/null 2>&1 || exit 1

exit 0
